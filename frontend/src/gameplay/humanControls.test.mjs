import test from 'node:test';
import assert from 'node:assert/strict';
import { createHumanControls, createInputClock } from './humanControls.mjs';
import { createRace, stepRace } from './racing.mjs';

for (const duration of [20, 50, 100]) test(`${duration}ms taps survive 30/60/120 FPS with identical physics`, () => {
  const run = fps => {
    const controller = createHumanControls(); const clock = createInputClock(); clock.reset(0);
    const events = [[3005, 'KeyW', true], [3005, 'KeyD', true], [3005 + duration, 'KeyD', false], [3205, 'KeyW', false]];
    const applied = []; const state = createRace(7); let edge = 0;
    for (let frame = 1; frame <= fps * 4; frame++) {
      const now = frame * 1000 / fps;
      while (events[edge]?.[0] <= now) { const [at, code, down] = events[edge++]; controller.enqueue(code, down, at); }
      for (const at of clock.advance(now)) { const controls = controller.sampleAt(at); applied.push(controls); stepRace(state, controls, 1); }
    }
    assert(applied.some(c => c.steer > 0)); assert(applied.some(c => c.throttle === 1));
    return { applied, state };
  };
  assert.deepEqual(run(30), run(60)); assert.deepEqual(run(60), run(120));
});
test('Unity axis rises and releases at 3 units/s, snaps opposite and neutralizes opposed keys', () => {
  const c = createHumanControls(); c.enqueue('KeyD', true, 0);
  assert.equal(c.sampleAt(1000 / 60).steer, .05);
  c.enqueue('KeyD', false, 17); assert.equal(c.sampleAt(2000 / 60).steer, 0);
  c.enqueue('KeyD', true, 34); assert.equal(c.sampleAt(50).steer, .05);
  c.enqueue('KeyA', true, 51); assert.equal(c.sampleAt(200 / 3).steer, 0);
  c.enqueue('KeyD', false, 67); assert.equal(c.sampleAt(250 / 3).steer, -.05);
  c.enqueue('KeyA', false, 84); c.enqueue('KeyD', true, 85);
  assert.equal(c.sampleAt(100).steer, .05);
});
test('physical aliases preserve other held keys and digital controls are immediate', () => {
  const c = createHumanControls(); c.enqueue('KeyW', true, 0); c.enqueue('ArrowUp', true, 1); c.enqueue('KeyW', false, 2);
  c.enqueue('Space', true, 3); c.enqueue('KeyR', true, 4);
  assert.deepEqual(c.sampleAt(17), { throttle: 1, brake: 1, steer: 0, reset: 1 });
  c.reset(20); assert.deepEqual(c.sampleAt(37), { throttle: 0, brake: 0, steer: 0, reset: 0 });
});
test('rejects invalid/nonmonotonic edges and overflow, resets fail-closed', () => {
  const c = createHumanControls(); assert.throws(() => c.enqueue('KeyD', true, NaN)); c.reset(0);
  c.enqueue('KeyD', true, 20); assert.throws(() => c.enqueue('KeyD', false, 19)); c.reset(0);
  for (let i = 0; i < 256; i++) c.enqueue('KeyD', i % 2 === 0, i);
  assert.throws(() => c.enqueue('KeyD', true, 256)); c.reset(300); assert.equal(c.sampleAt(317).steer, 0);
});
test('clock anchors at zero, bounds catchup and resets after stalls', () => {
  const c = createInputClock(); c.reset(0); assert.equal(c.advance(1000 / 30).length, 2);
  assert.throws(() => c.advance(1000)); c.reset(1000); assert.equal(c.advance(1000 + 1000 / 60).length, 1);
});
