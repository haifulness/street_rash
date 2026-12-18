import './hud.css';
import { getWeapon } from '@street-rash/shared';
import { MAX_HEALTH, RIDER_STATE, type RiderStatus } from '@street-rash/sim';
import type { Guidance } from './route-guide';

/** How long a flash message stays up, ms. */
const FLASH_MS = 1400;

/** Minimal race HUD: health, weapon, speed, nitro meter, notices. Replaced by the React HUD later. */
export class Hud {
  private readonly speed: HTMLElement;
  private readonly nitroFill: HTMLElement;
  private readonly nitroLabel: HTMLElement;
  private readonly notice: HTMLElement;
  private readonly healthFill: HTMLElement;
  private readonly weapon: HTMLElement;
  private readonly flashEl: HTMLElement;
  private readonly bikeArrow: HTMLElement;
  private readonly bikeArrowIcon: SVGElement;
  private readonly bikeDistance: HTMLElement;
  private readonly hint: HTMLElement;
  private flashUntil = 0;
  /** Button names for the on-screen touch controls instead of keys. */
  private touch = false;

  constructor(root: HTMLElement) {
    root.innerHTML = `
      <div class="hud-speed"><span data-speed>0</span><small>km/h</small></div>
      <div class="hud-nitro"><div class="hud-nitro-fill" data-nitro></div><span data-nitro-label>NITRO</span></div>
      <div class="hud-notice" data-notice></div>
      <div class="hud-hint" data-hint></div>
      <div class="hud-bike-arrow" data-bike-arrow hidden>
        <svg viewBox="-36 -36 72 72" data-bike-arrow-icon>
          <path d="M0 -32 L26 6 L9 6 L9 30 L-9 30 L-9 6 L-26 6 Z" fill="#ffd23f" stroke="#111" stroke-width="3" stroke-linejoin="round"/>
        </svg>
        <span data-bike-distance></span>
      </div>
      <div class="hud-flash" data-flash></div>
      <div class="hud-combat">
        <div class="hud-weapon" data-weapon></div>
        <div class="hud-health"><div class="hud-health-fill" data-health></div></div>
      </div>`;
    this.speed = query(root, '[data-speed]');
    this.nitroFill = query(root, '[data-nitro]');
    this.nitroLabel = query(root, '[data-nitro-label]');
    this.notice = query(root, '[data-notice]');
    this.healthFill = query(root, '[data-health]');
    this.weapon = query(root, '[data-weapon]');
    this.flashEl = query(root, '[data-flash]');
    this.bikeArrow = query(root, '[data-bike-arrow]');
    this.bikeArrowIcon = root.querySelector<SVGElement>('[data-bike-arrow-icon]')!;
    this.bikeDistance = query(root, '[data-bike-distance]');
    this.hint = query(root, '[data-hint]');
  }

  /**
   * Point at the player's bike: `bearing` in radians from straight ahead on screen, clockwise (right
   * is positive), and the distance in metres; null hides the arrow.
   */
  pointToBike(bearing: number | null, distance = 0): void {
    this.bikeArrow.hidden = bearing === null;
    if (bearing === null) return;
    this.bikeArrowIcon.style.transform = `rotate(${bearing}rad)`;
    this.bikeDistance.textContent = `${Math.round(distance)} m`;
  }

  /** Name the on-screen touch buttons in prompts instead of keys. */
  useTouchLabels(): void {
    this.touch = true;
  }

  /** Show a short message in the middle of the screen (hits, a broken bottle, a taken weapon). */
  flash(text: string): void {
    this.flashEl.textContent = text;
    this.flashEl.classList.remove('show');
    // Restart the fade-out animation.
    void this.flashEl.offsetWidth;
    this.flashEl.classList.add('show');
    this.flashUntil = performance.now() + FLASH_MS;
  }

  /** `guide` is what the route guide says about the way ahead, on a track. */
  update(status: RiderStatus, guide?: Guidance): void {
    this.speed.textContent = Math.round(Math.abs(status.forwardSpeed) * 3.6).toString();
    const { phase, fraction } = status.nitro;
    this.nitroFill.style.width = `${Math.round(fraction * 100)}%`;
    this.nitroFill.dataset.phase = phase;
    this.nitroLabel.textContent =
      phase === 'ready' ? (this.touch ? 'NITRO' : 'NITRO · ENTER') : phase === 'active' ? 'BOOST' : 'RECHARGING';
    this.notice.textContent = status.crashed
      ? status.canLift
        ? this.touch
          ? 'TAP LIFT · YOUR BIKE'
          : 'SPACE · LIFT YOUR BIKE'
        : status.riderState === RIDER_STATE.WALKING
          ? this.touch
            ? 'RUN TO YOUR BIKE'
            : 'RUN TO YOUR BIKE · WASD'
          : 'GET BACK ON'
      : status.race?.wrongWay
        ? 'WRONG WAY'
        : guide?.offRoute
          ? 'WRONG WAY · BACK TO THE ROUTE'
          : '';
    const hint = (!status.crashed && guide?.hint) || '';
    if (this.hint.textContent !== hint) this.hint.textContent = hint;
    const health = Math.round((status.health / MAX_HEALTH) * 100);
    this.healthFill.style.width = `${health}%`;
    this.healthFill.dataset.low = String(health <= 30);
    const w = getWeapon(status.weapon);
    this.weapon.textContent = this.touch ? w.name.toUpperCase() : `${w.name.toUpperCase()} · SPACE`;
    this.weapon.dataset.ready = String(status.swingReady);
    if (performance.now() > this.flashUntil) this.flashEl.classList.remove('show');
  }
}

function query(root: HTMLElement, selector: string): HTMLElement {
  const el = root.querySelector<HTMLElement>(selector);
  if (!el) throw new Error(`HUD element ${selector} missing`);
  return el;
}
