import { getBike, type BikeModel, type Ratings } from './bikes';
import {
  COMPONENTS,
  NITRO_COOLDOWN_CUT_PER_LEVEL,
  NITRO_THRUST_PER_LEVEL,
  RATING_BONUS_PER_LEVEL,
  STOCK_LEVELS,
  SUSPENSION_DAMPING_PER_LEVEL,
  validateLevels,
  type ComponentLevels,
} from './components';

/** Physics-ready values the sim reads every tick. SI units. */
export interface BikeStats {
  /** Bike plus rider. */
  massKg: number;
  /** m/s on flat ground without nitro. */
  topSpeed: number;
  /** m/s² from standstill; tapers to 0 at top speed. */
  accel: number;
  /** m/s² of braking deceleration. */
  brakeDecel: number;
  /** rad/s yaw rate at full steer at moderate speed. */
  turnRate: number;
  /** m/s² of lateral grip before the bike slides. */
  grip: number;
  wheelbase: number;
  wheelRadiusFront: number;
  wheelRadiusRear: number;
  /** Metres of suspension travel. */
  suspensionTravel: number;
  /** Natural frequency of each wheel's spring, Hz. */
  suspensionFrequency: number;
  /** Damping ratio (0 = bouncy, 1 = critically damped). */
  suspensionDamping: number;
  /** Extra m/s² while nitro is active. */
  nitroAccel: number;
  /** Extra m/s of top speed while nitro is active. */
  nitroTopSpeedBonus: number;
  nitroDurationSec: number;
  nitroCooldownSec: number;
  maxHealth: number;
  /**
   * Speed (m/s) into something big (a wall, a car, a cow) that knocks the rider off. Slower impacts
   * just stop the bike.
   */
  crashSpeedLoss: number;
}

export const RIDER_MASS_KG = 75;

/** Ratings can exceed 10 slightly with upgrades; keep the mapping sane beyond that. */
const RATING_MIN = 1;
const RATING_MAX = 14;

/** Linear map: rating 1 → `at1`, rating 10 → `at10`, extrapolated for upgraded ratings. */
function fromRating(rating: number, at1: number, at10: number): number {
  const r = Math.min(RATING_MAX, Math.max(RATING_MIN, rating));
  return at1 + ((at10 - at1) * (r - 1)) / 9;
}

export function upgradedRatings(base: Ratings, levels: ComponentLevels): Ratings {
  validateLevels(levels);
  const out = { ...base };
  for (const component of COMPONENTS) {
    const bonus: Partial<Ratings> = RATING_BONUS_PER_LEVEL[component];
    for (const [key, perLevel] of Object.entries(bonus) as [keyof Ratings, number][]) {
      out[key] += perLevel * levels[component];
    }
  }
  return out;
}

function statsFromRatings(
  ratings: Ratings,
  body: Pick<BikeModel, 'massKg' | 'wheelbase' | 'wheelRadiusFront' | 'wheelRadiusRear'>,
  levels: ComponentLevels,
): BikeStats {
  return {
    massKg: body.massKg + RIDER_MASS_KG,
    topSpeed: fromRating(ratings.topSpeed, 22, 58),
    accel: fromRating(ratings.accel, 4, 11),
    brakeDecel: fromRating(ratings.brakes, 6, 13),
    turnRate: fromRating(ratings.handling, 1.4, 2.6),
    grip: fromRating(ratings.handling, 7, 14),
    wheelbase: body.wheelbase,
    wheelRadiusFront: body.wheelRadiusFront,
    wheelRadiusRear: body.wheelRadiusRear,
    suspensionTravel: 0.15,
    suspensionFrequency: 2,
    suspensionDamping: 0.35 + SUSPENSION_DAMPING_PER_LEVEL * levels.suspension,
    nitroAccel: 6 * (1 + NITRO_THRUST_PER_LEVEL * levels.nitro),
    nitroTopSpeedBonus: 8 * (1 + NITRO_THRUST_PER_LEVEL * levels.nitro),
    nitroDurationSec: 2.5,
    nitroCooldownSec: 8 * (1 - NITRO_COOLDOWN_CUT_PER_LEVEL * levels.nitro),
    maxHealth: fromRating(ratings.durability, 60, 150),
    crashSpeedLoss: fromRating(ratings.durability, 9, 13),
  };
}

/** Physics stats for a bike with the given component levels (each 0..3). */
export function computeStats(bikeId: string, levels: ComponentLevels = STOCK_LEVELS): BikeStats {
  const bike = getBike(bikeId);
  return statsFromRatings(upgradedRatings(bike.ratings, levels), bike, levels);
}

/** Identical stats for every bike in online races; the chosen bike only changes looks. */
export const SPEC_STATS: Readonly<BikeStats> = Object.freeze(
  statsFromRatings(
    { accel: 6.5, topSpeed: 6.5, handling: 6.5, brakes: 6.5, durability: 6.5 },
    { massKg: 170, wheelbase: 1.4, wheelRadiusFront: 0.3, wheelRadiusRear: 0.3 },
    STOCK_LEVELS,
  ),
);
