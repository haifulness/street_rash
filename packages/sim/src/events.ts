import type { AgentContact } from './ambient/ambient';
import type { BikeEvent } from './bike/controller';
import type { CombatEvent } from './combat/combat';

/** Things that happened during a tick, for audio, HUD and effects to react to. */
export type SimEvent =
  | { type: 'riderSpawned'; tick: number; riderId: number }
  /** A rider touched an ambient agent (and was knocked off if faster than AGENT_CRASH_SPEED). */
  | ({ type: 'agentHit'; tick: number } & AgentContact)
  | (BikeEvent & { tick: number; riderId: number })
  /** Swings, weapon hits, a bottle breaking, weapons changing hands on a knockdown. */
  | (CombatEvent & { tick: number });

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
