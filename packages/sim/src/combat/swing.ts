import { SIM_HZ, type WeaponDef } from '@street-rash/shared';
import type { Side } from './target-side';

/** Where a swing is. Only READY accepts a new swing; ACTIVE is when it can hit. */
export const SWING = { READY: 0, WINDUP: 1, ACTIVE: 2, RECOVER: 3, COOLDOWN: 4 } as const;
export type SwingPhase = (typeof SWING)[keyof typeof SWING];

const ticks = (sec: number) => Math.max(1, Math.round(sec * SIM_HZ));

/** One rider's swing: wind-up, active, follow-through, cooldown. */
export class Swing {
  phase: SwingPhase = SWING.READY;
  side: Side = 1;
  /** Ticks spent in the current phase. */
  ticks = 0;
  /** Set once the swing has hit someone, so one swing hits at most one rider. */
  landed = false;

  start(side: Side): boolean {
    if (this.phase !== SWING.READY) return false;
    this.side = side;
    this.landed = false;
    this.enter(SWING.WINDUP);
    return true;
  }

  /** Advance a tick with this weapon's timing. */
  update(w: WeaponDef): void {
    if (this.phase === SWING.READY) return;
    this.ticks++;
    const length = this.length(w);
    if (this.ticks < length) return;
    const next: Record<SwingPhase, SwingPhase> = {
      [SWING.READY]: SWING.READY,
      [SWING.WINDUP]: SWING.ACTIVE,
      [SWING.ACTIVE]: SWING.RECOVER,
      [SWING.RECOVER]: SWING.COOLDOWN,
      [SWING.COOLDOWN]: SWING.READY,
    };
    this.enter(next[this.phase]);
  }

  /** Drop any swing in progress (knocked off the bike). */
  cancel(): void {
    this.enter(SWING.READY);
  }

  /** 0..1 through wind-up, active and follow-through together (the swing clip), 1 while resting. */
  progress(w: WeaponDef): number {
    const windup = ticks(w.windupSec);
    const active = ticks(w.activeSec);
    const recover = ticks(w.recoverSec);
    const total = windup + active + recover;
    const before =
      this.phase === SWING.WINDUP
        ? 0
        : this.phase === SWING.ACTIVE
          ? windup
          : this.phase === SWING.RECOVER
            ? windup + active
            : total;
    if (this.phase === SWING.READY || this.phase === SWING.COOLDOWN) return 1;
    return Math.min(1, (before + this.ticks) / total);
  }

  private length(w: WeaponDef): number {
    switch (this.phase) {
      case SWING.WINDUP:
        return ticks(w.windupSec);
      case SWING.ACTIVE:
        return ticks(w.activeSec);
      case SWING.RECOVER:
        return ticks(w.recoverSec);
      case SWING.COOLDOWN:
        return ticks(w.cooldownSec);
      default:
        return 1;
    }
  }

  private enter(phase: SwingPhase): void {
    this.phase = phase;
    this.ticks = 0;
  }
}
