import './results.css';
import { racePayout } from '@street-rash/shared';
import type { RaceResult } from '@street-rash/sim';
import { type Crew, crewBadgeUrl } from '../render/crews';
import { formatTime, ordinal } from './race-hud';

/** The end-of-race table: every rider's place and time, and the player's winnings preview. */
export class ResultsScreen {
  private readonly root: HTMLElement;
  private shown = false;

  constructor(
    parent: HTMLElement,
    private readonly onRestart: () => void,
  ) {
    this.root = document.createElement('div');
    this.root.className = 'results';
    this.root.hidden = true;
    parent.append(this.root);
    window.addEventListener('keydown', (e) => {
      if (this.shown && e.code === 'KeyR') this.onRestart();
    });
  }

  get visible(): boolean {
    return this.shown;
  }

  show(
    results: readonly RaceResult[],
    player: number,
    names: (riderId: number) => string,
    crews: (riderId: number) => Crew | undefined = () => undefined,
  ): void {
    if (this.shown) return;
    this.shown = true;
    const mine = results.find((r) => r.riderId === player)!;
    const pay = racePayout(mine);
    const rows = results
      .map(
        (r) => `<tr class="${r.riderId === player ? 'me' : ''}">
          <td>${r.finished ? ordinal(r.position) : 'DNF'}</td>
          <td>${escape(names(r.riderId))}</td>
          <td class="results-crew">${crewCell(crews(r.riderId))}</td>
          <td>${r.time === null ? '–' : formatTime(r.time)}</td>
          <td>${r.bestLap === null ? '–' : formatTime(r.bestLap)}</td>
          <td>${r.knockdowns}</td>
          <td>${r.crashes}</td>
        </tr>`,
      )
      .join('');
    this.root.innerHTML = `
      <div class="results-card">
        <h1>${mine.finished ? `You finished ${ordinal(mine.position)}` : 'Did not finish'}</h1>
        <table>
          <thead><tr><th>Pos</th><th>Rider</th><th>Crew</th><th>Time</th><th>Best lap</th><th>KOs</th><th>Falls</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
        <dl class="results-pay">
          <dt>Place</dt><dd>$${pay.place}</dd>
          <dt>Knockdowns ×${mine.knockdowns}</dt><dd>$${pay.knockdowns}</dd>
          <dt>Clean laps ×${mine.cleanLaps}</dt><dd>$${pay.cleanLaps}</dd>
          <dt>Total</dt><dd>$${pay.total}</dd>
        </dl>
        <p class="results-note">Winnings preview: the server confirms the payout once accounts exist.</p>
        <button type="button" data-restart>Race again<span class="key-hint"> (R)</span></button>
      </div>`;
    this.root.querySelector('[data-restart]')!.addEventListener('click', this.onRestart);
    this.root.hidden = false;
  }
}

function escape(text: string): string {
  return text.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
}

function crewCell(crew: Crew | undefined): string {
  if (!crew) return '–';
  return `<img src="${crewBadgeUrl(crew)}" alt=""><span style="color:${crew.color}">${escape(crew.name)}</span>`;
}
