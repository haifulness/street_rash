/**
 * Held weapons. They all share one shape class (a one-handed club held at `socket_grip`), so one
 * swing clip and one hit zone fit every weapon; adding one is a row here plus a Blender model.
 */
export type WeaponId = 'hand' | 'bottle' | 'bat';

export interface WeaponDef {
  id: WeaponId;
  name: string;
  /** How far past the rider's shoulder the swing reaches, metres. */
  reach: number;
  /** Health taken from the rider hit (riders have 100). */
  damage: number;
  /** Sideways speed given to the rider hit, m/s, spread over a few ticks. */
  shove: number;
  /** Swing timing, seconds: wind-up, the part that can hit, follow-through, then rest before the next. */
  windupSec: number;
  activeSec: number;
  recoverSec: number;
  cooldownSec: number;
  /** Hits that connect before it breaks; Infinity for weapons that never break. */
  durability: number;
  /** Which weapon is better: a knockdown swaps weapons only when the victim's ranks higher. */
  rank: number;
  /** Runtime model under public/assets, or null for the bare hand. */
  model: string | null;
}

export const WEAPONS: Record<WeaponId, WeaponDef> = {
  hand: {
    id: 'hand',
    name: 'Bare hand',
    reach: 1.0,
    damage: 12,
    shove: 1.2,
    windupSec: 0.08,
    activeSec: 0.12,
    recoverSec: 0.15,
    cooldownSec: 0.3,
    durability: Infinity,
    rank: 0,
    model: null,
  },
  bottle: {
    id: 'bottle',
    name: 'Glass bottle',
    reach: 1.25,
    damage: 22,
    shove: 1.8,
    windupSec: 0.1,
    activeSec: 0.12,
    recoverSec: 0.18,
    cooldownSec: 0.4,
    durability: 3,
    rank: 1,
    model: 'weapons/weapon_bottle.glb',
  },
  bat: {
    id: 'bat',
    name: 'Bat',
    reach: 1.7,
    damage: 34,
    shove: 3.0,
    windupSec: 0.2,
    activeSec: 0.14,
    recoverSec: 0.25,
    cooldownSec: 0.75,
    durability: Infinity,
    rank: 2,
    model: 'weapons/weapon_bat.glb',
  },
};

/** Weapon ids in a fixed order: the snapshot stores a weapon as its index here. */
export const WEAPON_IDS: readonly WeaponId[] = ['hand', 'bottle', 'bat'];

export function getWeapon(id: string): WeaponDef {
  const w = (WEAPONS as Record<string, WeaponDef | undefined>)[id];
  if (!w) throw new Error(`unknown weapon "${id}"`);
  return w;
}
