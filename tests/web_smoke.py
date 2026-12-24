#!/usr/bin/env python3
"""Headless Chromium runtime smoke test for TailRemote's minified web UI.

Zero third-party Python dependencies. Stages and minifies web/ into a temp
directory using scripts/minify-web.py, serves it on 127.0.0.1:0 with mock
/api/status and /api/config endpoints, launches an isolated headless Chrome
instance via CDP, exercises page boot + UI/keyboard/pointer interactions, and
fails on any app console error, uncaught exception, or HTTP >= 400 response.
"""

from __future__ import annotations

import functools
import http.server
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

if __package__:
    from .e2e.smoke.cdp import CDPClient
    from .e2e.smoke.web_harness import (
        MOCK_STATUS,
        Diagnostics,
        SmokeHTTPHandler,
        find_chrome,
        launch_chrome,
    )
else:
    from e2e.smoke.cdp import CDPClient
    from e2e.smoke.web_harness import (
        MOCK_STATUS,
        Diagnostics,
        SmokeHTTPHandler,
        find_chrome,
        launch_chrome,
    )


REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_SRC_DIR = REPO_ROOT / "web"
MINIFY_SCRIPT = REPO_ROOT / "scripts" / "minify-web.py"


def main() -> int:
    start = time.monotonic()
    chrome_path = find_chrome()

    with tempfile.TemporaryDirectory(prefix="tailremote-web-smoke-") as td:
        tmp = Path(td)
        web_dir = tmp / "web"
        profile_dir = tmp / "chrome-profile"
        profile_dir.mkdir()

        shutil.copytree(WEB_SRC_DIR, web_dir)
        # Include the production controller in the temporary harness even when esbuild bundles modules.
        with (web_dir / "app.js").open("a") as fixture:
            fixture.write("\nimport { createJitterBufferController as smokeJb } from './codec.js'; window.__smokeJb = smokeJb;\n")
        # Drive the real one-shot video-ready path only in the isolated mock viewer.
        session_js = web_dir / "session.js"
        marker = "await pc.setRemoteDescription({ type: 'answer', sdp: answer.sdp });"
        session_js.write_text(session_js.read_text().replace(
            marker, """if (display.id === 'auto-1' && session.id === 'smoke-1' && !answer.sdp) {
              window.__smokeFrame = markFirstFrameReady;
              window.__keys = [];
              window.__wire = [];
              window.__channelOpen = true;
              Object.defineProperty(pc, 'connectionState', {get: () => 'connected'});
              Object.defineProperty(channel, 'readyState', {get: () => window.__channelOpen ? 'open' : 'closed'});
              channel.send = bytes => {
                if (bytes instanceof ArrayBuffer || ArrayBuffer.isView(bytes)) {
                  const frame = new Uint8Array(bytes);
                  window.__wire.push([frame[0], frame[1]]);
                }
                if (bytes[0] === 5 || bytes[0] === 6)
                  window.__keys.push([bytes[0], bytes[1], new TextDecoder().decode(bytes.subarray(4))]);
              };
              return;
            } """ + marker,
        ))
        subprocess.run([sys.executable, str(MINIFY_SCRIPT), str(web_dir)], check=True)

        status_state = dict(MOCK_STATUS)
        mode_requests: list[tuple[str, dict[str, Any]]] = []
        offer_requests: list[dict[str, Any]] = []
        win_modes: list[dict[str, int]] = []
        race_hooks: dict[str, Any] = {"lock": threading.Lock(), "stale_held": 0, "stale_sent": 0}
        handler_cls = type(
            "BoundSmokeHTTPHandler",
            (SmokeHTTPHandler,),
            {
                "status_state": status_state,
                "mode_requests": mode_requests,
                "offer_requests": offer_requests,
                "win_modes": win_modes,
                "race_hooks": race_hooks,
            },
        )
        handler = functools.partial(handler_cls, directory=str(web_dir))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = server.server_address[1]
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()

        proc: subprocess.Popen[bytes] | None = None
        cdp: CDPClient | None = None
        try:
            proc, ws_url = launch_chrome(chrome_path, profile_dir)
            cdp = CDPClient(ws_url, timeout=15.0, handshake_timeout=15.0)
            diag = Diagnostics()
            cdp.on_event(diag.handle_event)

            target_id = cdp.call("Target.createTarget", {"url": "about:blank"})["targetId"]
            session_id = cdp.call("Target.attachToTarget", {"targetId": target_id, "flatten": True})["sessionId"]

            cdp.call("Page.enable", session_id=session_id)
            cdp.call("Runtime.enable", session_id=session_id)
            cdp.call("Network.enable", session_id=session_id)

            # macOS Chrome can inherit system languages despite --lang=en-US.
            cdp.call("Page.addScriptToEvaluateOnNewDocument", {
                "source": "Object.defineProperty(navigator, 'languages', {get: () => ['en-US']});"
            }, session_id=session_id)
            cdp.call("Page.navigate", {"url": f"http://127.0.0.1:{port}/"}, session_id=session_id)

            # Wait for app.js to boot, fetch /api/status, and render the no-display state
            deadline = time.monotonic() + 10.0
            booted = False
            while time.monotonic() < deadline:
                state = cdp.evaluate(
                    """(() => {
                      const viewer = document.getElementById('viewer');
                      const addBtn = document.getElementById('addVirtualButton');
                      const title = document.getElementById('connectionTitle');
                      return {
                        ready: document.readyState === 'complete',
                        viewerVisible: Boolean(viewer && !viewer.hidden),
                        addBtnVisible: Boolean(addBtn && !addBtn.hidden),
                        titleText: title ? title.textContent.trim() : '',
                      };
                    })()""",
                    session_id,
                )
                if state and state["ready"] and state["viewerVisible"] and state["addBtnVisible"] and state["titleText"]:
                    booted = True
                    break
                time.sleep(0.05)

            if not booted:
                raise RuntimeError("Timed out waiting for minified web app to boot and process /api/status")

            # Exercise toolbar pin toggle and reveal button, plus stage key/pointer/wheel events
            ui_ok = cdp.evaluate(
                """(() => {
                  const pin = document.getElementById('pinBarButton');
                  const beforePin = pin.getAttribute('aria-pressed');
                  pin.click();
                  const afterPin = pin.getAttribute('aria-pressed');
                  pin.click();

                  const reveal = document.getElementById('revealBar');
                  reveal.click();
                  const toolbarVisible = !document.getElementById('toolbar').classList.contains('collapsed');

                  return {
                    pinToggled: beforePin !== afterPin,
                    toolbarVisible,
                  };
                })()""",
                session_id,
            )
            if not ui_ok or not ui_ok.get("pinToggled") or not ui_ok.get("toolbarVisible"):
                raise RuntimeError(f"UI interaction check failed: {ui_ok!r}")

            # Focus stage and exercise keyboard + IME Process/229 key + pointer + wheel handlers
            cdp.evaluate("document.getElementById('stage').focus()", session_id)
            cdp.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "a", "code": "KeyA", "windowsVirtualKeyCode": 65}, session_id=session_id)
            cdp.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": "a", "code": "KeyA", "windowsVirtualKeyCode": 65}, session_id=session_id)
            ime_prevented = cdp.evaluate(
                """(() => {
                  const stage = document.getElementById('stage');
                  const ev = new KeyboardEvent('keydown', { key: 'Process', code: 'KeyA', keyCode: 229, bubbles: true, cancelable: true });
                  stage.dispatchEvent(ev);
                  const up = new KeyboardEvent('keyup', { key: 'Process', code: 'KeyA', keyCode: 229, bubbles: true, cancelable: true });
                  stage.dispatchEvent(up);
                  return { downPrevented: ev.defaultPrevented, upPrevented: up.defaultPrevented };
                })()""",
                session_id,
            )
            if ime_prevented != {"downPrevented": True, "upPrevented": True}:
                raise RuntimeError(f"Stage IME Process/229 key forwarding check failed: {ime_prevented!r}")
            cdp.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27}, session_id=session_id)
            cdp.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27}, session_id=session_id)
            cdp.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 400, "y": 300}, session_id=session_id)
            cdp.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": 400, "y": 300, "deltaX": 0, "deltaY": -60}, session_id=session_id)

            # Regression: corrupted localStorage prefs, update-panel null refresh, and display-gone stale prefs
            cdp.evaluate("localStorage.setItem('tailremote.display.disp-1', '{bad-json')", session_id)
            status_state["displays"] = [
                {
                    "id": "disp-1",
                    "name": "Built-in Display",
                    "width": 1440,
                    "height": 900,
                    "pixelWidth": 2880,
                    "pixelHeight": 1800,
                    "refreshRate": 60,
                    "primary": True,
                    "isVirtual": False,
                    "canRestore": False,
                },
                {
                    "id": "disp-2",
                    "name": "External Display",
                    "width": 1920,
                    "height": 1080,
                    "pixelWidth": 1920,
                    "pixelHeight": 1080,
                    "refreshRate": 60,
                    "primary": False,
                    "isVirtual": False,
                    "canRestore": False,
                },
            ]
            status_state["codecs"] = ["H264"]
            status_state["update"] = {"current": "1.0.0", "available": "1.1.0", "state": "available"}
            cdp.evaluate("document.getElementById('reconnect').click()", session_id)
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if cdp.evaluate("location.pathname === '/display/disp-1'", session_id):
                    break
                time.sleep(0.05)
            else:
                raise RuntimeError("Failed to recover from corrupted localStorage prefs and select display")

            # Regression (#25): switching displays pushes history, but mouse Back/Forward on #stage must NOT navigate
            cdp.evaluate(
                """(() => {
                  window.__popstateCount = 0;
                  window.addEventListener('popstate', () => { window.__popstateCount++; });
                  document.getElementById('displayButton').click();
                  const btn = [...document.querySelectorAll('#panel button')].find((b) => b.textContent.includes('External Display'));
                  if (!btn) throw new Error('External Display button not found');
                  btn.click();
                })()""",
                session_id,
            )
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if cdp.evaluate("location.pathname === '/display/disp-2'", session_id):
                    break
                time.sleep(0.05)
            else:
                raise RuntimeError("Failed to switch to disp-2 via Display panel")

            # Bypass the mock connecting overlay so #stage receives pointer events as in an active session
            cdp.evaluate("document.getElementById('connection').style.display = 'none'", session_id)
            cdp.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": 400, "y": 300, "button": "back", "clickCount": 1}, session_id=session_id)
            cdp.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": 400, "y": 300, "button": "back", "clickCount": 1}, session_id=session_id)
            time.sleep(0.1)
            back_check = cdp.evaluate("(() => { const e = document.elementFromPoint(400, 300); return { path: location.pathname, pops: window.__popstateCount, el: e ? e.id : null }; })()", session_id)
            if back_check["path"] != "/display/disp-2" or back_check["pops"] != 0 or back_check["el"] not in ("stage", "screen"):
                raise RuntimeError(f"Mouse Back button triggered unexpected browser navigation: {back_check!r}")

            # Step back programmatically so a real forward history entry exists, then test Forward button
            cdp.evaluate("history.back()", session_id)
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if cdp.evaluate("location.pathname === '/display/disp-1'", session_id):
                    break
                time.sleep(0.05)
            else:
                raise RuntimeError("Failed to navigate back to /display/disp-1 before testing Forward button")
            cdp.evaluate("window.__popstateCount = 0", session_id)
            cdp.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": 400, "y": 300, "button": "forward", "clickCount": 1}, session_id=session_id)
            cdp.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": 400, "y": 300, "button": "forward", "clickCount": 1}, session_id=session_id)
            time.sleep(0.1)
            fwd_check = cdp.evaluate("(() => { const e = document.elementFromPoint(400, 300); const ok = { path: location.pathname, pops: window.__popstateCount, el: e ? e.id : null }; document.getElementById('connection').style.display = ''; return ok; })()", session_id)
            if fwd_check["path"] != "/display/disp-1" or fwd_check["pops"] != 0 or fwd_check["el"] not in ("stage", "screen"):
                raise RuntimeError(f"Mouse Forward button triggered unexpected browser navigation: {fwd_check!r}")

            # Verify the viewer toggle and a native browser receiver without connecting to a desktop.
            coding_ok = cdp.evaluate(
                """(async () => {
                  const createJitterBufferController = window.__smokeJb;
                  const pc = new RTCPeerConnection({iceServers: []});
                  try {
                    const receiver = pc.addTransceiver('video', {direction: 'recvonly'}).receiver;
                    const jb = createJitterBufferController(pc, () => true);
                    jb.setReceiver(receiver);
                    const quality = document.getElementById('qualityButton');
                    const prefs = () => JSON.parse(localStorage.getItem('tailremote.display.disp-1') || '{}');
                    quality.click();
                    const buttons = document.querySelectorAll('#codingMode button');
                    const initiallyOn = buttons[1].getAttribute('aria-pressed') === 'true';
                    buttons[1].click();
                    const saved = prefs();
                    jb.setCoding(saved.coding);
                    const applied = jb.codingApplied &&
                      (receiver.jitterBufferTarget === 0 || receiver.playoutDelayHint === 0);
                    buttons[0].click();
                    jb.setCoding(prefs().coding);
                    quality.click();
                    return { initiallyOn, applied, saved: saved.coding === true,
                      reverted: !jb.codingApplied && prefs().coding === false,
                      sameFps: prefs().fps === saved.fps && prefs().dataSaver === saved.dataSaver };
                  } finally {
                    pc.close();
                  }
                })()""",
                session_id,
            )
            if not coding_ok or not all(coding_ok.values()):
                raise RuntimeError(f"Coding mode regression: {coding_ok!r}")

            panel_ok = cdp.evaluate(
                """(() => {
                  const panel = document.getElementById('panel');
                  document.getElementById('qualityButton').click();
                  const qualOpen = panel.open;
                  document.getElementById('updateButton').click();
                  const updOpen = panel.open;
                  // Leave Display panel open before display removal to verify reconnect closes it
                  document.getElementById('displayButton').click();
                  const dispOpen = panel.open;
                  return { dispOpen, qualOpen, updOpen };
                })()""",
                session_id,
            )
            if not panel_ok or not all(panel_ok.values()):
                raise RuntimeError(f"Panel open regression check failed: {panel_ok!r}")

            # Host drops update and displays while Display panel is open -> reload state via reconnect
            status_state["displays"] = []
            status_state["update"] = None
            cdp.evaluate("document.getElementById('reconnect').click()", session_id)
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if cdp.evaluate(
                    "document.getElementById('connection').classList.contains('failed') && !document.getElementById('reconnect').hidden",
                    session_id,
                ):
                    break
                time.sleep(0.05)
            else:
                raise RuntimeError("Timed out waiting for display-gone state after display removal")

            # Existing Display panel must close on reload, and toolbar buttons must stay blocked with display === null
            stale_ok = cdp.evaluate(
                """(() => {
                  const panel = document.getElementById('panel');
                  const closedOnReload = !panel.open;
                  document.getElementById('displayButton').click();
                  const dispBlocked = !panel.open;
                  document.getElementById('qualityButton').click();
                  const qualBlocked = !panel.open;
                  document.getElementById('sound').click();
                  return { closedOnReload, dispBlocked, qualBlocked };
                })()""",
                session_id,
            )
            if not stale_ok or not all(stale_ok.values()):
                raise RuntimeError(f"Stale display/update regression check failed: {stale_ok!r}")

            # Notch-aware fullscreen Match Screen check (macOS host, Windows host, external 1080p)
            def wait_until(pred, err_msg: Any, timeout: float = 10.0) -> None:
                dl = time.monotonic() + timeout
                while time.monotonic() < dl:
                    if pred():
                        return
                    time.sleep(0.05)
                msg = err_msg() if callable(err_msg) else err_msg
                raise RuntimeError(msg)

            def read_match_state() -> dict[str, Any]:
                return cdp.evaluate(
                    """(() => {
                      const btn = document.querySelector('#panel [data-match]');
                      const dot = document.getElementById('displayMismatchDot');
                      return { label: btn?.textContent?.trim(), disabled: btn?.disabled, dotHidden: dot?.hidden };
                    })()""",
                    session_id,
                )

            def match_diag() -> dict[str, Any]:
                return {
                    "modeRequests": len(mode_requests),
                    "lastRequest": mode_requests[-1] if mode_requests else None,
                    "ui": cdp.evaluate(
                        """(() => {
                          const panel = document.getElementById('panel');
                          const btn = document.querySelector('#panel [data-match]');
                          const fieldset = document.querySelector('#panel fieldset');
                          const dot = document.getElementById('displayMismatchDot');
                          return {
                            path: location.pathname,
                            panelOpen: Boolean(panel?.open),
                            label: btn?.textContent?.trim() ?? null,
                            disabled: btn?.disabled ?? null,
                            hidden: btn?.hidden ?? null,
                            fieldsetDisabled: fieldset?.disabled ?? null,
                            dotHidden: dot?.hidden ?? null,
                          };
                        })()""",
                        session_id,
                    ),
                }

            def load_display_and_open_panel(disp_id: str) -> None:
                expected_name = next(
                    (d["name"] for d in status_state.get("displays") or [] if d.get("id") == disp_id),
                    "",
                )
                cdp.evaluate("document.getElementById('reconnect').click()", session_id)
                wait_until(
                    lambda: cdp.evaluate(
                        f"location.pathname === '/display/{disp_id}' && document.getElementById('displayButton')?.textContent?.trim() === {json.dumps(expected_name)}",
                        session_id,
                    ),
                    lambda: f"Timed out loading {disp_id} for notched fullscreen test: {match_diag()!r}",
                )
                cdp.evaluate("document.getElementById('displayButton').click()", session_id)
                wait_until(
                    lambda: cdp.evaluate(
                        "document.getElementById('panel')?.open === true && Boolean(document.querySelector('#panel [data-match]'))",
                        session_id,
                    ),
                    lambda: f"Timed out opening Display panel for {disp_id}: {match_diag()!r}",
                )

            cdp.evaluate(
                """(() => {
                  window.__trMock = { sw: 1280, sh: 832, dpr: 2, stageW: 1280, stageH: 800, fs: true };
                  Object.defineProperty(window, 'screen', {
                    configurable: true,
                    get: () => ({ width: window.__trMock.sw, height: window.__trMock.sh, availWidth: window.__trMock.sw, availHeight: window.__trMock.sh }),
                  });
                  Object.defineProperty(window, 'devicePixelRatio', {
                    configurable: true,
                    get: () => window.__trMock.dpr,
                  });
                  const viewer = document.getElementById('viewer');
                  const stage = document.getElementById('stage');
                  Object.defineProperty(document, 'fullscreenElement', {
                    configurable: true,
                    get: () => (window.__trMock.fs ? viewer : null),
                  });
                  stage.getBoundingClientRect = () => ({ left: 0, top: 0, width: window.__trMock.stageW, height: window.__trMock.stageH });
                })()""",
                session_id,
            )

            # Auto Match uses the same logical size at 2x, only once after a decoded frame.
            status_state.update(platform="macos", connections=1, sessions=[{"id": "smoke-1"}])
            status_state["displays"] = [{
                "id": "auto-1", "name": "Desktop", "primary": True, "isVirtual": False,
                "width": 1280, "height": 800, "pixelWidth": 1280, "pixelHeight": 800,
                "modes": [[1280, 800, 1], [1280, 800, 2]],
            }]
            mode_requests.clear()
            cdp.evaluate("window.__smokeFrame = null", session_id)
            load_display_and_open_panel("auto-1")
            wait_until(lambda: cdp.evaluate("!!window.__smokeFrame", session_id), "No mock video")
            if mode_requests or not cdp.evaluate(
                """document.querySelectorAll('#autoMatchMode button')[1]?.getAttribute('aria-pressed') === 'true'""", session_id
            ):
                raise RuntimeError("Auto Match default or frame gate failed")
            cdp.evaluate("window.__smokeFrame(); window.__smokeFrame()", session_id)
            wait_until(lambda: len(mode_requests) >= 1 and read_match_state()["disabled"], lambda: f"Auto Match failed: {match_diag()!r}")
            if mode_requests != [("/api/displays/auto-1/mode", {"width": 1280, "height": 800, "hiDPI": True})]:
                raise RuntimeError(f"Unexpected automatic mode changes: {mode_requests!r}")
            if not cdp.evaluate("""(() => {
                document.querySelectorAll('#autoMatchMode button')[0].click();
                return JSON.parse(localStorage.getItem('tailremote.display.auto-1')).autoMatch === false;
            })()""", session_id):
                raise RuntimeError("Did not persist automatic match opt-out")
            cdp.evaluate("document.getElementById('displayButton').click()", session_id)
            # Only the mock RTC sink is replaced. Exercise the real panel and binary input encoder.
            key_result = cdp.evaluate("""(() => {
              const button = document.getElementById('desktopKeysButton');
              const panel = document.getElementById('panel');
              const connection = document.getElementById('connection');
              connection.hidden = true;
              const tap = code => panel.querySelector('[data-key="' + code + '"]').click();
              const check = (condition, message) => { if (!condition) throw Error(message); };
              check(!button.hidden && !panel.open, 'desktop keys visibility');
              for (const [name, code] of Object.entries({
                mission:'ArrowUp', windows:'ArrowDown', previous:'ArrowLeft', next:'ArrowRight', switch:'Tab'
              })) {
                const [mod, bits] = code === 'Tab' ? ['MetaLeft', 8] : ['ControlLeft', 2];
                const expect = [[5,bits,mod],[5,bits,code],[6,bits,code],[6,0,mod]];
                for (const quick of [true, false]) {
                  button.click();
                  check(panel.open && panel.dataset.kind === 'keys', 'keys panel missing');
                  if (quick) panel.querySelector('[data-shortcut="' + name + '"]').click();
                  else {
                    tap(mod);
                    check(!window.__keys.length, 'modifier sent before chord completed');
                    tap(code);
                  }
                  if (quick && name === 'switch') {
                    check(panel.open && JSON.stringify(window.__keys) === JSON.stringify(expect.slice(0,3)),
                      'switcher released Command before selection');
                    panel.querySelector('[data-switch-key="Enter"]').click();
                  }
                  check(!panel.open && JSON.stringify(window.__keys) === JSON.stringify(expect),
                    name + ' ' + JSON.stringify(window.__keys));
                  window.__keys.length = 0;
                }
              }
              for (const [name, label, expected] of [
                ['desktop', 'F11', [[5,0,'F11'], [6,0,'F11']]],
                ['lock', '⌃⌘Q', [[5,2,'ControlLeft'], [5,10,'MetaLeft'], [5,10,'KeyQ'],
                               [6,10,'KeyQ'], [6,2,'MetaLeft'], [6,0,'ControlLeft']]],
              ]) {
                button.click();
                const action = panel.querySelector('[data-shortcut="' + name + '"]');
                check(action.querySelector('kbd').textContent === label, name + ' label');
                action.click();
                check(!panel.open && JSON.stringify(window.__keys) === JSON.stringify(expected),
                  name + ' ' + JSON.stringify(window.__keys));
                window.__keys.length = 0;
              }
              const startSwitch = () => {
                button.click();
                panel.querySelector('[data-shortcut="switch"]').click();
                check(panel.open && window.__keys.length === 3, 'missing app picker');
                window.__keys.length = 0;
              };
              const press = key => {
                const e = new KeyboardEvent('keydown', {key, bubbles:true, cancelable:true});
                document.activeElement.dispatchEvent(e);
                check(e.defaultPrevented, 'picker key leaked: ' + key);
              };
              startSwitch();
              const left = panel.querySelector('[data-switch-key="ArrowLeft"]');
              left.focus();
              left.click();
              press('ArrowRight');
              press('Tab');
              press('Enter');
              check(!panel.open && JSON.stringify(window.__keys) === JSON.stringify([
                [5,8,'ArrowLeft'],[6,8,'ArrowLeft'],[5,8,'ArrowRight'],[6,8,'ArrowRight'],
                [5,8,'Tab'],[6,8,'Tab'],[6,0,'MetaLeft']
              ]), 'picker navigation or release failed: ' + JSON.stringify(window.__keys));
              window.__keys.length = 0;
              const timeout = () => {
                const original = window.setTimeout;
                let expire;
                try {
                  window.setTimeout = (fn, ms, ...args) => {
                    if (ms === 15000) expire = fn;
                    return original(fn, ms, ...args);
                  };
                  press('ArrowRight');
                  window.__keys.length = 0;
                } finally {
                  window.setTimeout = original;
                }
                check(!!expire, 'picker timeout not armed');
                expire();
              };
              for (const cancel of [
                () => press('Escape'), () => panel.querySelector('[data-switch-key="Escape"]').click(),
                () => window.dispatchEvent(new Event('blur')), () => button.click(), timeout
              ]) {
                startSwitch();
                cancel();
                check(!panel.open && JSON.stringify(window.__keys) === JSON.stringify([
                  [5,8,'Escape'],[6,8,'Escape'],[6,0,'MetaLeft']
                ]), 'picker cancellation failed: ' + cancel + JSON.stringify(window.__keys));
                window.__keys.length = 0;
              }
              button.click();
              tap('ControlLeft');
              window.dispatchEvent(new Event('blur'));
              check(!panel.open && !window.__keys.length, 'blur sent a partial chord');
              button.click();
              tap('ShiftLeft');
              window.__channelOpen = false;
              tap('Enter');
              check(!panel.open && !window.__keys.length, 'closed channel accepted input');
              window.__channelOpen = true;
              button.click();
              tap('Enter');
              check(JSON.stringify(window.__keys) === JSON.stringify([[5,0,'Enter'],[6,0,'Enter']]), 'stuck modifier');
              connection.hidden = false;
              return true;
            })()""", session_id)
            if not key_result:
                raise RuntimeError("Desktop keyboard tests failed")
            # A real click on a host icon starts outside the viewer's controls.
            # Check the ordered RTC channel, including any unwanted Esc or duplicate click.
            cdp.evaluate("""(() => {
              const video = document.querySelector('#screen');
              Object.defineProperty(video, 'videoWidth', {configurable:true, value:1280});
              Object.defineProperty(video, 'videoHeight', {configurable:true, value:800});
              video.dispatchEvent(new Event('resize'));
              document.getElementById('connection').hidden = true;
              document.getElementById('desktopKeysButton').click();
              document.querySelector('[data-shortcut="switch"]').click();
              window.__wire.length = 0;
            })()""", session_id)
            x, y = cdp.evaluate("""(() => {
              const stage = document.getElementById('stage');
              const x = Math.floor(innerWidth / 2), y = Math.floor(innerHeight / 2);
              if (!stage.contains(document.elementFromPoint(x,y))) throw Error('test point outside video');
              return [x,y];
            })()""", session_id)
            for kind in ['mouseMoved', 'mousePressed', 'mouseReleased']:
                cdp.call("Input.dispatchMouseEvent", dict(type=kind, x=x, y=y, button="left",
                         clickCount=1), session_id=session_id)
            clicked = cdp.evaluate("""({
              wire: window.__wire.filter(([tag]) => [2,3,5,6].includes(tag)),
              open: document.querySelector('#panel').open
            })""", session_id)
            if clicked != {"wire": [[2,8],[3,8],[6,0]], "open": False}:
                raise RuntimeError(f"App switcher click was cancelled or leaked: {clicked}")
            cdp.evaluate("""(() => {
              const video = document.querySelector('#screen');
              delete video.videoWidth;
              delete video.videoHeight;
              video.dispatchEvent(new Event('resize'));
              document.getElementById('connection').hidden = true;
            })()""", session_id)
            status_state.update(connections=0, sessions=[])

            # 1) Notched MacBook fullscreen against macOS host
            status_state["platform"] = "macos"
            status_state["displays"] = [
                {
                    "id": "mac-1",
                    "name": "Mac Display",
                    "width": 1280,
                    "height": 832,
                    "pixelWidth": 2560,
                    "pixelHeight": 1664,
                    "primary": True,
                    "isVirtual": False,
                    "modes": [[1280, 832, 2], [1280, 800, 2], [1920, 1080, 1]],
                }
            ]
            mode_requests.clear()
            load_display_and_open_panel("mac-1")
            mac_before = read_match_state()
            if mac_before != {"label": "Match my screen (1280 × 800)", "disabled": False, "dotHidden": False}:
                raise RuntimeError(f"Notched macOS fullscreen pre-match mismatch: {mac_before!r}")

            cdp.evaluate("document.querySelector('#panel [data-match]').click()", session_id)
            wait_until(
                lambda: len(mode_requests) >= 1 and cdp.evaluate("document.querySelector('#panel [data-match]')?.disabled === true", session_id),
                lambda: f"Timed out waiting for notched macOS Match Screen POST: {match_diag()!r}",
            )
            if mode_requests[-1] != ("/api/displays/mac-1/mode", {"width": 1280, "height": 800, "hiDPI": True}):
                raise RuntimeError(f"Unexpected macOS mode POST payload: {mode_requests[-1]!r}")
            mac_after = read_match_state()
            if mac_after != {"label": "Matched (1280 × 800)", "disabled": True, "dotHidden": True}:
                raise RuntimeError(f"Notched macOS fullscreen post-match mismatch: {mac_after!r}")

            # 2) Notched MacBook fullscreen against Windows host
            status_state["platform"] = "windows"
            win_modes[:] = [{"width": 2560, "height": 1664}, {"width": 2560, "height": 1600}]
            status_state["displays"] = [
                {
                    "id": "win-1",
                    "name": "Win Display",
                    "width": 2560,
                    "height": 1664,
                    "pixelWidth": 2560,
                    "pixelHeight": 1664,
                    "primary": True,
                    "isVirtual": False,
                    "modes": list(win_modes),
                }
            ]
            mode_requests.clear()
            load_display_and_open_panel("win-1")
            win_before = read_match_state()
            if win_before != {"label": "Match my screen (2560 × 1600)", "disabled": False, "dotHidden": False}:
                raise RuntimeError(f"Notched Windows fullscreen pre-match mismatch: {win_before!r}")

            cdp.evaluate("document.querySelector('#panel [data-match]').click()", session_id)
            wait_until(
                lambda: len(mode_requests) >= 1 and cdp.evaluate("document.querySelector('#panel [data-match]')?.disabled === true", session_id),
                lambda: f"Timed out waiting for notched Windows Match Screen POST: {match_diag()!r}",
            )
            win_path, win_body = mode_requests[-1]
            if win_path != "/api/displays/win-1/mode" or win_body.get("width") != 2560 or win_body.get("height") != 1600:
                raise RuntimeError(f"Unexpected Windows mode POST payload: {mode_requests[-1]!r}")
            if not cdp.evaluate("document.getElementById('displayMismatchDot').hidden === true", session_id):
                raise RuntimeError("Windows #displayMismatchDot stayed visible after matching 2560x1600")

            # 3) External 1920x1080 display fullscreen (already matched)
            cdp.evaluate(
                """(() => {
                  window.__trMock = { sw: 1920, sh: 1080, dpr: 1, stageW: 1920, stageH: 1080, fs: true };
                  window.dispatchEvent(new Event('resize'));
                  document.dispatchEvent(new Event('fullscreenchange'));
                })()""",
                session_id,
            )
            status_state["platform"] = "macos"
            status_state["displays"] = [
                {
                    "id": "ext-1",
                    "name": "External 1080p",
                    "width": 1920,
                    "height": 1080,
                    "pixelWidth": 1920,
                    "pixelHeight": 1080,
                    "primary": True,
                    "isVirtual": False,
                    "modes": [[1920, 1080, 1]],
                }
            ]
            load_display_and_open_panel("ext-1")
            ext_state = read_match_state()
            if ext_state != {"label": "Matched (1920 × 1080)", "disabled": True, "dotHidden": True}:
                raise RuntimeError(f"External 1080p fullscreen match check failed: {ext_state!r}")

            # 4) Delayed stale /api/status across panel close + reopen while mode POST is in flight
            cdp.evaluate(
                """(() => {
                  window.__trMock = { sw: 1280, sh: 832, dpr: 2, stageW: 1280, stageH: 800, fs: true };
                  window.dispatchEvent(new Event('resize'));
                  document.dispatchEvent(new Event('fullscreenchange'));
                })()""",
                session_id,
            )
            status_state["platform"] = "macos"
            status_state["displays"] = [
                {
                    "id": "mac-race",
                    "name": "Mac Race Display",
                    "width": 1280,
                    "height": 832,
                    "pixelWidth": 2560,
                    "pixelHeight": 1664,
                    "primary": True,
                    "isVirtual": False,
                    "modes": [[1280, 832, 2], [1280, 800, 2]],
                }
            ]
            mode_requests.clear()
            load_display_and_open_panel("mac-race")
            post_gate = threading.Event()
            post_seen = threading.Event()
            stale_gate = threading.Event()
            race_hooks["mode_post_gate"] = post_gate
            race_hooks["mode_post_seen"] = post_seen
            cdp.evaluate("document.querySelector('#panel [data-match]').click()", session_id)
            if not post_seen.wait(timeout=5.0):
                raise RuntimeError("Timed out waiting for in-flight mode POST in panel-reopen race test")
            with race_hooks["lock"]:
                race_hooks["stale_held"] = 0
                race_hooks["stale_sent"] = 0
            race_hooks["stale_status_gate"] = stale_gate
            cdp.evaluate("document.getElementById('displayButton').click()", session_id)
            cdp.evaluate("document.getElementById('displayButton').click()", session_id)
            wait_until(
                lambda: race_hooks["stale_held"] >= 2,
                lambda: f"Timed out holding reopened panel stale /api/status responses: {race_hooks['stale_held']}",
            )
            post_gate.set()
            wait_until(
                lambda: len(mode_requests) >= 1 and cdp.evaluate("document.querySelector('#panel [data-match]')?.disabled === true && document.getElementById('displayMismatchDot')?.hidden === true", session_id),
                lambda: f"Reopened panel failed to reflect completed mode POST: {match_diag()!r}",
            )
            stale_gate.set()
            wait_until(
                lambda: race_hooks["stale_sent"] >= 2,
                "Timed out releasing held stale /api/status responses",
            )
            cdp.evaluate("fetch('/api/config', { cache: 'no-store' }).then(() => true)", session_id)
            race_hooks.pop("mode_post_gate", None)
            race_hooks.pop("mode_post_seen", None)
            race_hooks.pop("stale_status_gate", None)
            race_after = read_match_state()
            if race_after != {"label": "Matched (1280 × 800)", "disabled": True, "dotHidden": True}:
                raise RuntimeError(f"Stale /api/status overwrote applied mode after panel reopen: {race_after!r}")

            # 5) Regression (#42): connected Windows mode change stays on existing WebRTC session unless reconnectRequired
            cdp.evaluate(
                """(() => {
                  RTCPeerConnection.prototype.setRemoteDescription = () => Promise.resolve();
                  Object.defineProperty(RTCPeerConnection.prototype, 'connectionState', {
                    configurable: true,
                    get() { return 'connected'; },
                  });
                })()""",
                session_id,
            )
            status_state["platform"] = "windows"
            win_modes[:] = [{"width": 2560, "height": 1664}, {"width": 2560, "height": 1600}]
            status_state["displays"] = [
                {
                    "id": "win-seam",
                    "name": "Win Seamless",
                    "width": 2560,
                    "height": 1600,
                    "pixelWidth": 2560,
                    "pixelHeight": 1600,
                    "primary": True,
                    "isVirtual": True,
                    "modes": list(win_modes),
                }
            ]
            offers_before_load = len(offer_requests)
            load_display_and_open_panel("win-seam")
            wait_until(
                lambda: len(offer_requests) > offers_before_load,
                "Timed out waiting for initial connected Windows offer",
            )
            time.sleep(0.1)
            mode_requests.clear()
            offers_connected = len(offer_requests)
            cdp.evaluate(
                """(() => {
                  const sel = document.querySelector('#panel select');
                  if (!sel) throw new Error('Windows resolution <select> not found');
                  sel.value = '2560 × 1664';
                  sel.dispatchEvent(new Event('change'));
                })()""",
                session_id,
            )
            wait_until(
                lambda: len(mode_requests) >= 1,
                "Timed out waiting for seamless Windows mode POST",
            )
            seam_path, seam_body = mode_requests[-1]
            if seam_path != "/api/displays/win-seam/mode" or seam_body.get("sessionID") != "smoke-1" or seam_body.get("height") != 1664:
                raise RuntimeError(f"Unexpected seamless Windows mode POST: {mode_requests[-1]!r}")
            time.sleep(0.15)
            if len(offer_requests) != offers_connected:
                raise RuntimeError(f"Seamless Windows mode change unexpectedly reconnected: {offers_connected} -> {len(offer_requests)}")

            race_hooks["mode_reconnect_required"] = True
            cdp.evaluate(
                """(() => {
                  const sel = document.querySelector('#panel select');
                  if (!sel) throw new Error('Windows resolution <select> not found');
                  sel.value = '2560 × 1600';
                  sel.dispatchEvent(new Event('change'));
                })()""",
                session_id,
            )
            wait_until(
                lambda: len(offer_requests) == offers_connected + 1,
                lambda: f"Expected fallback reconnect when reconnectRequired=true: offers={len(offer_requests)} expected={offers_connected + 1}",
            )
            race_hooks.pop("mode_reconnect_required", None)

            kb_check = cdp.evaluate(
                """(() => {
                  const lockCalls = [];
                  let unlockCalls = 0;
                  let fsEl = null;
                  const origFsDesc = Object.getOwnPropertyDescriptor(Document.prototype, 'fullscreenElement');
                  const origKbDesc = Object.getOwnPropertyDescriptor(Navigator.prototype, 'keyboard');
                  try {
                    Object.defineProperty(document, 'fullscreenElement', {
                      configurable: true,
                      get: () => fsEl,
                    });
                    Object.defineProperty(navigator, 'keyboard', {
                      configurable: true,
                      value: {
                        lock(...args) {
                          lockCalls.push(args);
                          return Promise.reject(new DOMException('simulated', 'AbortError'));
                        },
                        unlock() {
                          unlockCalls += 1;
                        },
                      },
                    });
                    fsEl = document.getElementById('viewer');
                    document.dispatchEvent(new Event('fullscreenchange'));
                    const stage = document.getElementById('stage');
                    stage.focus();
                    const altDown = new KeyboardEvent('keydown', { code: 'AltLeft', key: 'Alt', altKey: true, cancelable: true, bubbles: true });
                    const tabDown = new KeyboardEvent('keydown', { code: 'Tab', key: 'Tab', altKey: true, cancelable: true, bubbles: true });
                    const tabUp = new KeyboardEvent('keyup', { code: 'Tab', key: 'Tab', altKey: true, cancelable: true, bubbles: true });
                    const altUp = new KeyboardEvent('keyup', { code: 'AltLeft', key: 'Alt', altKey: false, cancelable: true, bubbles: true });
                    stage.dispatchEvent(altDown);
                    stage.dispatchEvent(tabDown);
                    stage.dispatchEvent(tabUp);
                    stage.dispatchEvent(altUp);
                    fsEl = null;
                    document.dispatchEvent(new Event('fullscreenchange'));

                    Object.defineProperty(navigator, 'keyboard', { configurable: true, value: undefined });
                    fsEl = document.getElementById('viewer');
                    document.dispatchEvent(new Event('fullscreenchange'));
                    fsEl = null;
                    document.dispatchEvent(new Event('fullscreenchange'));

                    return {
                      lockCalls,
                      unlockCalls,
                      tabPrevented: tabDown.defaultPrevented,
                    };
                  } finally {
                    if (origFsDesc) Object.defineProperty(document, 'fullscreenElement', origFsDesc);
                    else delete document.fullscreenElement;
                    if (origKbDesc) Object.defineProperty(navigator, 'keyboard', origKbDesc);
                    else delete navigator.keyboard;
                  }
                })()""",
                session_id,
            )
            if kb_check != {"lockCalls": [[]], "unlockCalls": 1, "tabPrevented": True}:
                raise RuntimeError(f"Unexpected fullscreen Keyboard Lock check result: {kb_check!r}")

            # 6) Minified bundle upgrades H.264 Main (4d00/4d40) levels via mediaCapabilities
            codec_check = cdp.evaluate(
                """(async () => {
                  const origCreate = RTCPeerConnection.prototype.createOffer;
                  const origSetLocal = RTCPeerConnection.prototype.setLocalDescription;
                  const origMc = Object.getOwnPropertyDescriptor(Navigator.prototype, 'mediaCapabilities');
                  const offerSdp = [
                    'v=0', 'o=- 1 2 IN IP4 127.0.0.1', 's=-', 't=0 0',
                    'm=video 9 UDP/TLS/RTP/SAVPF 102 103 104',
                    'a=rtpmap:102 H264/90000',
                    'a=fmtp:102 level-asymmetry-allowed=1;packetization-mode=1;profile-level-id=4d001f',
                    'a=rtpmap:103 H264/90000',
                    'a=fmtp:103 level-asymmetry-allowed=1;packetization-mode=1;profile-level-id=4d401f',
                    'a=rtpmap:104 H264/90000',
                    'a=fmtp:104 level-asymmetry-allowed=1;packetization-mode=1;profile-level-id=42e01f',
                    '',
                  ].join('\\r\\n');
                  const run = (allowMain) => new Promise((resolve, reject) => {
                    localStorage.removeItem('tr.mc.v1');
                    Object.defineProperty(navigator, 'mediaCapabilities', {
                      configurable: true,
                      value: {
                        async decodingInfo(cfg) {
                          if (!allowMain && cfg.video.contentType.includes('profile-level-id=4d')) {
                            return { supported: false, smooth: false, powerEfficient: false };
                          }
                          return { supported: true, smooth: true, powerEfficient: true };
                        },
                      },
                    });
                    const timer = setTimeout(() => reject(new Error('Timed out waiting for setLocalDescription')), 5000);
                    RTCPeerConnection.prototype.createOffer = async () => ({ type: 'offer', sdp: offerSdp });
                    RTCPeerConnection.prototype.setLocalDescription = async (desc) => {
                      clearTimeout(timer);
                      resolve([...desc.sdp.matchAll(/profile-level-id=([0-9a-f]{6})/g)].map((m) => m[1]));
                    };
                    document.getElementById('reconnect').click();
                  });
                  try {
                    return {
                      allowMain: await run(true),
                      rejectMain: await run(false),
                    };
                  } finally {
                    localStorage.removeItem('tr.mc.v1');
                    RTCPeerConnection.prototype.createOffer = origCreate;
                    RTCPeerConnection.prototype.setLocalDescription = origSetLocal;
                    if (origMc) Object.defineProperty(navigator, 'mediaCapabilities', origMc);
                    else delete navigator.mediaCapabilities;
                  }
                })()""",
                session_id,
            )
            if codec_check != {
                "allowMain": ["4d0034", "4d4034", "42e034"],
                "rejectMain": ["4d001f", "4d401f", "42e034"],
            }:
                raise RuntimeError(f"Unexpected H.264 Main level check result: {codec_check!r}")

            # iPadOS desktop browsing can have a fine pointer and a Macintosh UA.
            # Simulate this branch with a fresh display preference in the temporary profile.
            status_state.update(platform="macos", connections=1, sessions=[{"id": "smoke-1"}])
            status_state["displays"] = [{
                "id": "auto-1", "name": "Desktop", "primary": True, "isVirtual": False,
                "width": 1280, "height": 800, "pixelWidth": 1280, "pixelHeight": 800,
                "modes": [[1280, 800, 1], [1280, 800, 2]],
            }]
            mode_requests.clear()
            cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": """
                Object.defineProperty(navigator, 'platform', {get: () => 'MacIntel'});
                Object.defineProperty(navigator, 'maxTouchPoints', {get: () => 5});
                Object.defineProperty(window, 'screen', {get: () => ({width:1280, height:800})});
                Object.defineProperty(window, 'devicePixelRatio', {get: () => 2});
                localStorage.removeItem('tailremote.display.auto-1');
            """}, session_id=session_id)
            cdp.evaluate("window.__smokeFrame = null", session_id)
            cdp.call("Page.navigate", {"url": f"http://127.0.0.1:{port}/"}, session_id=session_id)
            wait_until(lambda: cdp.evaluate("!!window.__smokeFrame", session_id), "No tablet mock video")
            tablet_ok = cdp.evaluate("""(() => {
              window.__smokeFrame();
              const button = document.getElementById('displayButton');
              button.click();
              const manualOnly = !!document.querySelector('#panel [data-match]') && !document.getElementById('autoMatchMode');
              button.click();
              document.getElementById('qualityButton').click();
              return manualOnly && document.getElementById('desktopKeysButton').hidden &&
                document.querySelectorAll('#codingMode button')[0]?.getAttribute('aria-pressed') === 'true';
            })()""", session_id)
            time.sleep(0.15)
            if not tablet_ok or mode_requests:
                raise RuntimeError(f"Tablet defaults changed: {tablet_ok!r}, {mode_requests!r}")

            with diag.lock:
                errors = (
                    [f"console.error: {e}" for e in diag.console_errors]
                    + [f"pageerror: {e}" for e in diag.page_errors]
                    + [f"http: {e}" for e in diag.http_errors]
                )
            if errors:
                print("web_smoke.py: FAIL", file=sys.stderr)
                for err in errors:
                    print(f"  - {err}", file=sys.stderr)
                return 1

            elapsed = time.monotonic() - start
            print(f"web_smoke.py: PASS ({elapsed:.2f}s, 0 console/page/HTTP errors)")
            return 0
        finally:
            if cdp is not None:
                try:
                    cdp.call("Browser.close")
                except Exception:
                    pass
                cdp.close()
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    sys.exit(main())
