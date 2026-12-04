// Timeline: slide back through the ticks this dashboard recorded, step frame by frame, return to live.
// The server cannot rewind, so going "forward" past the live tick means running the game (speed / Step).
import { state, subscribe, notify } from './state.mjs';

const $ = id => document.getElementById(id);

export function mountTimeline() {
  const range = $('tl-range');
  range.addEventListener('input', () => go(Number(range.value)));
  $('tl-back').addEventListener('click', () => go(index() - 1));
  $('tl-fwd').addEventListener('click', () => go(index() + 1));
  $('tl-live').addEventListener('click', () => go(Infinity));
  document.addEventListener('keydown', e => {
    if (e.target.matches('input:not([type=range]), select, textarea') || !state.match.frames.length) return;
    if (e.key === 'ArrowLeft') { go(index() - 1); e.preventDefault(); }
    if (e.key === 'ArrowRight') { go(index() + 1); e.preventDefault(); }
  });
  subscribe('view', render);
}

const index = () => state.match.view ?? state.match.frames.length - 1;

/** Move to frame i; at or past the newest frame the views follow the live game again. */
export function go(i) {
  const m = state.match, last = m.frames.length - 1;
  if (last < 0) return;
  const next = Math.max(0, Math.min(last, i));
  m.view = next === last ? null : next;
  notify('view', 'map', 'standings', 'match', 'log', 'charts', 'auction');
}

function render() {
  const m = state.match, n = m.frames.length;
  $('timeline').hidden = n === 0;
  if (!n) return;
  const range = $('tl-range'), i = index(), f = m.frames[i];
  range.max = String(n - 1);
  range.value = String(i);
  const live = m.view === null;
  $('tl-label').textContent = live ? `Tick ${f.tick} · live` : `Tick ${f.tick} of ${m.frames[n - 1].tick} · replay`;
  $('timeline').classList.toggle('replay', !live);
  $('tl-back').disabled = i <= 0;
  $('tl-fwd').disabled = live;
  $('tl-live').disabled = live;
}
