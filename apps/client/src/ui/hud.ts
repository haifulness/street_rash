import './hud.css';
import type { RiderStatus } from '@street-rash/sim';

/** Minimal race HUD: speed, nitro meter, crash notice. Replaced by the React HUD later. */
export class Hud {
  private readonly speed: HTMLElement;
  private readonly nitroFill: HTMLElement;
  private readonly nitroLabel: HTMLElement;
  private readonly notice: HTMLElement;

  constructor(root: HTMLElement) {
    root.innerHTML = `
      <div class="hud-speed"><span data-speed>0</span><small>km/h</small></div>
      <div class="hud-nitro"><div class="hud-nitro-fill" data-nitro></div><span data-nitro-label>NITRO</span></div>
      <div class="hud-notice" data-notice></div>`;
    this.speed = query(root, '[data-speed]');
    this.nitroFill = query(root, '[data-nitro]');
    this.nitroLabel = query(root, '[data-nitro-label]');
    this.notice = query(root, '[data-notice]');
  }

  update(status: RiderStatus): void {
    this.speed.textContent = Math.round(Math.abs(status.forwardSpeed) * 3.6).toString();
    const { phase, fraction } = status.nitro;
    this.nitroFill.style.width = `${Math.round(fraction * 100)}%`;
    this.nitroFill.dataset.phase = phase;
    this.nitroLabel.textContent =
      phase === 'ready' ? 'NITRO · ENTER' : phase === 'active' ? 'BOOST' : 'RECHARGING';
    this.notice.textContent = status.crashed ? 'CRASHED' : '';
  }
}

function query(root: HTMLElement, selector: string): HTMLElement {
  const el = root.querySelector<HTMLElement>(selector);
  if (!el) throw new Error(`HUD element ${selector} missing`);
  return el;
}
