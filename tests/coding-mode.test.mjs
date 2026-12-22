import assert from 'node:assert/strict';
import test from 'node:test';
import { createJitterBufferController } from '../web/codec.js';
import { videoTiming } from '../web/overlay.js';

function setup(t, coding = false) {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const pc = {
    connectionState: 'connected',
    getStats: async () => [{ type: 'candidate-pair', nominated: true, state: 'succeeded', currentRoundTripTime: 0.086 }],
  };
  const jb = createJitterBufferController(pc, () => true, coding);
  t.after(() => jb.stop());
  const receiver = { jitterBufferTarget: null };
  jb.setReceiver(receiver);
  return { pc, jb, receiver };
}

test('normal mode adapts to RTT, coding mode requests minimum immediately and restores the latest target', async t => {
  const { pc, jb, receiver } = setup(t);
  jb.start();
  t.mock.timers.tick(200);
  await new Promise(setImmediate);
  assert.equal(receiver.jitterBufferTarget, 50);
  jb.setCoding(true);
  assert.equal(receiver.jitterBufferTarget, 0);
  assert.equal(jb.codingApplied, true);
  pc.getStats = async () => [{ type: 'candidate-pair', selected: true, currentRoundTripTime: 0.025 }];
  t.mock.timers.tick(400);
  await new Promise(setImmediate);
  assert.equal(receiver.jitterBufferTarget, 0);
  jb.setCoding(false);
  assert.equal(receiver.jitterBufferTarget, 30);
  assert.equal(jb.codingApplied, false);
});

test('saved preference applies to first and replacement tracks and can revert before a stats sample', t => {
  const { jb, receiver } = setup(t, true);
  assert.equal(receiver.jitterBufferTarget, 0);
  const next = { jitterBufferTarget: null };
  jb.setReceiver(next);
  assert.equal(next.jitterBufferTarget, 0);
  jb.setCoding(false);
  assert.equal(next.jitterBufferTarget, null);
});

test('legacy playout hint uses seconds and unsupported receivers fail gracefully', async t => {
  const { jb } = setup(t, true);
  const legacy = { set jitterBufferTarget(_) { throw new TypeError(); }, playoutDelayHint: null };
  jb.setReceiver(legacy);
  assert.equal(legacy.playoutDelayHint, 0);
  jb.start();
  t.mock.timers.tick(200);
  await new Promise(setImmediate);
  jb.setCoding(false);
  assert.equal(legacy.playoutDelayHint, 0.05);
  jb.setReceiver({});
  jb.setCoding(true);
  assert.equal(jb.codingApplied, false);
});

test('retiring a pending probe prevents writes and rescheduling', async t => {
  const { jb, pc, receiver } = setup(t);
  let resolve;
  let samples = 0;
  pc.getStats = () => { samples++; return new Promise(done => { resolve = done; }); };
  jb.start();
  t.mock.timers.tick(200);
  jb.stop();
  resolve([{ type: 'candidate-pair', selected: true, currentRoundTripTime: 0.2 }]);
  await new Promise(setImmediate);
  t.mock.timers.tick(10000);
  assert.equal(samples, 1);
  assert.equal(receiver.jitterBufferTarget, null);
});

test('HUD reports interval means per emitted or decoded frame and ignores counter resets', () => {
  const a = { id: 'a', ssrc: 1, jitterBufferDelay: 4, jitterBufferEmittedCount: 20, totalDecodeTime: 2, framesDecoded: 20 };
  const b = { ...a, jitterBufferDelay: 4.25, jitterBufferEmittedCount: 30, totalDecodeTime: 2.125, framesDecoded: 45 };
  assert.deepEqual(videoTiming(b, a), { buffer: 25, decode: 5 });
  assert.deepEqual(videoTiming(a, b), { buffer: null, decode: null });
  assert.deepEqual(videoTiming(b, b), { buffer: null, decode: null });
  assert.deepEqual(videoTiming({ ...b, jitterBufferDelay: undefined }, a), { buffer: null, decode: 5 });
  assert.deepEqual(videoTiming(b, undefined), {});
  assert.deepEqual(videoTiming({ ...b, ssrc: 2 }, a), {});
});
