/** Unity legacy Input Manager keyboard axis: sensitivity/gravity 3, snap enabled.
 * Physical-key edges are consumed on the fixed simulation clock, never render FPS.
 */
export const HUMAN_CONTROL_CODES = new Set(['KeyW', 'ArrowUp', 'KeyS', 'ArrowDown', 'Space', 'KeyA', 'ArrowLeft', 'KeyD', 'ArrowRight', 'KeyR']);
export function createHumanControls() {
  let queue = [], keys = new Set(), steer = 0, lastEdge = -Infinity, sampled = -Infinity;
  const reset = (at = 0) => { queue = []; keys.clear(); steer = 0; lastEdge = sampled = at; };
  const enqueue = (code, down, at) => {
    if (!HUMAN_CONTROL_CODES.has(code)) return;
    if (!Number.isFinite(at) || at < lastEdge || at < sampled || queue.length >= 256) throw new Error('Keyboard timing lost. Resume to start with neutral controls.');
    lastEdge = at; queue.push({ code, down, at });
  };
  const sampleAt = (at, responsive = true) => {
    if (!Number.isFinite(at) || at < sampled) throw new Error('Keyboard clock moved backwards.');
    sampled = at;
    while (queue.length && queue[0].at <= at + 1e-7) { const edge = queue.shift(); if (edge.down) keys.add(edge.code); else keys.delete(edge.code); }
    const held = (...codes) => codes.some(code => keys.has(code));
    const target = Number(held('KeyD', 'ArrowRight')) - Number(held('KeyA', 'ArrowLeft'));
    if (!responsive) steer = target;
    else {
      if (target * steer < 0) steer = 0;
      steer += Math.sign(target - steer) * Math.min(Math.abs(target - steer), 3 / 60);
    }
    return { throttle: Number(held('KeyW', 'ArrowUp')), brake: Number(held('KeyS', 'ArrowDown', 'Space')), steer, reset: Number(held('KeyR')) };
  };
  return { enqueue, sampleAt, reset };
}

/** Gaffer fixed-step accumulator expressed as integer tick boundaries.
 * A stall over 250ms fails closed instead of applying stale input/catchup bursts.
 */
export function createInputClock() {
  let anchor = 0, tick = 0, previous = 0;
  return {
    reset(now) { anchor = previous = now; tick = 0; },
    advance(now) {
      if (!Number.isFinite(now) || now < previous || now - previous > 250) throw new Error('Race paused after a timing stall. Resume to continue.');
      previous = now;
      const due = Math.floor((now - anchor) * 60 / 1000 + 1e-7);
      const times = [];
      while (tick < due) times.push(anchor + ++tick * 1000 / 60);
      return times;
    },
  };
}
