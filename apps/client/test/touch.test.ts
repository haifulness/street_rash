import { describe, expect, it } from 'vitest';
import {
  mergeInputs,
  steerFromOffset,
  STEER_DEAD_ZONE,
  STEER_FULL,
  TouchInput,
  wantsTouch,
} from '../src/input/touch';

const NEUTRAL = { throttle: 0, brake: 0, steer: 0, swing: false, nitro: false };

describe('steerFromOffset', () => {
  it('ignores the dead zone round the centre', () => {
    expect(steerFromOffset(0)).toBe(0);
    expect(steerFromOffset(STEER_DEAD_ZONE)).toBe(0);
    expect(steerFromOffset(-STEER_DEAD_ZONE)).toBe(0);
  });

  it('steers in proportion, to full lock near the edge and beyond it', () => {
    const mid = (STEER_DEAD_ZONE + STEER_FULL) / 2;
    expect(steerFromOffset(mid)).toBeCloseTo(0.5);
    expect(steerFromOffset(-mid)).toBeCloseTo(-0.5);
    expect(steerFromOffset(STEER_FULL)).toBe(1);
    expect(steerFromOffset(-1.6)).toBe(-1);
  });
});

describe('TouchInput', () => {
  it('starts neutral', () => {
    expect(new TouchInput().sample()).toEqual(NEUTRAL);
  });

  it('steers and throttles with two thumbs at once', () => {
    const touch = new TouchInput();
    touch.steer(1, -1);
    touch.press(2, 'throttle');
    expect(touch.sample()).toEqual({ ...NEUTRAL, throttle: 1, steer: -1 });

    touch.release(1);
    expect(touch.sample()).toEqual({ ...NEUTRAL, throttle: 1 });
    touch.release(2);
    expect(touch.sample()).toEqual(NEUTRAL);
  });

  it('follows a thumb dragged across the pad', () => {
    const touch = new TouchInput();
    touch.steer(7, 0.9);
    expect(touch.sample().steer).toBe(1);
    touch.steer(7, 0);
    expect(touch.sample().steer).toBe(0);
  });

  it('holds gas and brake together, as the keys can', () => {
    const touch = new TouchInput();
    touch.press(1, 'throttle');
    touch.press(2, 'brake');
    expect(touch.sample()).toMatchObject({ throttle: 1, brake: 1 });
  });

  it('keeps a swing or nitro tap released before the next sample, for one sample', () => {
    const touch = new TouchInput();
    touch.press(3, 'swing');
    touch.press(4, 'nitro');
    touch.release(3);
    touch.release(4);
    expect(touch.sample()).toMatchObject({ swing: true, nitro: true });
    expect(touch.sample()).toMatchObject({ swing: false, nitro: false });
  });

  it('keeps a held swing down across samples', () => {
    const touch = new TouchInput();
    touch.press(3, 'swing');
    touch.sample();
    expect(touch.sample().swing).toBe(true);
  });

  it('keeps a button down while another thumb on it lets go', () => {
    const touch = new TouchInput();
    touch.press(1, 'throttle');
    touch.press(2, 'throttle');
    touch.release(1);
    expect(touch.sample().throttle).toBe(1);
  });

  it('lets go of everything on clear', () => {
    const touch = new TouchInput();
    touch.press(1, 'throttle');
    touch.press(2, 'swing');
    touch.steer(3, 1);
    touch.clear();
    expect(touch.sample()).toEqual(NEUTRAL);
  });
});

describe('mergeInputs', () => {
  it('lets either source press and adds steering up to full lock', () => {
    expect(
      mergeInputs(
        { throttle: 1, brake: 0, steer: 0.6, swing: false, nitro: true },
        { throttle: 0, brake: 1, steer: 0.7, swing: true, nitro: false },
      ),
    ).toEqual({ throttle: 1, brake: 1, steer: 1, swing: true, nitro: true });
  });

  it('cancels opposite steering', () => {
    expect(mergeInputs({ ...NEUTRAL, steer: -1 }, { ...NEUTRAL, steer: 1 }).steer).toBe(0);
  });
});

describe('wantsTouch', () => {
  const desktop = { coarsePointer: false, touchEvents: false };
  const phone = { coarsePointer: true, touchEvents: true };

  it('shows the controls on touch devices only', () => {
    expect(wantsTouch(new URLSearchParams(''), phone)).toBe(true);
    expect(wantsTouch(new URLSearchParams(''), { coarsePointer: false, touchEvents: true })).toBe(
      true,
    );
    expect(wantsTouch(new URLSearchParams(''), desktop)).toBe(false);
  });

  it('can be forced on or off with ?touch', () => {
    expect(wantsTouch(new URLSearchParams('touch'), desktop)).toBe(true);
    expect(wantsTouch(new URLSearchParams('touch=1'), desktop)).toBe(true);
    expect(wantsTouch(new URLSearchParams('touch=0'), phone)).toBe(false);
  });
});
