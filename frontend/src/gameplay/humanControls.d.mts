import type { RaceControls } from './racing.mjs';
export const HUMAN_CONTROL_CODES: Set<string>;
export function createHumanControls(): {
  enqueue(code: string, down: boolean, at: number): void;
  sampleAt(at: number, responsive?: boolean): RaceControls;
  reset(at?: number): void;
};
export function createInputClock(): { reset(now: number): void; advance(now: number): number[] };
