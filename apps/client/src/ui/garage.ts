import './garage.css';
import { getWeapon, RACER_WEAPON_IDS, type WeaponId } from '@street-rash/shared';

const STORAGE_KEY = 'street-rash.weapon';

/**
 * Plain-language blurb for each racer weapon. They all fight the same (four hits to knock a rider off,
 * same reach and speed), so the pick is about style.
 */
const BLURB: Record<string, string> = {
  hand: 'No weapon: boot riders off the bike.',
  bottle: 'A big glass bottle, swung by the neck.',
  bat: 'A metre of solid wood.',
  chain: 'Heavy steel links wrapped round your fist.',
  newspaper: "Today's news, rolled tight and taped.",
  racket: 'Serve it straight into their helmet.',
};

/**
 * The pre-race garage: pick what you ride with. Resolves with the chosen weapon when the player
 * starts (button, Enter or Space); number keys pick a weapon. Remembers the last pick.
 */
export function pickWeapon(root: HTMLElement, fallback: WeaponId): Promise<WeaponId> {
  const saved = localStorage.getItem(STORAGE_KEY);
  let chosen: WeaponId = RACER_WEAPON_IDS.includes(saved as WeaponId) ? (saved as WeaponId) : fallback;

  const el = document.createElement('div');
  el.className = 'garage';
  el.innerHTML = `
    <div class="garage-card">
      <h1>Garage</h1>
      <p>Pick your weapon for this race.</p>
      <div class="garage-weapons">
        ${RACER_WEAPON_IDS.map(
          (id, i) => `
          <button class="garage-weapon" data-id="${id}" type="button">
            <kbd class="key-hint">${i + 1}</kbd>
            <strong>${id === 'hand' ? 'No weapon (kick)' : getWeapon(id).name}</strong>
            <span>${BLURB[id] ?? ''}</span>
          </button>`,
        ).join('')}
      </div>
      <button class="garage-start" type="button">RACE<span class="key-hint"> · ENTER</span></button>
    </div>`;
  root.append(el);

  const buttons = [...el.querySelectorAll<HTMLButtonElement>('.garage-weapon')];
  const select = (id: WeaponId) => {
    chosen = id;
    for (const b of buttons) b.setAttribute('aria-pressed', String(b.dataset['id'] === id));
  };
  select(chosen);

  return new Promise((resolve) => {
    const done = () => {
      window.removeEventListener('keydown', onKey, true);
      el.remove();
      localStorage.setItem(STORAGE_KEY, chosen);
      resolve(chosen);
    };
    const onKey = (e: KeyboardEvent) => {
      const n = Number(e.key);
      if (n >= 1 && n <= RACER_WEAPON_IDS.length) select(RACER_WEAPON_IDS[n - 1]!);
      else if (e.key === 'Enter' || e.key === ' ') done();
      else return;
      e.preventDefault();
      e.stopPropagation();
    };
    window.addEventListener('keydown', onKey, true);
    for (const b of buttons) b.addEventListener('click', () => select(b.dataset['id'] as WeaponId));
    el.querySelector('.garage-start')!.addEventListener('click', done);
  });
}
