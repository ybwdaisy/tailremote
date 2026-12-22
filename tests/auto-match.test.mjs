import test from 'node:test';
import assert from 'node:assert/strict';
import { autoMatchDisplay, isDesktopViewer, viewerModePrefs } from '../web/display-mode.js';

test('desktop defaults on, with independent saved opt-outs per display', () => {
  assert.equal(isDesktopViewer(false, { platform: 'MacIntel', maxTouchPoints: 0 }), true);
  assert.deepEqual(viewerModePrefs({}, true), { coding: true, autoMatch: true });
  assert.deepEqual(viewerModePrefs({ coding: false }, true), { coding: false, autoMatch: true });
  assert.deepEqual(viewerModePrefs({ autoMatch: false }, true), { coding: true, autoMatch: false });
});

test('phones, iPads with desktop UA and touch viewers keep previous coding settings and no new switch', () => {
  for (const [touch, nav] of [
    [false, { userAgent: 'iPhone' }], [false, { userAgent: 'iPad' }],
    [false, { platform: 'MacIntel', maxTouchPoints: 5 }], [false, { userAgent: 'Macintosh', maxTouchPoints: 5 }],
    [false, { userAgent: 'Android' }], [true, {}],
  ]) {
    const desktop = isDesktopViewer(touch, nav);
    assert.equal(desktop, false);
    assert.deepEqual(viewerModePrefs({}, desktop), { coding: false });
    assert.deepEqual(viewerModePrefs({ coding: true, autoMatch: true }, desktop), { coding: true });
  }
});

function fixture(t) {
  const old = { screen: globalThis.screen, window: globalThis.window };
  const screen = { width: 1920, height: 1080 };
  Object.assign(globalThis, { screen, window: { devicePixelRatio: 2 } });
  t.after(() => Object.assign(globalThis, old));
  const display = { ...screen, id: 'a/b', pixelWidth: 1920, pixelHeight: 1080, modes: [[1920, 1080, 2]] };
  const status = { platform: 'macos', connections: 1, sessions: [{ id: 's1' }], displays: [display] };
  const calls = [];
  const run = (isCurrent = () => true) => autoMatchDisplay('s1', display.id, isCurrent, async (...args) => {
    calls.push(args);
    if (args[0] === '/api/status') return status;
    return { ...display, pixelWidth: 3840, pixelHeight: 2160 };
  });
  return { display, status, calls, run };
}

test('match upgrades 1x to 2x at identical logical dimensions, no repeat when already matched', async t => {
  const { status, calls, run } = fixture(t);
  const updated = await run();
  assert.equal(updated.pixelWidth, 3840);
  assert.deepEqual(calls[1], ['/api/displays/a%2Fb/mode', 'POST', { width: 1920, height: 1080, hiDPI: true }]);
  status.displays = [updated];
  assert.equal(await run(), undefined);
  assert.equal(calls.length, 3);
});

test('multi-viewer, wrong session, virtual, unsupported or unknown modes never post', async t => {
  const { display, status, calls, run } = fixture(t);
  const original = { ...status };
  for (const change of [
    { connections: 2 }, { sessions: [{ id: 'other' }] }, { platform: 'windows' }, { displayModes: false },
    { displays: [] }, { displays: [{ ...display, isVirtual: true }] },
    { displays: [{ ...display, modes: [[1920, 1080, 1]] }] }, { displays: [{ ...display, modes: undefined }] },
  ]) {
    Object.assign(status, original, change);
    assert.equal(await run(), undefined);
  }
  assert.ok(calls.every(([path]) => path === '/api/status'));
});

test('cancel before posting and ignore stale replies after display switches', async t => {
  const { calls, run } = fixture(t);
  let active = true;
  const check = run(() => active);
  active = false;
  assert.equal(await check, undefined);
  assert.equal(calls.length, 1);
  active = true;
  const pending = run(() => active);
  await Promise.resolve();
  active = false;
  assert.equal(await pending, undefined);
  assert.equal(calls.length, 3);
});
