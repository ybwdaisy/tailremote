# TailRemote Lock for macOS

This branch adapts [TailRemote v2.3.1](https://github.com/LewisOrton/tailremote/tree/v2.3.1) for a single external display. The upstream license and third-party notices apply. The fork is independent of the upstream project.

## Session behavior

- Each new remote desktop offer requires confirmation that macOS has locked. The host verifies a stable lock and a software blackout before negotiation. It checks again before capture and before accepting the first image. Failure to confirm blocks the stream.
- The display helper changes the color transfer table of one supported external monitor. It does not turn off the monitor. The vendor and model filter in `macos/Privacy/Panel.h` is deliberately narrow. Do not rely on privacy for other or additional displays.
- After **180 seconds** without input in an unlocked remote session, the Mac locks and the display stays covered. The connection remains available. Normal local use has no timer from this application.
- Physical input takes priority. The Bluetooth mouse filter matches hardware reports to pointer activity, rejects small oscillations and treats deliberate motion, clicks and scrolling as takeover signals. Keyboard input does not require pointer movement. The helper does not log input content.
- On takeover, the helper keeps the display covered while confirming lock. The host invalidates old offers and closes all of its desktop transports. The helper checks lock again before restoring the panel. Old tabs require manual reconnect. Closing the last viewer also locks before restoring.
- This policy applies to this host only. Other screen-sharing services and separate installations remain independent. Locking the desktop does not replace network access controls.

## Using both versions on one tailnet

TailRemote Lock connects to other desktops on HTTPS port 7444 first, then tries 7443 for upstream TailRemote. The device list shows one entry per Tailscale node. The app checks the service again when opening the viewer and remembers the last working port in the wake cache.

This Mac continues to serve only on port 7444. From a computer running upstream TailRemote v2.3.1, open the private 7444 URL in a browser. Its device list checks only port 7443.

## Build and run

Use a Mac with Xcode tools and CMake. From the repository root run

```sh
bash tailrtc/scripts/build_mbedtls_min.sh
bash macos/build-lock.sh
```

Copy the resulting `macos/dist/TailRemote Lock.app` to Applications. The build uses an ad hoc signature. Rebuilding may require renewed screen capture and accessibility approvals. Enable login launch in the app if desired. Use the private Tailscale HTTPS address displayed by the app on port 7444. The local listener is on loopback port 17582. Automatic upstream installation and updates are disabled on this branch.

The lock call relies on a private macOS API. Validate lock, takeover, timeout and restoration locally after OS updates before relying on unattended access.

## Updating a personally signed installation

Run `./update.sh` on the `lock` branch to deploy **the current local checkout**, including uncommitted changes. Review the source first. The updater never pulls changes, schedules tasks, or modifies system privacy settings.

This command is for an existing, healthy `/Applications/TailRemote Lock.app` using Apple Development signing for both the app and LockPanel. It requires Python 3, Xcode tools, the local mbedTLS build above, Tailscale and the private HTTPS service on port 7444. The ad hoc build described above cannot be used to initialize this workflow.

Once per Mac, run `./update.sh init` to pin the installed certificate fingerprint, team and Tailscale hostname in `~/.config/tailremote-lock/update.json` (mode 600). The signing key stays in Keychain. The first update builds native code unless you **know** the installed app was built from this checkout and use `./update.sh init --adopt-current` instead. Adoption compares the web resources and trusts your assertion about the native sources. Initialization refuses to overwrite an existing config. A changed signing identity requires a separately reviewed migration.

| Command | Effect |
| --- | --- |
| `./update.sh --dry-run` | Print the plan, either `none`, `web` or `native` |
| `./update.sh` | Wait up to 120 seconds for viewers, build, sign, back up, install and verify |
| `./update.sh --wait 0` | Stop immediately if a viewer is connected and an update is needed |
| `./update.sh --native --stage` | Build and sign a disposable native release without installing it |
| `./update.sh status` | Show session counts, permissions and remote unlock service state |
| `./update.sh verify` | Check the signature, HTTPS resources, permissions and service stability |
| `./update.sh rollback BACKUP_NAME` | Restore a verified same-identity bundle by folder name, keeping current settings |

Web changes reuse the installed native code. A changed native source or dependency, an unknown installation, or `--native` triggers an isolated release build. This keeps SwiftPM changes out of the checkout. No change means no signing or restart. The updater never disconnects a viewer deliberately. Closing the last viewer may lock the Mac.

Before switching, the updater verifies the signing requirements in both directions, backs up the app and settings under `~/Library/Application Support/TailRemoteLock-Backups/` and prints the rollback command. Treat that directory as private. It switches bundles on the same volume and checks the running service. On failure it attempts to restore the previous app only when safe. If a viewer has joined or process state is uncertain, inspect `./update.sh status` before retrying. Do not delete the local authentication key.

An existing remote unlock registration is preserved. A `compatible` daemon is still running the earlier signed binary. Changes to that daemon require a separate restart and validation before relying on the new behavior. Verification never locks the screen or injects input.

## Checks

```sh
python3 -I -B tests/test_update_lock.py
# Optional macOS test using the configured signing identity on temporary copies
LOCK_TEST_SIGN=1 python3 -I -B tests/test_update_lock.py
node --test tests/local-takeover.test.mjs tests/client-id.test.mjs tests/i18n.test.mjs tests/rtc-stats.test.mjs
cd macos
TAILREMOTE_SKIP_WEBRTC=1 swift test --filter 'PeerPortTests|WakeOnLANTests|LocalTakeoverTests|SessionLockGateTests|PlatformPowerTests|testEvaluateServeConfig'
"dist/TailRemote Lock.app/Contents/Helpers/LockPanel" --self-test
"dist/TailRemote Lock.app/Contents/MacOS/TailRemote" --privacy-check
```

The optional `--privacy-smoke` command on the app executable performs a real lock and briefly blanks the monitor. Use only while physically present with no active sessions. It discards the first captured buffer without encoding it and leaves the Mac locked.

## Low-latency coding

Desktop viewers default to **Low-latency coding** in the Stream panel. Touch viewers and
iOS keep their previous default (off). Saved choices take precedence for each display.
The mode requests the browser's minimum video jitter buffer without reconnecting or changing resolution, audio, frame rate, or bitrate.
Turn it off to restore the adaptive buffer if the picture stutters. An unsupported browser
shows a message in the panel.

For a fair comparison, keep the same display, zoom, quality preset and codec. Enable the
stats HUD, type and scroll for 15 seconds in each mode, and compare RTT, buffer, decode time,
frame rate and packet loss. Buffer and decode are interval averages per frame reported by
the browser. They do not measure total keyboard-to-screen latency. The Coding indicator
means the receiver accepted a request for minimum buffering. Actual delay may be higher.

## Match on connect

Desktop browsers default to **Match on connect** in the Display panel. After the first
video frame, a single viewer can match a physical Mac display to the viewer's current
screen size and scale, including a change from 1× to 2× at the same logical resolution.
Only exact supported modes are used. If unavailable, the current mode stays in place.
Turning the setting off saves that choice for the next connection. Manual changes
remain available. The host's existing restore policy applies after the last disconnect.
This setting leaves iOS and virtual display handling unchanged.

## Desktop keyboard

In a connected desktop browser, open **Keys** in the viewer toolbar. For a Mac
host, choose Mission Control, App windows, Previous desktop, Next desktop,
Show desktop (F11), Lock screen (Control–Command–Q) or Switch apps.
Lock screen immediately locks the remote Mac. Show desktop toggles the desktop. These use the default macOS shortcuts, so custom shortcuts
on the host may produce different results.

**Switch apps** keeps Command held while the Mac's app switcher is visible.
Click an app icon in the remote picture to switch directly, or use the arrows
or Tab to choose, then Select or Enter to switch. Escape,
Cancel, closing the panel or 15 seconds of inactivity cancels the selection.
For a quick switch to the last app, click **⌘ Cmd** and then **Tab** instead.

For a custom combination, select one or more modifiers and click a key in the
panel. For example, click **⌃ Ctrl** and then **↑**. Selecting a modifier alone
sends nothing. Click it again to deselect it, or dismiss the panel to cancel.
After sending a combination the panel closes and focus returns to the desktop.
Touch devices keep the existing mobile keyboard.
