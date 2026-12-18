import { SIM_HZ } from '@street-rash/shared';

export type NitroPhase = 'ready' | 'active' | 'cooldown';

/** Enter fires a boost when ready; after it runs out a cooldown starts. Counted in ticks for determinism. */
export class Nitro {
  phase: NitroPhase = 'ready';
  ticksLeft = 0;
  private wasPressed = false;

  constructor(
    private durationTicks: number,
    private cooldownTicks: number,
  ) {}

  static fromSeconds(durationSec: number, cooldownSec: number): Nitro {
    return new Nitro(Math.round(durationSec * SIM_HZ), Math.round(cooldownSec * SIM_HZ));
  }

  /** Change timings (e.g. after an upgrade). A boost or cooldown in progress keeps its remaining time. */
  configure(durationSec: number, cooldownSec: number): void {
    this.durationTicks = Math.round(durationSec * SIM_HZ);
    this.cooldownTicks = Math.round(cooldownSec * SIM_HZ);
  }

  get active(): boolean {
    return this.phase === 'active';
  }

  /** 0..1: boost left while active, cooldown elapsed while cooling down, 1 when ready. */
  get fraction(): number {
    if (this.phase === 'active') return this.ticksLeft / this.durationTicks;
    if (this.phase === 'cooldown') return 1 - this.ticksLeft / this.cooldownTicks;
    return 1;
  }

  /**
   * Advance one tick. Fires on the press (not while held), so holding Enter through a cooldown
   * does not auto-fire the moment it ends.
   * @returns the phase change this tick, if any
   */
  update(pressed: boolean, allowed: boolean): 'started' | 'ended' | 'ready' | null {
    const justPressed = pressed && !this.wasPressed;
    this.wasPressed = pressed;

    if (this.phase === 'ready') {
      if (justPressed && allowed) {
        this.phase = 'active';
        this.ticksLeft = this.durationTicks;
        return 'started';
      }
      return null;
    }
    this.ticksLeft--;
    if (this.ticksLeft > 0) return null;
    if (this.phase === 'active') {
      this.phase = 'cooldown';
      this.ticksLeft = this.cooldownTicks;
      return 'ended';
    }
    this.phase = 'ready';
    this.ticksLeft = 0;
    return 'ready';
  }

  /**
   * Cut the cooldown by `fraction` of its full length (1: ready now), e.g. as a reward for a hit.
   * No effect while ready or boosting.
   * @returns true when this made the boost ready
   */
  recharge(fraction: number): boolean {
    if (this.phase !== 'cooldown') return false;
    this.ticksLeft -= Math.round(fraction * this.cooldownTicks);
    if (this.ticksLeft > 0) return false;
    this.phase = 'ready';
    this.ticksLeft = 0;
    return true;
  }

  /** Stop an active boost early (e.g. on crash) and start the cooldown. */
  cancel(): boolean {
    if (this.phase !== 'active') return false;
    this.phase = 'cooldown';
    this.ticksLeft = this.cooldownTicks;
    return true;
  }
}
