import { BIKES, type BikeStats } from '@street-rash/shared';
import type { Sim } from '@street-rash/sim';
import GUI from 'lil-gui';

type NumericKey = {
  [K in keyof BikeStats]: BikeStats[K] extends number ? K : never;
}[keyof BikeStats];

/** [min, max, step] for each live-tunable stat. Wheelbase and wheel size need a new bike, so they're absent. */
const RANGES: Partial<Record<NumericKey, [number, number, number]>> = {
  massKg: [100, 400, 1],
  topSpeed: [10, 80, 0.5],
  accel: [1, 20, 0.1],
  brakeDecel: [2, 25, 0.1],
  turnRate: [0.5, 4, 0.05],
  grip: [2, 25, 0.1],
  suspensionTravel: [0.05, 0.3, 0.005],
  suspensionFrequency: [0.8, 5, 0.05],
  suspensionDamping: [0.05, 1.5, 0.01],
  nitroAccel: [0, 20, 0.1],
  nitroTopSpeedBonus: [0, 30, 0.5],
  nitroDurationSec: [0.5, 6, 0.1],
  nitroCooldownSec: [0.5, 20, 0.1],
  crashSpeedLoss: [2, 30, 0.5],
};

/**
 * Dev-only panel for tuning the player's bike live. Changes apply to the running sim; "Copy stats"
 * puts the JSON on the clipboard to paste back into the catalog.
 */
export function createTuningPanel(sim: Sim, riderId: number, bikeId: string): GUI {
  const gui = new GUI({ title: 'Bike tuning (dev)' });
  const stats = sim.stats(riderId);

  const choice = { bike: bikeId };
  gui
    .add(choice, 'bike', Object.fromEntries(BIKES.map((b) => [b.name, b.id])))
    .name('Bike (reloads)')
    .onChange((id: string) => {
      const url = new URL(location.href);
      url.searchParams.set('bike', id);
      location.href = url.toString();
    });

  for (const [key, [min, max, step]] of Object.entries(RANGES) as [
    NumericKey,
    [number, number, number],
  ][]) {
    gui.add(stats, key, min, max, step).onChange(() => sim.setStats(riderId, stats));
  }

  gui
    .add(
      {
        copy: () => {
          const json = JSON.stringify(stats, null, 2);
          console.info('Bike stats', json);
          void navigator.clipboard?.writeText(json);
        },
      },
      'copy',
    )
    .name('Copy stats JSON');
  gui.close();
  return gui;
}
