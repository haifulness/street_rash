import './touch.css';
import type { InputCommand } from '@street-rash/shared';

/** A held control on the right thumb's cluster. */
export type TouchButton = 'throttle' | 'brake' | 'swing' | 'nitro';

/** Steer pad: offsets inside this fraction of the pad's half-width from its centre steer nothing. */
export const STEER_DEAD_ZONE = 0.12;
/** Steer pad: offsets past this fraction of the half-width steer fully. */
export const STEER_FULL = 0.8;

/** Buttons whose press counts even if released before the next sim tick reads it. */
const TAP_BUTTONS: ReadonlySet<TouchButton> = new Set(['swing', 'nitro']);

/**
 * Steering from a thumb's offset on the steer pad, `offset` in half-widths from its centre
 * (-1 left edge, 1 right edge): a dead zone, then linear to full lock.
 */
export function steerFromOffset(offset: number): number {
  const mag = Math.abs(offset);
  if (mag <= STEER_DEAD_ZONE) return 0;
  const t = Math.min(1, (mag - STEER_DEAD_ZONE) / (STEER_FULL - STEER_DEAD_ZONE));
  return Math.sign(offset) * t;
}

/**
 * Touch state, kept by pointer id so several thumbs act at once (steer and throttle together), turned
 * into an `InputCommand` each sim tick. No DOM here: `TouchControls` feeds it pointer events.
 */
export class TouchInput {
  /** Button each pressing pointer holds. */
  private readonly pressed = new Map<number, TouchButton>();
  /** Steering from each pointer on the steer pad. */
  private readonly steering = new Map<number, number>();
  private readonly tapped = new Set<TouchButton>();

  press(pointerId: number, button: TouchButton): void {
    this.pressed.set(pointerId, button);
    if (TAP_BUTTONS.has(button)) this.tapped.add(button);
  }

  /** A pointer on the steer pad at `offset` half-widths from its centre. */
  steer(pointerId: number, offset: number): void {
    this.steering.set(pointerId, steerFromOffset(offset));
  }

  /** A pointer lifted or cancelled, wherever it was. */
  release(pointerId: number): void {
    this.pressed.delete(pointerId);
    this.steering.delete(pointerId);
  }

  /** Let go of everything (the page lost focus or the controls were hidden). */
  clear(): void {
    this.pressed.clear();
    this.steering.clear();
    this.tapped.clear();
  }

  held(button: TouchButton): boolean {
    for (const b of this.pressed.values()) if (b === button) return true;
    return false;
  }

  sample(): InputCommand {
    // The latest thumb on the pad steers.
    let steer = 0;
    for (const s of this.steering.values()) steer = s;
    return {
      throttle: this.held('throttle') ? 1 : 0,
      brake: this.held('brake') ? 1 : 0,
      steer,
      swing: this.down('swing'),
      nitro: this.down('nitro'),
    };
  }

  /** Held now, or tapped since the last sample (and cleared by reading it). */
  private down(button: TouchButton): boolean {
    const tapped = this.tapped.delete(button);
    return tapped || this.held(button);
  }
}

/** Two input sources at once (keyboard and touch): either can press, steering adds up to full lock. */
export function mergeInputs(a: InputCommand, b: InputCommand): InputCommand {
  return {
    throttle: Math.max(a.throttle, b.throttle),
    brake: Math.max(a.brake, b.brake),
    steer: Math.max(-1, Math.min(1, a.steer + b.steer)),
    swing: a.swing || b.swing,
    nitro: a.nitro || b.nitro,
  };
}

/**
 * Whether to show the touch controls: `?touch` forces them on and `?touch=0` off; otherwise on a
 * device whose main pointer is a finger.
 */
export function wantsTouch(
  params: URLSearchParams,
  env: { coarsePointer: boolean; touchEvents: boolean },
): boolean {
  const forced = params.get('touch');
  if (forced !== null) return forced !== '0' && forced !== 'false';
  return env.coarsePointer || env.touchEvents;
}

/** The browser's answer for `wantsTouch`. */
export function touchEnvironment(): { coarsePointer: boolean; touchEvents: boolean } {
  return {
    coarsePointer: window.matchMedia('(pointer: coarse)').matches,
    touchEvents: 'ontouchstart' in window,
  };
}

/** What the right-thumb buttons say on the bike and on foot. */
const LABELS = {
  riding: { throttle: 'GAS', brake: 'BRAKE', swing: 'SWING', nitro: 'NITRO' },
  walking: { throttle: 'RUN', brake: 'BACK', swing: 'LIFT', nitro: 'NITRO' },
} as const;

