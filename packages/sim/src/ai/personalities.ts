/** How a bot rides and fights. All 0..1. */
export interface Personality {
  name: string;
  /** Cornering, braking and line accuracy. */
  skill: number;
  /** How readily it swings at, and rides at, nearby riders. */
  aggression: number;
  /** How often it fires nitro on straights. */
  nitroHabit: number;
}

/** Police riders: sharp, relentless, nitro whenever they are behind. */
export const POLICE_PERSONALITY: Personality = {
  name: 'Police',
  skill: 0.9,
  aggression: 1,
  nitroHabit: 1,
};

export type Difficulty = 'easy' | 'normal' | 'hard';

/** The field, best first. Difficulty scales skill and aggression. */
export const ROSTER: readonly Personality[] = [
  { name: 'Khoa "Gecko"', skill: 1.0, aggression: 0.5, nitroHabit: 0.7 },
  { name: 'Lan', skill: 0.95, aggression: 0.3, nitroHabit: 0.9 },
  { name: 'Tuấn "Brick"', skill: 0.9, aggression: 0.95, nitroHabit: 0.4 },
  { name: 'Hoa', skill: 0.88, aggression: 0.2, nitroHabit: 0.6 },
  { name: 'Bảo', skill: 0.84, aggression: 0.7, nitroHabit: 0.5 },
  { name: 'Vy "Spark"', skill: 0.8, aggression: 0.6, nitroHabit: 1.0 },
  { name: 'Minh', skill: 0.75, aggression: 0.4, nitroHabit: 0.3 },
];

const SCALE: Record<Difficulty, { skill: number; aggression: number; rubberBand: number }> = {
  easy: { skill: 0.82, aggression: 0.5, rubberBand: 0.08 },
  normal: { skill: 0.92, aggression: 0.8, rubberBand: 0.05 },
  hard: { skill: 1.0, aggression: 1.0, rubberBand: 0.03 },
};

export function personalityFor(index: number, difficulty: Difficulty): Personality {
  const base = ROSTER[index % ROSTER.length]!;
  const s = SCALE[difficulty];
  return { ...base, skill: base.skill * s.skill, aggression: base.aggression * s.aggression };
}

/** How strongly bots speed up behind, and ease off ahead of, the player (fraction of speed). */
export function rubberBand(difficulty: Difficulty): number {
  return SCALE[difficulty].rubberBand;
}
