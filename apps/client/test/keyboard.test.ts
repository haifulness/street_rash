import { describe, expect, it, vi } from 'vitest';
import { Keyboard } from '../src/input/keyboard';

function key(type: 'keydown' | 'keyup', code: string, repeat = false) {
  const e = new Event(type, { cancelable: true });
  Object.assign(e, { code, repeat });
  return e;
}

describe('Keyboard', () => {
  it('maps WASD, Space and Enter to an input command', () => {
    const target = new EventTarget();
    const kb = new Keyboard(target);
    expect(kb.sample()).toEqual({ throttle: 0, brake: 0, steer: 0, swing: false, nitro: false });

    for (const code of ['KeyW', 'KeyD', 'Space', 'Enter'])
      target.dispatchEvent(key('keydown', code));
    expect(kb.sample()).toEqual({ throttle: 1, brake: 0, steer: 1, swing: true, nitro: true });

    target.dispatchEvent(key('keydown', 'KeyA'));
    target.dispatchEvent(key('keydown', 'KeyS'));
    expect(kb.sample()).toMatchObject({ brake: 1, steer: 0 });

    target.dispatchEvent(key('keyup', 'KeyD'));
    expect(kb.sample().steer).toBe(-1);
  });

  it('keeps a Space tap that is released before the next sample, for one sample', () => {
    const target = new EventTarget();
    const kb = new Keyboard(target);
    target.dispatchEvent(key('keydown', 'Space'));
    target.dispatchEvent(key('keyup', 'Space'));
    expect(kb.sample().swing).toBe(true);
    expect(kb.sample().swing).toBe(false);
  });

  it('blocks the browser default for game keys only', () => {
    const target = new EventTarget();
    new Keyboard(target);
    const space = key('keydown', 'Space');
    const tab = key('keydown', 'Tab');
    target.dispatchEvent(space);
    target.dispatchEvent(tab);
    expect(space.defaultPrevented).toBe(true);
    expect(tab.defaultPrevented).toBe(false);
  });

  it('releases every key when the window loses focus', () => {
    const target = new EventTarget();
    const kb = new Keyboard(target);
    target.dispatchEvent(key('keydown', 'KeyW'));
    target.dispatchEvent(new Event('blur'));
    expect(kb.sample().throttle).toBe(0);
  });

  it('toggles pause on Esc once per press', () => {
    const target = new EventTarget();
    const kb = new Keyboard(target);
    const onPause = vi.fn();
    kb.setPauseHandler(onPause);
    target.dispatchEvent(key('keydown', 'Escape'));
    target.dispatchEvent(key('keydown', 'Escape', true));
    expect(onPause).toHaveBeenCalledTimes(1);
  });

  it('stops listening after dispose', () => {
    const target = new EventTarget();
    const kb = new Keyboard(target);
    kb.dispose();
    target.dispatchEvent(key('keydown', 'KeyW'));
    expect(kb.sample().throttle).toBe(0);
  });
});