/**
 * On-screen controls for phones: a steer pad for the left thumb; gas, brake, swing and nitro for the
 * right; a pause button. Off the bike the same controls run on foot (gas forward, brake back, steer
 * turns) and swing lifts the bike. Adds `touch-mode` to `<html>` so the HUD can make room.
 */
export class TouchControls {
  private readonly input = new TouchInput();
  private readonly root: HTMLElement;
  private readonly pad: HTMLElement;
  private readonly knob: HTMLElement;
  private readonly buttons = new Map<TouchButton, HTMLElement>();
  private readonly pauseButton: HTMLButtonElement;
  private onPause: (() => void) | undefined;
  private mode: keyof typeof LABELS | undefined;

  constructor(parent: HTMLElement = document.body) {
    document.documentElement.classList.add('touch-mode');
    this.root = document.createElement('div');
    this.root.className = 'touch-controls';
    this.root.innerHTML = `
      <div class="touch-steer" data-steer>
        <span class="touch-steer-arrow">◀</span>
        <div class="touch-steer-knob" data-knob></div>
        <span class="touch-steer-arrow">▶</span>
      </div>
      <div class="touch-buttons">
        <div class="touch-btn touch-nitro" data-button="nitro"></div>
        <div class="touch-btn touch-swing" data-button="swing"></div>
        <div class="touch-btn touch-brake" data-button="brake"></div>
        <div class="touch-btn touch-throttle" data-button="throttle"></div>
      </div>
      <button class="touch-pause" type="button" aria-label="Pause">❚❚</button>`;
    parent.append(this.root);
    this.pad = this.root.querySelector<HTMLElement>('[data-steer]')!;
    this.knob = this.root.querySelector<HTMLElement>('[data-knob]')!;
    this.pauseButton = this.root.querySelector<HTMLButtonElement>('.touch-pause')!;
    for (const el of this.root.querySelectorAll<HTMLElement>('[data-button]')) {
      const button = el.dataset['button'] as TouchButton;
      this.buttons.set(button, el);
      el.addEventListener('pointerdown', (e) => {
        el.setPointerCapture(e.pointerId);
        this.input.press(e.pointerId, button);
        this.refresh();
      });
      this.onRelease(el);
    }
    this.pad.addEventListener('pointerdown', (e) => {
      this.pad.setPointerCapture(e.pointerId);
      this.steerAt(e);
    });
    this.pad.addEventListener('pointermove', (e) => {
      if (this.pad.hasPointerCapture(e.pointerId)) this.steerAt(e);
    });
    this.onRelease(this.pad);
    this.pauseButton.addEventListener('click', () => this.onPause?.());
    // A long press would open the text-selection or context menu.
    this.root.addEventListener('contextmenu', (e) => e.preventDefault());
    window.addEventListener('blur', () => {
      this.input.clear();
      this.refresh();
    });
    this.setMode('riding', false);
  }

  /** Called when the pause button is pressed. */
  setPauseHandler(handler: () => void): void {
    this.onPause = handler;
  }

  setPaused(paused: boolean): void {
    this.pauseButton.textContent = paused ? '▶' : '❚❚';
    this.pauseButton.setAttribute('aria-label', paused ? 'Resume' : 'Pause');
  }

  /** On the bike or on foot; `canLift` lights the lift button when the bike is in reach. */
  setMode(mode: 'riding' | 'walking', canLift: boolean): void {
    if (mode !== this.mode) {
      this.mode = mode;
      for (const [button, el] of this.buttons) el.textContent = LABELS[mode][button];
      this.root.dataset['mode'] = mode;
    }
    this.buttons.get('swing')!.dataset['ready'] = String(mode === 'walking' && canLift);
  }

  setVisible(visible: boolean): void {
    if (this.root.hidden === !visible) return;
    this.root.hidden = !visible;
    if (!visible) {
      this.input.clear();
      this.refresh();
    }
  }

  sample(): InputCommand {
    return this.input.sample();
  }

  private steerAt(e: PointerEvent): void {
    const rect = this.pad.getBoundingClientRect();
    const half = rect.width / 2;
    const offset = half > 0 ? (e.clientX - rect.left - half) / half : 0;
    this.input.steer(e.pointerId, offset);
    const clamped = Math.max(-1, Math.min(1, offset));
    this.knob.style.transform = `translateX(${clamped * (half - this.knob.offsetWidth / 2)}px)`;
  }

  private onRelease(el: HTMLElement): void {
    const release = (e: PointerEvent) => {
      this.input.release(e.pointerId);
      if (el === this.pad) this.knob.style.transform = '';
      this.refresh();
    };
    el.addEventListener('pointerup', release);
    el.addEventListener('pointercancel', release);
  }

  /** Show which buttons are held. */
  private refresh(): void {
    for (const [button, el] of this.buttons) el.classList.toggle('held', this.input.held(button));
  }
}
