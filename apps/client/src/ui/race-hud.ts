import { RACE_PHASE, type Race } from '@street-rash/sim';

/** How long "GO!" stays up after the countdown, seconds. */
const GO_SEC = 0.8;

/** Race panel: position, lap and clock, and the 3-2-1-GO countdown. */
export class RaceHud {
  private readonly position: HTMLElement;
  private readonly of: HTMLElement;
  private readonly lap: HTMLElement;
  private readonly clock: HTMLElement;
  private readonly countdown: HTMLElement;

  constructor(root: HTMLElement) {
    const panel = document.createElement('div');
    panel.className = 'race-panel';
    panel.innerHTML = `
      <div class="race-position"><span data-position>–</span><small data-of></small></div>
      <div class="race-lap" data-lap></div>
      <div class="race-clock" data-clock>0:00.0</div>`;
    this.countdown = document.createElement('div');
    this.countdown.className = 'race-countdown';
    root.append(panel, this.countdown);
    this.position = query(panel, '[data-position]');
    this.of = query(panel, '[data-of]');
    this.lap = query(panel, '[data-lap]');
    this.clock = query(panel, '[data-clock]');
  }

  update(race: Race, riderId: number, riders: number): void {
    const place = race.positions()[riderId]!;
    this.position.textContent = ordinal(place);
    this.of.textContent = `/${riders}`;
    const finished = race.racer(riderId).finishTick !== null;
    this.lap.textContent = finished ? 'FINISHED' : `LAP ${race.lap(riderId)}/${race.laps}`;
    const result = finished ? race.results().find((r) => r.riderId === riderId) : undefined;
    this.clock.textContent = formatTime(result?.time ?? race.time);

    if (race.phase === RACE_PHASE.COUNTDOWN) {
      this.countdown.textContent = String(Math.ceil(race.countdown));
      this.countdown.dataset.go = 'false';
    } else if (race.time < GO_SEC) {
      this.countdown.textContent = 'GO!';
      this.countdown.dataset.go = 'true';
    } else {
      this.countdown.textContent = '';
    }
  }
}

/** 1 → "1st", 2 → "2nd", … */
export function ordinal(n: number): string {
  const suffix = n % 100 >= 11 && n % 100 <= 13 ? 'th' : (['th', 'st', 'nd', 'rd'][n % 10] ?? 'th');
  return `${n}${suffix}`;
}

/** Seconds as m:ss.t. */
export function formatTime(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec - m * 60;
  return `${m}:${s.toFixed(1).padStart(4, '0')}`;
}

function query(root: HTMLElement, selector: string): HTMLElement {
  const el = root.querySelector<HTMLElement>(selector);
  if (!el) throw new Error(`race HUD element ${selector} missing`);
  return el;
}
