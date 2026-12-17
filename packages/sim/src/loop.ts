import { SIM_DT } from '@street-rash/shared';

/**
 * Fixed-timestep accumulator. Feed it real frame time; it tells you how many sim steps to run
 * and the interpolation factor for rendering between the last two sim states.
 */
// Absorbs float rounding so e.g. 0.25 - 0.1 - 0.1 + 0.05 still counts as one full 0.1 step.
const EPSILON = 1e-9;

export class FixedStepLoop {
  private accumulator = 0;

  /**
   * @param dt fixed step in seconds
   * @param maxStepsPerFrame cap that prevents a death spiral after a long stall (tab hidden, breakpoint)
   */
  constructor(
    readonly dt: number = SIM_DT,
    readonly maxStepsPerFrame: number = 5,
  ) {}

  /**
   * Add elapsed real time and run `step` as many times as it fits.
   * @returns alpha in [0, 1): how far the render time is between the previous and current sim state
   */
  advance(frameSeconds: number, step: () => void): number {
    this.accumulator += Math.max(0, frameSeconds);
    let steps = 0;
    while (this.accumulator >= this.dt - EPSILON && steps < this.maxStepsPerFrame) {
      step();
      this.accumulator -= this.dt;
      steps++;
    }
    if (steps === this.maxStepsPerFrame && this.accumulator >= this.dt - EPSILON) {
      // Drop the time we could not simulate instead of trying to catch up forever.
      this.accumulator %= this.dt;
    }
    this.accumulator = Math.max(0, this.accumulator);
    return this.accumulator / this.dt;
  }
}
