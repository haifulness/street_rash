/**
 * One rider's controls for one simulation tick.
 * Humans produce it from the keyboard, bots from the AI; the sim treats both the same.
 */
export interface InputCommand {
  /** 0..1 — W */
  throttle: number;
  /** 0..1 — S */
  brake: number;
  /** -1 (left, A) .. 1 (right, D) */
  steer: number;
  /** Space held */
  swing: boolean;
  /** Enter held */
  nitro: boolean;
}

export const NEUTRAL_INPUT: Readonly<InputCommand> = Object.freeze({
  throttle: 0,
  brake: 0,
  steer: 0,
  swing: false,
  nitro: false,
});
