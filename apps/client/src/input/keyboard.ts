import type { InputCommand } from '@street-rash/shared';

/** Game controls by physical key position (`KeyboardEvent.code`), so they work on any layout. */
/** Anything that emits keyboard and blur events: `window` in the game, an `EventTarget` in tests. */
export type KeyEventSource = Pick<EventTarget, 'addEventListener' | 'removeEventListener'>;

const GAME_KEYS = new Set(['KeyW', 'KeyA', 'KeyS', 'KeyD', 'Space', 'Enter']);
/** Keys whose press counts even if released before the next sim tick reads it. */
const TAP_KEYS = new Set(['Space', 'Enter']);

/**
 * Tracks held keys and turns them into an `InputCommand` each sim tick.
 * W accelerate · S brake · A/D steer · Space swing · Enter nitro.
 */
export class Keyboard {
  private readonly held = new Set<string>();
  /** Tap keys pressed since the last sample: a quick tap between two ticks still counts. */
  private readonly tapped = new Set<string>();
  private readonly target: KeyEventSource;
  private onPause: (() => void) | undefined;

  constructor(target: KeyEventSource = window) {
    this.target = target;
    target.addEventListener('keydown', this.handleKeyDown);
    target.addEventListener('keyup', this.handleKeyUp);
    target.addEventListener('blur', this.handleBlur);
  }

  /** Called when Esc is pressed. */
  setPauseHandler(handler: () => void): void {
    this.onPause = handler;
  }

  sample(): InputCommand {
    const left = this.held.has('KeyA');
    const right = this.held.has('KeyD');
    return {
      throttle: this.held.has('KeyW') ? 1 : 0,
      brake: this.held.has('KeyS') ? 1 : 0,
      steer: (right ? 1 : 0) - (left ? 1 : 0),
      swing: this.down('Space'),
      nitro: this.down('Enter'),
    };
  }

  /** Held now, or tapped since the last sample (and cleared by reading it). */
  private down(code: string): boolean {
    const tapped = this.tapped.delete(code);
    return tapped || this.held.has(code);
  }

  dispose(): void {
    this.target.removeEventListener('keydown', this.handleKeyDown);
    this.target.removeEventListener('keyup', this.handleKeyUp);
    this.target.removeEventListener('blur', this.handleBlur);
  }

  private readonly handleKeyDown = (e: Event): void => this.onKeyDown(e as KeyboardEvent);

  private onKeyDown(e: KeyboardEvent): void {
    if (e.code === 'Escape') {
      if (!e.repeat) this.onPause?.();
      return;
    }
    if (!GAME_KEYS.has(e.code)) return;
    // Space would scroll and Enter would activate focused buttons.
    e.preventDefault();
    this.held.add(e.code);
    if (TAP_KEYS.has(e.code) && !e.repeat) this.tapped.add(e.code);
  }

  private readonly handleKeyUp = (e: Event): void => {
    this.held.delete((e as KeyboardEvent).code);
  };

  /** Keys released while the window is unfocused never send keyup; drop them so the bike doesn't run away. */
  private readonly handleBlur = (): void => {
    this.held.clear();
    this.tapped.clear();
  };
}
