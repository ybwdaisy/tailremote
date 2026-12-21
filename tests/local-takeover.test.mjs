import test from 'node:test';
import assert from 'node:assert/strict';
import { viewerEpoch } from '../web/api.js';

test('inactive tabs cannot resume a previous epoch until manual reconnect', () => {
  const items = new Map();
  const storage = { getItem: k => items.get(k), setItem: (k, v) => items.set(k,v), removeItem: k => items.delete(k) };
  const viewer = viewerEpoch(storage);
  assert.equal(viewer.pin('first'), 'first');
  assert.equal(viewer.pin('next'), 'first');
  const restored = viewerEpoch(storage);
  assert.equal(restored.pin('next'), 'first');
  restored.manualReconnect();
  assert.equal(restored.pin('next'), 'next');
  assert.equal(viewer.pin('next'), 'first');
});

test('storage disabled: automatic reconnect still uses the old generation', () => {
  const blocked = () => { throw Error('disabled'); };
  const viewer = viewerEpoch({getItem: blocked, setItem: blocked, removeItem: blocked});
  assert.equal(viewer.pin('old'), 'old');
  assert.equal(viewer.pin('new'), 'old');
  viewer.manualReconnect();
  assert.equal(viewer.pin('new'), 'new');
});
