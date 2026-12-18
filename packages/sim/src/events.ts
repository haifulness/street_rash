import type { AgentContact } from './ambient/ambient';
import type { BikeEvent } from './bike/controller';
import type { CombatEvent } from './combat/combat';
import type { PoliceEvent } from './police/police';
import type { PropKnock } from './props';
import type { RaceEvent } from './race/race';

/** Things that happened during a tick, for audio, HUD and effects to react to. */
export type SimEvent =
  | { type: 'riderSpawned'; tick: number; riderId: number }
  /**
   * A rider touched an ambient agent. Small ones (people, dogs) are knocked over and the bike rides
   * on; big ones throw the rider at speed and stop the bike otherwise.
   */
  | ({ type: 'agentHit'; tick: number } & AgentContact)
  /** A riding bike knocked a small prop (a street table) over. */
  | ({ type: 'propKnocked'; tick: number } & PropKnock)
  /** A riding bike ran into a rider on foot, who goes down again. */
  | { type: 'riderTrampled'; tick: number; riderId: number; targetId: number }
  | (BikeEvent & { tick: number; riderId: number })
  /** Swings, weapon hits, a bottle breaking, weapons changing hands on a knockdown. */
  | (CombatEvent & { tick: number })
  /** Countdown over, laps, finishes, the race ending, riders put back on the course. */
  | (RaceEvent & { tick: number })
  /** A police bike arrived, changed target, started to leave, or was taken off the course. */
  | (PoliceEvent & { tick: number });

export class EventQueue {
  private events: SimEvent[] = [];

  push(event: SimEvent): void {
    this.events.push(event);
  }

  /** Return and clear all queued events. */
  drain(): SimEvent[] {
    const out = this.events;
    this.events = [];
    return out;
  }
}
