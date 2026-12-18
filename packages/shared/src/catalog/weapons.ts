/**
 * Weapons. The held ones share one shape class (a one-handed club held at `socket_grip`), so one
 * swing clip and one hit zone fit them all; adding one is a row here plus a Blender model. A rider with
 * no weapon (`hand`) kicks instead. All of them fight the same (FAIR below): the choice is looks only.
 */
export type WeaponId = 'hand' | 'bottle' | 'bat' | 'baton' | 'chain' | 'newspaper' | 'racket';

export interface WeaponDef {
  id: WeaponId;
  name: string;
  /** Width of the hit zone, metres: it runs from 0.3 m out from the bike's centre line to 0.3 + reach. */
  reach: number;
  /**
   * Health taken from the rider hit (riders have 100, and get back on with 100). Every weapon, and the
   * kick, takes 4 hits to knock a rider off: no weapon has an advantage. Weapons never wear out.
   */
  damage: number;
  /** Sideways speed given to the rider hit, m/s, spread over a few ticks. */
  shove: number;
  /** Swing timing, seconds: wind-up, the part that can hit, follow-through, then rest before the next. */
  windupSec: number;
  activeSec: number;
  recoverSec: number;
  cooldownSec: number;
  /** Pecking order for the knockdown swap (the victim's weapon is taken when it ranks higher); a trophy only. */
  rank: number;
  /** Runtime model under public/assets, or null for the bare hand. */
  model: string | null;
  /** How the rider attacks: a swing of the held weapon, or a kick out to the side. */
  move: 'swing' | 'kick';
}

/**
 * What every weapon, and the kick, does: same reach, damage, shove and timing, so none has an advantage.
 * The reach is what a kick can really reach: the hit zone runs from 0.3 m to 1.24 m out from the bike's
 * centre line, where the foot lands with the rider hanging off the seat, and where a weapon's tip lands
 * with the arm at full stretch (every model ends 0.55 m from the fist).
 */
const FAIR = {
  reach: 0.94,
  damage: 25,
  shove: 3.0,
  windupSec: 0.14,
  activeSec: 0.13,
  recoverSec: 0.2,
  cooldownSec: 0.5,
} as const;

const held = (id: WeaponId, name: string, rank: number): WeaponDef => ({
  id,
  name,
  ...FAIR,
  rank,
  model: `weapons/weapon_${id}.glb`,
  move: 'swing',
});

export const WEAPONS: Record<WeaponId, WeaponDef> = {
  hand: { id: 'hand', name: 'Kick', ...FAIR, rank: 0, model: null, move: 'kick' },
  newspaper: held('newspaper', 'Rolled newspaper', 1),
  bottle: held('bottle', 'Glass bottle', 2),
  racket: held('racket', 'Tennis racket', 3),
  chain: held('chain', 'Metal chain', 4),
  /** Carried by the police; a rider who knocks a cop down can take it. */
  baton: held('baton', 'Police baton', 5),
  bat: held('bat', 'Bat', 6),
};

/** Weapon ids in a fixed order: the snapshot stores a weapon as its index here. */
export const WEAPON_IDS: readonly WeaponId[] = ['hand', 'bottle', 'bat', 'baton', 'chain', 'newspaper', 'racket'];

/** Weapons a racer can start a race with (the baton comes only from the police). */
export const RACER_WEAPON_IDS: readonly WeaponId[] = ['hand', 'bottle', 'bat', 'chain', 'newspaper', 'racket'];

export function getWeapon(id: string): WeaponDef {
  const w = (WEAPONS as Record<string, WeaponDef | undefined>)[id];
  if (!w) throw new Error(`unknown weapon "${id}"`);
  return w;
}
