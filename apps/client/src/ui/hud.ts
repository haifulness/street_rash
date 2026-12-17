import './hud.css';
import { getWeapon } from '@street-rash/shared';
import { MAX_HEALTH, type RiderStatus } from '@street-rash/sim';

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
  private flashUntil = 0;

  constructor(root: HTMLElement) {
    root.innerHTML = `
      <div class="hud-speed"><span data-speed>0</span><small>km/h</small></div>
      <div class="hud-nitro"><div class="hud-nitro-fill" data-nitro></div><span data-nitro-label>NITRO</span></div>
      <div class="hud-notice" data-notice></div>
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

  update(status: RiderStatus): void {
    this.speed.textContent = Math.round(Math.abs(status.forwardSpeed) * 3.6).toString();
    const { phase, fraction } = status.nitro;
    this.nitroFill.style.width = `${Math.round(fraction * 100)}%`;
    this.nitroFill.dataset.phase = phase;
    this.nitroLabel.textContent =
      phase === 'ready' ? 'NITRO · ENTER' : phase === 'active' ? 'BOOST' : 'RECHARGING';
    this.notice.textContent = status.crashed ? 'GET BACK ON' : '';
    const health = Math.round((status.health / MAX_HEALTH) * 100);
    this.healthFill.style.width = `${health}%`;
    this.healthFill.dataset.low = String(health <= 30);
    const w = getWeapon(status.weapon);
    const uses = Number.isFinite(status.durability) ? ` ×${status.durability}` : '';
    this.weapon.textContent = `${w.name.toUpperCase()}${uses} · SPACE`;
    this.weapon.dataset.ready = String(status.swingReady);
    if (performance.now() > this.flashUntil) this.flashEl.classList.remove('show');
  }
}

function query(root: HTMLElement, selector: string): HTMLElement {
  const el = root.querySelector<HTMLElement>(selector);
  if (!el) throw new Error(`HUD element ${selector} missing`);
  return el;
}
