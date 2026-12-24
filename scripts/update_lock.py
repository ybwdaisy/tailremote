"""Update an existing personally signed TailRemote Lock installation on macOS."""
import argparse
import ctypes
import datetime
import fcntl
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

HOME = Path.home()
REPO = Path(__file__).resolve().parents[1]
APP = Path("/Applications/TailRemote Lock.app")
WEB = Path("Contents/Resources/Web")
EXE = Path("Contents/MacOS/TailRemote")
HELPER = Path("Contents/Helpers/LockPanel")
DATA = HOME / "Library/Application Support/TailRemoteLock"
VAULT = HOME / "Library/Application Support/TailRemoteLock-Backups"
CONFIG = HOME / ".config/tailremote-lock/update.json"
LABEL = "local.tailremote.lock"
JOB = "system/" + LABEL + ".daemon"
SOCK = Path("/var/run/tailremote-lock/input.sock")
TS = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
NATIVE = (
    "macos/Package.swift", "macos/Sources", "macos/Privacy", "macos/LockPanel.m",
    "macos/Packaging", "macos/build-lock.sh", "shared", "tailrtc/include",
    "tailrtc/src", "tailrtc/third_party", "tailrtc/.deps/mbedtls-min",
    "LICENSE", "THIRD_PARTY_LICENSES.md",
)


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def run(*args, timeout=25):
    result = subprocess.run(args, capture_output=True, timeout=timeout,
                            env=dict(os.environ, LC_ALL="C"))
    require(result.returncode == 0, f"{Path(args[0]).name} failed ({result.returncode})")
    return result.stdout


def regular(path):
    require(not path.is_symlink() and path.is_file(), f"Missing or unsafe file: {path.name}")


def private_dir(folder, create=False):
    if create:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not folder.is_symlink() and folder.is_dir(), "Missing or unsafe private directory")
    meta = folder.stat()
    require(meta.st_uid == os.getuid() and not meta.st_mode & 0o077,
            f"{folder.name} must belong to you and have mode 700")


def read_private(path):
    regular(path)
    meta = path.stat()
    require(meta.st_uid == os.getuid() and not meta.st_mode & 0o077,
            f"{path.name} must belong to you and have mode 600")
    obj = json.loads(path.read_bytes())
    require(isinstance(obj, dict), "Invalid local JSON")
    return obj


def write_private(path, obj):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(json.dumps(obj, indent=2).encode() + b"\n")
    os.replace(tmp.name, path)


def validate_config(cfg):
    for key, pattern in (
        ("certificate", r"[A-F0-9]{40}"), ("team", r"[A-Z0-9]{10}"),
        ("host", r"[a-z0-9-]+\.[a-z0-9-]+\.ts\.net"),
    ):
        value = cfg.get(key)
        require(isinstance(value, str) and re.fullmatch(pattern, value), f"Invalid {key} in update.json")
    return cfg


def load_config():
    require(CONFIG.exists(), "Missing local signing config. See LOCK.md and run ./update.sh init")
    private_dir(CONFIG.parent)
    return validate_config(read_private(CONFIG))


def tree(folder):
    require(folder.is_dir() and not folder.is_symlink(), f"Missing or unsafe folder: {folder.name}")
    out = {}
    for path in sorted(folder.rglob("*")):
        require(not path.is_symlink(), "Unexpected symlink in build inputs or app")
        if not path.is_dir():
            regular(path)
            out[str(path.relative_to(folder))] = hashlib.sha256(path.read_bytes()).hexdigest()
    require(out, f"Empty folder: {folder.name}")
    return out


