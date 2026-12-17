/** Upgradeable bike components. Each goes from level 0 (stock) to MAX_COMPONENT_LEVEL. */
export const COMPONENTS = [
  'engine',
  'gearbox',
  'tires',
  'brakes',
  'suspension',
  'nitro',
  'frame',
] as const;
export type Component = (typeof COMPONENTS)[number];

export const MAX_COMPONENT_LEVEL = 3;

export type ComponentLevels = Record<Component, number>;

export const STOCK_LEVELS: Readonly<ComponentLevels> = Object.freeze({
  engine: 0,
  gearbox: 0,
  tires: 0,
  brakes: 0,
  suspension: 0,
  nitro: 0,
  frame: 0,
});

/** Rating points added per level (ratings are on the 1–10 bike scale). */
export const RATING_BONUS_PER_LEVEL = {
  engine: { accel: 0.4, topSpeed: 0.6 },
  gearbox: { accel: 0.7 },
  tires: { handling: 0.6 },
  brakes: { brakes: 0.8 },
  suspension: { handling: 0.3 },
  frame: { durability: 0.8 },
  nitro: {},
} as const satisfies Record<Component, Partial<Record<string, number>>>;

/** Nitro kit: extra thrust and shorter cooldown per level, as fractions. */
export const NITRO_THRUST_PER_LEVEL = 0.15;
export const NITRO_COOLDOWN_CUT_PER_LEVEL = 0.12;
/** Suspension: damping ratio added per level (better bump and landing control). */
export const SUSPENSION_DAMPING_PER_LEVEL = 0.08;

/** Throw unless every level is an integer in 0..MAX_COMPONENT_LEVEL. */
export function validateLevels(levels: ComponentLevels): void {
  for (const component of COMPONENTS) {
    const level = levels[component];
    if (!Number.isInteger(level) || level < 0 || level > MAX_COMPONENT_LEVEL) {
      throw new RangeError(
        `${component} level must be an integer 0..${MAX_COMPONENT_LEVEL}, got ${String(level)}`,
      );
    }
  }
}
