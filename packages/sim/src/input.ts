import type { InputCommand } from '@street-rash/shared';

const clamp = (v: number, min: number, max: number): number =>
  Number.isFinite(v) ? Math.min(max, Math.max(min, v)) : 0;

/** Clamp an input to its legal ranges; non-finite values become 0. Inputs may come from the network later. */
export function sanitizeInput(cmd: InputCommand): InputCommand {
  return {
    throttle: clamp(cmd.throttle, 0, 1),
    brake: clamp(cmd.brake, 0, 1),
    steer: clamp(cmd.steer, -1, 1),
    swing: cmd.swing === true,
    nitro: cmd.nitro === true,
  };
}
