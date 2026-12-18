/** Cash for finishing in each place, first place first. Placeholder values until the economy pass. */
export const PLACE_PAYOUT = [1200, 800, 600, 450, 350, 250, 150, 100] as const;
/** Cash for each rider knocked off with a weapon. */
export const KNOCKDOWN_BONUS = 50;
/** Cash for each lap ridden without coming off the bike. */
export const CLEAN_LAP_BONUS = 100;

export interface PayoutInput {
  /** 1-based finishing place. */
  position: number;
  finished: boolean;
  knockdowns: number;
  cleanLaps: number;
}

export interface Payout {
  place: number;
  knockdowns: number;
  cleanLaps: number;
  total: number;
}

/**
 * Race winnings: place money (nothing for riders who didn't finish), plus knockdowns and clean laps.
 * The server will compute the real payout from the same rules; the client shows this as a preview.
 */
export function racePayout(r: PayoutInput): Payout {
  const place = r.finished ? (PLACE_PAYOUT[r.position - 1] ?? 0) : 0;
  const knockdowns = r.knockdowns * KNOCKDOWN_BONUS;
  const cleanLaps = r.cleanLaps * CLEAN_LAP_BONUS;
  return { place, knockdowns, cleanLaps, total: place + knockdowns + cleanLaps };
}
