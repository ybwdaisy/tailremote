"""Local update tests. No live session, real quit, or real launch is used."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "update_lock", Path(__file__).resolve().parents[1] / "scripts/update_lock.py")
u = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(u)

CFG = {"host": "test.example.ts.net", "certificate": "1" * 40, "team": "A" * 10}
IDLE = dict(connections=0, sessions=[], accessibility=True, screenRecording=True)
JOB = dict(state="running", pid="123", signedCode="compatible", socket=True, runs="1")


class SafetyTests(unittest.TestCase):
    def test_reject_missing_or_injected_config(self):
        for field, value in (("certificate", "-"), ("certificate", "f" * 40 + '"'),
                             ("team", None), ("host", "test.example.ts.net/else")):
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                u.validate_config(dict(CFG, **{field: value}))

    def test_world_readable_config_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "update.json"
            path.write_text(json.dumps(CFG))
            path.chmod(0o644)
            with patch.object(u, "CONFIG", path), self.assertRaises(RuntimeError):
                u.load_config()

    def test_no_fallback_to_wrong_signer(self):
        with patch.object(u, "run", side_effect=RuntimeError("wrong identity")) as run:
            with self.assertRaisesRegex(RuntimeError, "wrong identity"):
                u.verify_identity("123", u.LABEL, CFG)
            self.assertEqual(run.call_count, 1)
            rule = run.call_args.args[-2]
            self.assertIn(CFG["team"], rule)
            self.assertIn(CFG["certificate"], rule)

    def test_reject_different_host(self):
        with patch.object(u, "run", return_value=b'{"Self":{"DNSName":"other.example.ts.net."}}'):
            with self.assertRaisesRegex(RuntimeError, "host"):
                u.endpoint(CFG)

    def test_no_changes_web_only_and_native(self):
        with patch.object(u, "receipt", return_value=dict(app="installed", native="source")):
            self.assertEqual(u.plan("installed", "source", False, False), "none")
            self.assertEqual(u.plan("installed", "source", True, False), "web")
            self.assertEqual(u.plan("installed", "new", True, False), "native")
            self.assertEqual(u.plan("installed", "source", False, True), "native")
            self.assertEqual(u.plan("other", "source", False, False), "native")

    def test_wait_never_kicks_viewers(self):
        for raw in (dict(IDLE, connections=1), dict(IDLE, sessions=[{}])):
            with patch.object(u, "local", return_value=raw), self.assertRaises(RuntimeError):
                u.wait_idle(0)

    def test_stop_rechecks_local_immediately(self):
        with patch.object(u, "local", return_value=dict(IDLE, connections=1)), patch.object(u, "run") as run:
            with self.assertRaises(RuntimeError):
                u.stop()
            run.assert_not_called()

    def test_compatible_daemon_requires_socket_and_pid(self):
        self.assertTrue(u.ready(JOB))
        for delta in ({"socket": False}, {"pid": ""}, {"signedCode": "unverified"}):
            self.assertFalse(u.ready(dict(JOB, **delta)))

    def test_backup_traversal_rejected(self):
        with self.assertRaises(RuntimeError):
            u.restore_source("../other", CFG)

    def test_refuse_symlink_in_resources(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "link").symlink_to("missing")
            with self.assertRaises(RuntimeError):
                u.tree(Path(tmp))


class InstallTests(unittest.TestCase):
    def mock(self, name, **kwargs):
        ctx = patch.object(u, name, **kwargs)
        result = ctx.start()
        self.addCleanup(ctx.stop)
        return result

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.mock("DATA", new=self.root / "Data")
        self.mock("VAULT", new=self.root / "Backups")
        self.mock("APP", new=self.root / "Installed.app")
        u.DATA.mkdir()
        u.VAULT.mkdir(mode=0o700)
        (u.DATA / "settings.json").write_text("{}")
        (u.DATA / "local.key").write_text("simulation")
        self.src = self.root / "New.app"
        for path, content in [(u.APP, "A"), (self.src, "B")]:
            path.mkdir()
            (path / "version").write_text(content)
        self.mock("check_app")
        self.mock("match_rules")
        self.mock("daemon", return_value=JOB)
        self.mock("endpoint", return_value="host")
        self.mock("https", return_value=json.dumps(IDLE))
        self.mock("local", return_value=IDLE)
        self.mock("run", side_effect=lambda cmd, src, dst: shutil.copytree(src, dst))
        self.mock("swap", side_effect=self.exchange)
        self.mock("stop")
        self.mock("start")
        self.mock("verify")
        self.initial = u.digest(u.tree(u.APP))

    def exchange(self, a, b):
        scratch = self.root / "exchange"
        a.rename(scratch)
        b.rename(a)
        scratch.rename(b)

    def deploy(self):
        with redirect_stdout(io.StringIO()):
            u.install(self.src, "inputs", CFG, "host", self.initial, JOB)

    def test_round_trip_preserves_newer_settings(self):
        self.deploy()
        self.assertEqual((u.APP / "version").read_text(), "B")
        backup = next(u.VAULT.glob("*/backup.json")).parent
        saved, inputs = u.restore_source(backup.name, CFG)
        (u.DATA / "settings.json").write_text('{"later":true}')
        with redirect_stdout(io.StringIO()):
            u.install(saved, inputs, CFG, "host", u.digest(u.tree(u.APP)), JOB, restoring=True)
        self.assertEqual(u.digest(u.tree(u.APP)), self.initial)
        self.assertIn("later", (u.DATA / "settings.json").read_text())
        self.assertEqual(len(list(u.VAULT.glob("*/backup.json"))), 2)

    def test_failed_verification_reverts_and_verifies_previous(self):
        u.verify.side_effect = [RuntimeError("unhealthy"), None]
        with self.assertRaisesRegex(RuntimeError, "unhealthy"):
            self.deploy()
        self.assertEqual(u.digest(u.tree(u.APP)), self.initial)
        self.assertEqual(u.verify.call_count, 2)
        self.assertFalse(u.receipt())

    def test_concurrent_viewer_prevents_exchange(self):
        u.https.side_effect = [json.dumps(IDLE), json.dumps(dict(IDLE, sessions=[{}]))]
        with self.assertRaisesRegex(RuntimeError, "Viewer"):
            self.deploy()
        u.stop.assert_not_called()
        u.swap.assert_not_called()

    def test_unknown_service_or_permissions_block_install(self):
        u.daemon.return_value = {"state": "failed"}
        with self.assertRaisesRegex(RuntimeError, "unlock"):
            self.deploy()
        u.local.return_value = dict(IDLE, accessibility=False)
        with self.assertRaisesRegex(RuntimeError, "accessibility"):
            self.deploy()
        u.stop.assert_not_called()

    def test_different_identity_prevents_stop(self):
        u.match_rules.side_effect = RuntimeError("DR mismatch")
        with self.assertRaisesRegex(RuntimeError, "DR mismatch"):
            self.deploy()
        u.stop.assert_not_called()

    def test_tampered_backup_rejected(self):
        self.deploy()
        backup = next(u.VAULT.glob("*/backup.json")).parent
        (backup / "prior" / u.APP.name / "version").write_text("changed")
        with self.assertRaisesRegex(RuntimeError, "content changed"):
            u.restore_source(backup.name, CFG)


@unittest.skipUnless(sys.platform == "darwin" and os.environ.get("LOCK_TEST_SIGN") == "1",
                     "Opt in to a signed round trip using an isolated copy of the installed Mac app")
class SignedTest(unittest.TestCase):
    def test_mac_signed_upgrade_and_rollback_on_copies(self):
        cfg = u.load_config()
        u.check_app(u.APP, cfg)
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            copy = base / "Apps" / u.APP.name
            copy.parent.mkdir()
            u.run("/usr/bin/ditto", u.APP, copy)
            shutil.copytree(u.REPO / "web", base / "web")
            with (base / "web/i18n.js").open("a") as f:
                f.write("\n// isolated update test\n")
            with patch.multiple(u, APP=copy, DATA=base / "data", VAULT=base / "vault", REPO=base):
                u.DATA.mkdir()
                u.VAULT.mkdir(mode=0o700)
                (u.DATA / "settings.json").write_text("{}")
                initial = u.digest(u.tree(copy))
                src = u.stage(base, "web", cfg, u.tree(base / "web"))
                self.assertNotEqual(initial, u.digest(u.tree(src)))
                with patch.object(u, "start"), patch.object(u, "stop"), patch.object(u, "verify"), \
                        patch.object(u, "preflight", return_value=JOB):
                    u.install(src, "mock", cfg, "host", initial, JOB)
                    self.assertEqual(u.tree(copy), u.tree(src))
                    folder = next(u.VAULT.glob("*/backup.json")).parent
                    previous, inputs = u.restore_source(folder.name, cfg)
                    u.install(previous, inputs, cfg, "host", u.digest(u.tree(copy)), JOB, restoring=True)
                    self.assertEqual(initial, u.digest(u.tree(copy)))


if __name__ == "__main__":
    unittest.main()
