import RAPIER from '@dimforge/rapier3d-compat';
import { getWeapon, type InputCommand, type WeaponDef, type WeaponId } from '@street-rash/shared';
import type { Bike } from '../bike/controller';
import { headingOf } from '../bike/recovery';
import { v3, yawQuat } from '../vec';
import { Swing, SWING } from './swing';
import { swingSide, type Side } from './target-side';

export const MAX_HEALTH = 100;

/** The hit zone starts this far out from the bike's centre line, and is this tall and long. */
const ZONE_INNER = 0.3;
const ZONE_HALF_HEIGHT = 0.6;
/** Long enough to catch a rider half a bike ahead or behind, not only one exactly level. */
const ZONE_HALF_LENGTH = 1.3;
/** Height of the hit zone's centre above the bike's body origin (the rider's arms). */
const ZONE_HEIGHT = 0.35;
/** Share of the nitro cooldown a landed hit takes off; a knockdown readies the boost. */
const HIT_NITRO_RECHARGE = 0.35;

export type CombatEvent =
  | { type: 'swing'; riderId: number; side: Side; weapon: WeaponId }
  | {
      type: 'hit';
      /** The rider who swung. */
      riderId: number;
      targetId: number;
      weapon: WeaponId;
      side: Side;
      damage: number;
      /** The target's health after the hit. */
      health: number;
      /** Roughly where the blow landed. */
      position: [number, number, number];
    }
  /** A knockdown swapped weapons: `riderId` took `weapon` from `targetId`, who got `gave`. */
  | { type: 'weaponSwap'; riderId: number; targetId: number; weapon: WeaponId; gave: WeaponId };

interface Fighter {
  weapon: WeaponDef;
  health: number;
  swing: Swing;
  /** Space was held last tick: a swing starts on the press, not while it is held. */
  held: boolean;
}

/**
 * Melee between riders. Space swings toward the closest opponent; during the swing's active ticks a
 * box on that side is tested against the other riders' bikes only, so ambient agents are never hit.
 * Damage takes health; at 0 the rider is knocked off, and a better weapon changes hands.
 */
export class Combat {
  private readonly fighters: Fighter[];
  private readonly riderOf = new Map<number, number>();

  constructor(
    private readonly world: RAPIER.World,
    private readonly bikes: readonly Bike[],
    loadout: readonly WeaponId[],
    /** Knock `riderId` off; `attackerId` landed the hit. */
    private readonly knockOff: (riderId: number, attackerId: number) => void,
  ) {
    this.fighters = bikes.map((_, i) => {
      const weapon = getWeapon(loadout[i] ?? 'hand');
      return {
        weapon,
        health: MAX_HEALTH,
        swing: new Swing(),
        held: false,
      };
    });
    bikes.forEach((b, i) => this.riderOf.set(b.collider.handle, i));
  }

  fighter(riderId: number): Readonly<Fighter> {
    return this.fighters[riderId]!;
  }

  /** Swings and hits for one tick. Call before the bikes' preStep so shoves apply this tick. */
  update(inputs: readonly InputCommand[], events: CombatEvent[]): void {
    this.bikes.forEach((bike, i) => {
      const f = this.fighters[i]!;
      const pressed = inputs[i]?.swing === true;
      const press = pressed && !f.held;
      f.held = pressed;
      if (bike.crashed || !bike.active) return;
      if (press && f.swing.phase === SWING.READY) {
        const side = this.sideFor(i);
        f.swing.start(side);
        events.push({ type: 'swing', riderId: i, side, weapon: f.weapon.id });
      }
      f.swing.update(f.weapon);
      if (f.swing.phase === SWING.ACTIVE && !f.swing.landed) this.tryHit(i, events);
    });
  }

  /** A rider came off the bike: the swing stops. Only weapon hits cost health. */
  crashed(riderId: number): void {
    this.fighters[riderId]!.swing.cancel();
  }

  /** Fresh on duty (a police rider): this weapon, full health, no swing under way. */
  arm(riderId: number, weapon: WeaponId): void {
    const f = this.fighters[riderId]!;
    f.weapon = getWeapon(weapon);
    f.health = MAX_HEALTH;
    f.swing = new Swing();
    f.held = false;
  }

  /** Back on the bike with full health, so every knockdown takes the same number of hits. */
  remounted(riderId: number): void {
    this.fighters[riderId]!.health = MAX_HEALTH;
  }

  private sideFor(i: number): Side {
    const t = this.bikes[i]!.body.translation();
    const yaw = headingOf(this.bikes[i]!.body.rotation());
    const others = this.bikes
      .filter((b, j) => j !== i && !b.crashed && b.active)
      .map((b) => b.body.translation());
    // Right of travel for yaw θ is (cos θ, -sin θ).
    return swingSide(t, { x: Math.cos(yaw), z: -Math.sin(yaw) }, others);
  }

  private tryHit(i: number, events: CombatEvent[]): void {
    const attacker = this.fighters[i]!;
    const bike = this.bikes[i]!;
    const w = attacker.weapon;
    const side = attacker.swing.side;
    const t = bike.body.translation();
    const yaw = headingOf(bike.body.rotation());
    const right = { x: Math.cos(yaw), z: -Math.sin(yaw) };
    const out = ZONE_INNER + w.reach / 2;
    const centre = v3(t.x + right.x * side * out, t.y + ZONE_HEIGHT, t.z + right.z * side * out);
    const zone = new RAPIER.Cuboid(w.reach / 2, ZONE_HALF_HEIGHT, ZONE_HALF_LENGTH);

    let target = -1;
    let best = Infinity;
    this.world.intersectionsWithShape(
      centre,
      yawQuat(yaw),
      zone,
      (collider) => {
        const j = this.riderOf.get(collider.handle);
        if (j === undefined || j === i || this.bikes[j]!.crashed) return true;
        const p = this.bikes[j]!.body.translation();
        const d = (p.x - t.x) ** 2 + (p.z - t.z) ** 2;
        // Nearest first, ties to the lower index so the result never depends on query order.
        if (d < best || (d === best && j < target)) {
          best = d;
          target = j;
        }
        return true;
      },
      undefined,
      undefined,
      undefined,
      bike.body,
    );
    if (target < 0) return;

    attacker.swing.landed = true;
    const victim = this.fighters[target]!;
    victim.health = Math.max(0, victim.health - w.damage);
    // Fighting pays in the race too: a hit takes a share off the striker's nitro cooldown, a
    // knockdown readies it.
    bike.nitro.recharge(victim.health <= 0 ? 1 : HIT_NITRO_RECHARGE);
    const tp = this.bikes[target]!.body.translation();
    events.push({
      type: 'hit',
      riderId: i,
      targetId: target,
      weapon: w.id,
      side,
      damage: w.damage,
      health: victim.health,
      position: [(t.x + tp.x) / 2, tp.y + ZONE_HEIGHT + 0.4, (t.z + tp.z) / 2],
    });
    this.bikes[target]!.shove(v3(right.x * side * w.shove, 0, right.z * side * w.shove));

    if (victim.health <= 0) {
      this.knockOff(target, i);
      if (victim.weapon.rank > attacker.weapon.rank) {
        const taken = victim.weapon;
        victim.weapon = attacker.weapon;
        attacker.weapon = taken;
        events.push({
          type: 'weaponSwap',
          riderId: i,
          targetId: target,
          weapon: taken.id,
          gave: victim.weapon.id,
        });
      }
    }
  }
}