def digest(values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def native_digest():
    inputs = {}
    for name in NATIVE:
        path = REPO / name
        require(path.resolve() == path, "Unexpected symlink in native inputs")
        if path.is_dir():
            inputs[name] = tree(path)
        else:
            regular(path)
            inputs[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest(inputs)


def workspace():
    branch = run("/usr/bin/git", "-C", REPO, "branch", "--show-current").strip()
    require(branch == b"lock", "Use the lock branch for deployment")


def endpoint(cfg=None):
    me = json.loads(run(TS, "status", "--json", timeout=10))["Self"]
    host = me["DNSName"].rstrip(".").lower()
    require(re.fullmatch(r"[a-z0-9-]+\.[a-z0-9-]+\.ts\.net", host), "Unexpected Tailscale DNS name")
    if cfg:
        require(host == cfg["host"], "This Mac does not match the configured Tailscale host")
    for addr in me["TailscaleIPs"]:
        if ipaddress.ip_address(addr) in ipaddress.ip_network("100.64.0.0/10"):
            return host, addr
    raise RuntimeError("No local Tailscale IPv4 address")


def https(where, path):
    host, addr = where
    return run("/usr/bin/curl", "-q", "--noproxy", "*", "--fail", "--silent", "--max-time", "6",
               "--resolve", f"{host}:7444:{addr}", f"https://{host}:7444/{path}", timeout=9)


def local():
    # Never send the local key to a configurable address, a proxy or a redirect.
    conn = http.client.HTTPConnection("127.0.0.1", 17582, timeout=4)
    try:
        regular(DATA / "local.key")
        key = (DATA / "local.key").read_text().strip()
        require(key and key.isprintable(), "Invalid local key")
        conn.request("GET", "/api/status", headers={"X-TailRemote-Local": key})
        reply = conn.getresponse()
        require(reply.status == 200, "Local status unavailable")
        return json.load(reply)
    finally:
        conn.close()


def summary(raw):
    count, sessions = raw.get("connections"), raw.get("sessions")
    require(type(count) is int and count >= 0 and isinstance(sessions, list), "Invalid session report")
    return dict(connections=count, sessions=len(sessions),
                screenRecording=raw.get("screenRecording") is True,
                accessibility=raw.get("accessibility") is True)


def idle(state):
    return state["connections"] == state["sessions"] == 0


def wait_idle(seconds):
    end = time.monotonic() + seconds
    while not idle(summary(local())):
        require(time.monotonic() < end, "Active remote session. Left the app running.")
        print("Waiting for all viewers to disconnect…", flush=True)
        time.sleep(min(3, max(0, end - time.monotonic())))


def signature(item):
    p = subprocess.run(["/usr/bin/codesign", "-d", "-vvv", "-r-", item], capture_output=True,
                       text=True, timeout=10)
    require(p.returncode == 0, "Cannot inspect code signature")

    def field(pattern):
        match = re.search(pattern, p.stdout + "\n" + p.stderr, re.M)
        require(match, "Missing signature field or ad hoc signature")
        return match[1]

    return (field(r"^designated => (.+)$"), field(r"^CDHash=([0-9a-fA-F]+)$"),
            field(r"^TeamIdentifier=([0-9A-Z]{10})$"))


def verify_identity(item, name, cfg):
    rule = (f'identifier "{name}" and anchor apple generic and '
            f'certificate leaf = H"{cfg["certificate"]}" and '
            f'certificate leaf[subject.OU] = "{cfg["team"]}"')
    run("/usr/bin/codesign", "--verify", "-R=" + rule, item)


def check_app(app, cfg):
    tree(app)
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    require(info["CFBundleIdentifier"] == LABEL and info["CFBundleExecutable"] == EXE.name,
            "Wrong application bundle")
    run("/usr/bin/codesign", "--verify", "--strict", "--deep", app)
    verify_identity(app, LABEL, cfg)
    verify_identity(app / HELPER, "LockPanel", cfg)


def match_rules(first, second):
    a, b = signature(first), signature(second)
    for target, rule in [(first, b[0]), (second, a[0])]:
        run("/usr/bin/codesign", "--verify", "-R=" + rule, target)
    return a[1] == b[1]


def daemon(cfg):
    p = subprocess.run(["/bin/launchctl", "print", JOB], capture_output=True, text=True,
                       timeout=5, env=dict(os.environ, LC_ALL="C"))
    if p.returncode:
        require("Could not find service" in p.stderr + p.stdout, "Unknown launchd state")
        return {"state": "removed"}

    def field(name):
        match = re.search(r"(?m)^\s*" + name + r" = (.+)$", p.stdout)
        return match[1].strip() if match else ""

    d = {name: field(name) for name in ("state", "pid", "runs", "last exit code", "job state")}
    pid = d["pid"]
    if pid.isdecimal() and d["state"] == "running":
        verify_identity(pid, LABEL, cfg)
        d["signedCode"] = "current" if match_rules(pid, APP) else "compatible"
        born = run("/bin/ps", "-p", pid, "-o", "lstart=").decode().strip()
        d["started"] = born
        epoch = time.mktime(time.strptime(born, "%a %b %d %H:%M:%S %Y"))
        d["socket"] = (SOCK.is_socket() and SOCK.stat().st_mtime + 1 >= epoch and
                       str(SOCK) in run("/usr/sbin/netstat", "-an", "-f", "unix").decode())
    return d


def ready(d):
    return bool(d["state"] == "running" and d.get("signedCode") in ("current", "compatible")
                and d.get("socket") and d.get("pid") and d.get("runs"))


def permissions(state):
    require(state["screenRecording"] and state["accessibility"],
            "Check screen recording and accessibility in System Settings")


def preflight(cfg, where, *, restoring=False):
    require(endpoint(cfg) == where, "Tailscale changed during update")
    remote = summary(json.loads(https(where, "api/status")))
    live = summary(local())
    require(idle(remote) and idle(live), "Viewer connected. No restart.")
    if not restoring:
        permissions(live)
        permissions(remote)
    job = daemon(cfg)
    require(ready(job) or job["state"] == "removed", "Check remote unlock before updating")
    return job


def verify(cfg, where, expected=None):
    check_app(APP, cfg)
    before = daemon(cfg)
    start_time = time.monotonic()
    for path in sorted((APP / WEB).iterdir()):
        if path.suffix not in (".js", ".css") and path.name != "index.html":
            continue
        data = https(where, "" if path.name == "index.html" else path.name)
        if path.name == "index.html":
            data = re.sub(rb"<script>window\.__trInitialStatus=.*?;</script>", b"", data, count=1, flags=re.S)
        require(data == path.read_bytes(), f"7444 asset mismatch: {path.name}")
    if ready(before):
        time.sleep(max(0, 12 - (time.monotonic() - start_time)))
    after = daemon(cfg)
    live = summary(local())
    remote = summary(json.loads(https(where, "api/status")))
    print("Local", live, "HTTPS", remote, "daemon", after)
    permissions(live)
    permissions(remote)
    if expected is None:
        expected = before["state"] != "removed"
    if expected:
        require(ready(before) and ready(after) and before == after, "Unlock service not stable")
    else:
        require(before["state"] == after["state"] == "removed", "Unexpected unlock service")
    print("Verified local status, HTTPS assets, permissions and service state.")


def build_native(scratch):
    # The no-WebRTC manifest makes SwiftPM delete Package.resolved in a normal checkout.
    # Build a small source snapshot, without the checkout's lockfile or .build directory.
    source = scratch / "source"
    for name in (*NATIVE, "macos/Tests", "web"):
        src, dst = REPO / name, source / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, symlinks=True)
        else:
            shutil.copy2(src, dst)
    env = os.environ.copy()
    env.pop("TAILRTC_MBEDTLS_PREFIX", None)
    env.pop("TAILRTC_DTLS_SERVER_ONLY", None)
    env["TAILRTC_MBEDTLS_PREFIX"] = str(source / "tailrtc/.deps/mbedtls-min")
    print("Building native release in isolation…", flush=True)
    p = subprocess.run(["/bin/bash", "macos/build-lock.sh", "--stage"], cwd=source,
                       stdout=subprocess.PIPE, text=True, env=env, timeout=1200)
    require(p.returncode == 0, "Native build failed. Check Xcode and the mbedTLS prerequisite.")
    staged = Path(p.stdout.strip().splitlines()[-1])
    require(staged.parent.parent == source / "macos/dist" and staged.name == APP.name
            and staged.resolve() == staged, "Unexpected build output")
    return staged


def sign(app, cfg, native):
    targets = [app / HELPER, app] if native else [app]
    for target in targets:
        run("/usr/bin/codesign", "--force", "--sign", cfg["certificate"],
            "--timestamp=none", target, timeout=180)
    check_app(app, cfg)


def stage(scratch, kind, cfg, web):
    if kind == "native":
        app = build_native(scratch)
    else:
        app = scratch / APP.name
        run("/usr/bin/ditto", APP, app)
        shutil.rmtree(app / WEB)
        shutil.copytree(REPO / "web", app / WEB, symlinks=True)
    require(tree(app / WEB) == web, "Web files changed during staging")
    sign(app, cfg, kind == "native")
    return app


def swap(a, b):
    # Darwin renamex_np(RENAME_SWAP) keeps both bundles intact on the same volume.
    fn = ctypes.CDLL(None, use_errno=True).renamex_np
    fn.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    fn.restype = ctypes.c_int
    if fn(os.fsencode(a), os.fsencode(b), 2):
        raise OSError(ctypes.get_errno(), "Atomic exchange failed")


def start():
    run("/usr/bin/open", "-g", APP, "--args", "--headless")
    for _ in range(40):
        time.sleep(.5)
        try:
            print("After launch", summary(local()), flush=True)
            return
        except (OSError, ValueError, RuntimeError, http.client.HTTPException):
            continue
    raise RuntimeError("Startup not confirmed")


def stop():
    require(idle(summary(local())), "New viewer, refusing to stop")
    run(APP / EXE, "stop")
    for _ in range(40):
        if not (DATA / "local.key").exists():
            time.sleep(1)
            require(not (DATA / "local.key").exists(), "Host restarted during shutdown")
            return
        time.sleep(.25)
    raise RuntimeError("Stop not confirmed, application left in place")


def receipt():
    path = VAULT / "current.json"
    return read_private(path) if path.exists() else {}


def record(app_hash, inputs):
    write_private(VAULT / "current.json", {"app": app_hash, "native": inputs})


def backup(cfg, original, job):
    prefix = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-")
    folder = Path(tempfile.mkdtemp(prefix=prefix, dir=VAULT))
    old = folder / "prior" / APP.name
    old.parent.mkdir(mode=0o700)
    run("/usr/bin/ditto", APP, old)
    check_app(old, cfg)
    require(digest(tree(old)) == original, "Backup verification failed")
    settings = DATA / "settings.json"
    regular(settings)
    saved = folder / "settings.before.json"
    shutil.copyfile(settings, saved)
    saved.chmod(0o600)
    require(saved.read_bytes() == settings.read_bytes(), "Settings backup mismatch")
    prev = receipt()
    write_private(folder / "backup.json", {
        "host": cfg["host"], "app": original, "unlock": ready(job),
        "native": prev.get("native") if prev.get("app") == original else None,
    })
    print("Verified backup", folder, flush=True)
    print("Rollback: ./update.sh rollback", folder.name, flush=True)
    return folder


def restore_source(name, cfg):
    require(re.fullmatch(r"\d{8}-\d{6}-[a-zA-Z0-9_-]+", name), "Use the backup folder name")
    folder = VAULT / name
    private_dir(folder)
    private_dir(folder / "prior")
    source = folder / "prior" / APP.name
    meta = folder / "backup.json"
    if meta.exists():
        info = read_private(meta)
        expected, inputs = info["app"], info.get("native")
    else:
        # Compatible backups from the previous local updater.
        info = read_private(folder / "plan.json")
        expected, inputs = info["before"], None
    require(info["host"] == cfg["host"], "Wrong backup host")
    check_app(source, cfg)
    require(digest(tree(source)) == expected, "Backup content changed")
    return source, inputs


def install(source, inputs, cfg, where, original, prior, *, restoring=False):
    check_app(source, cfg)
    match_rules(APP, source)
    match_rules(APP / HELPER, source / HELPER)
    candidate = digest(tree(source))
    if candidate == original:
        print("Already installed. No restart.")
        return
    require(digest(tree(APP)) == original, "Installed app changed")
    require(preflight(cfg, where, restoring=restoring) == prior, "Service changed during build")
    folder = backup(cfg, original, prior)
    pending = folder / "exchange" / APP.name
    pending.parent.mkdir(mode=0o700)
    run("/usr/bin/ditto", source, pending)
    check_app(pending, cfg)
    require(APP.stat().st_dev == pending.stat().st_dev, "Cross-volume swap refused")
    require(digest(tree(APP)) == original and digest(tree(pending)) == candidate,
            "Application changed during preparation")
    require(preflight(cfg, where, restoring=restoring) == prior, "Service changed while staging")
    stop()
    exchanged = False
    try:
        swap(APP, pending)
        exchanged = True
        require(digest(tree(APP)) == candidate, "Installed app does not match candidate")
        check_app(APP, cfg)
        start()
        verify(cfg, where, ready(prior))
    except (Exception, KeyboardInterrupt):
        # Do not interrupt a viewer or replace an app whose state is unknown.
        if exchanged:
            if (DATA / "local.key").exists():
                stop()
            else:
                # The root unlock daemon uses the same binary as the GUI host.
                running = subprocess.run(["/usr/bin/pgrep", "-u", str(os.getuid()), "-x", EXE.name],
                                         capture_output=True, timeout=5)
                require(running.returncode == 1, "Startup uncertain. Inspect before rollback.")
            require(digest(tree(pending)) == original and digest(tree(APP)) == candidate,
                    "State changed, inspect before rollback")
            swap(APP, pending)
            print("Restored previous application", flush=True)
        start()
        verify(cfg, where, ready(prior))
        raise
    record(candidate, inputs)
    print("COMPLETE", flush=True)


def initialize(adopt):
    workspace()
    require(not CONFIG.exists() and not CONFIG.is_symlink(), "Config exists, refusing to overwrite")
    host, _ = endpoint()
    _, _, team = signature(APP)
    with tempfile.TemporaryDirectory() as temp:
        prefix = Path(temp) / "cert"
        # codesign exports the public certificate chain only, never a private key.
        run("/usr/bin/codesign", "-d", "--extract-certificates=" + str(prefix), APP)
        fingerprint = hashlib.sha1((Path(temp) / "cert0").read_bytes()).hexdigest().upper()
    cfg = validate_config(dict(certificate=fingerprint, team=team, host=host))
    check_app(APP, cfg)
    identities = run("/usr/bin/security", "find-identity", "-v", "-p", "codesigning").decode()
    require(any(fingerprint in line and '"Apple Development:' in line for line in identities.splitlines()),
            "Installed Apple Development identity missing from login keychain")
    if adopt:
        require(tree(APP / WEB) == tree(REPO / "web"), "Installed web assets differ")
        inputs = native_digest()
    private_dir(CONFIG.parent, create=True)
    with CONFIG.open("x") as f:
        json.dump(cfg, f, indent=2)
    if adopt:
        record(digest(tree(APP)), inputs)
    print("Initialized private signing config", CONFIG)


def plan(current, inputs, web_changed, force):
    prev = receipt()
    if force or prev.get("app") != current or prev.get("native") != inputs:
        return "native"
    return "web" if web_changed else "none"


def execute(args):
    if args.action == "init":
        return initialize(args.adopt_current)
    cfg = load_config()
    where = endpoint(cfg)
    check_app(APP, cfg)
    if args.action == "status":
        print("Local", summary(local()), "HTTPS", summary(json.loads(https(where, "api/status"))),
              "daemon", daemon(cfg))
        return
    if args.action == "verify":
        return verify(cfg, where)
    original = digest(tree(APP))
    if args.action == "rollback":
        source, inputs = restore_source(args.backup, cfg)
        wait_idle(args.wait)
        prior = preflight(cfg, where, restoring=True)
        return install(source, inputs, cfg, where, original, prior, restoring=True)
    workspace()
    inputs = native_digest()
    web = tree(REPO / "web")
    kind = plan(original, inputs, web != tree(APP / WEB), args.native)
    print("Update plan:", kind, flush=True)
    if args.dry_run or kind == "none":
        return
    if not args.stage:
        wait_idle(args.wait)
        prior = preflight(cfg, where)
    with tempfile.TemporaryDirectory(prefix="stage-", dir=VAULT) as scratch:
        source = stage(Path(scratch), kind, cfg, web)
        require(native_digest() == inputs and tree(REPO / "web") == web,
                "Inputs changed during build. Run again.")
        if args.stage:
            match_rules(APP, source)
            match_rules(APP / HELPER, source / HELPER)
            print("Stage verified. No install.")
            return
        install(source, inputs, cfg, where, original, prior)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="./update.sh", description=__doc__)
    parser.add_argument("action", choices=("update", "init", "status", "verify", "rollback"),
                        nargs="?", default="update")
    parser.add_argument("backup", nargs="?", help="Backup directory name for rollback")
    parser.add_argument("--wait", type=int, default=120, help="Max seconds to wait for viewers")
    parser.add_argument("--native", action="store_true", help="Force a full native rebuild")
    parser.add_argument("--adopt-current", action="store_true", help="Trust this checkout as the installed native version")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Only show the update plan")
    mode.add_argument("--stage", action="store_true", help="Build and verify, then discard without installation")
    args = parser.parse_args()
    if args.wait < 0 or bool(args.backup) != (args.action == "rollback"):
        parser.error("Specify a backup name only for rollback and use a nonnegative wait")
    if args.action != "update" and (args.native or args.dry_run or args.stage):
        parser.error("--native, --dry-run and --stage are only valid for update")
    if args.adopt_current and args.action != "init":
        parser.error("--adopt-current requires init")
    require(sys.platform == "darwin" and os.geteuid() != 0, "Run as a signed-in macOS user")
    if args.action in ("status", "verify") or args.dry_run:
        if VAULT.exists():
            private_dir(VAULT)
        return execute(args)
    private_dir(VAULT, create=True)
    with (VAULT / ".update.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return execute(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError,
            http.client.HTTPException, plistlib.InvalidFileException) as exc:
        # Network replies, settings and command arguments can contain private data.
        message = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        sys.exit(f"Stopped: {message}")
