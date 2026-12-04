// Game log: what happened, grouped by tick (auction bids and sales, contracts, prices, stock, alerts).
import { state, subscribe, current } from './state.mjs';
import { el, teamChip } from './dom.mjs';

export const KINDS = { all: 'Everything', auction: 'Auction', sales: 'Sales', contract: 'Contracts', price: 'Prices', alert: 'Alerts' };
const MAX_SHOWN = 1500;
let box, filter = 'all', shownId = 0, shownKey = '', lastHeader = null, follow = true;

export function mountLog() {
  box = document.getElementById('log');
  box.addEventListener('scroll', () => { follow = box.scrollHeight - box.scrollTop - box.clientHeight < 40; });   // scrolled up = stop following
  const select = document.getElementById('log-filter');
  select.replaceChildren(...Object.entries(KINDS).map(([k, v]) => el('option', { value: k }, v)));
  select.addEventListener('change', () => { filter = select.value; render(true); });
  subscribe('log', () => render(false));
  subscribe('select', () => render(true));
  subscribe('view', () => render(false));
}

/** Entries visible under a kind filter and an optional team (phase lines always stay). */
export function visibleEntries(log, kind, team) {
  return log.filter(e => (kind === 'all' || e.kind === kind || e.kind === 'phase') && (!team || !e.team || e.team === team));
}

function heading(e) {
  return e.phase === 'PLAYING' || e.phase === 'FINISHED' ? `Tick ${e.tick}` : e.phase === 'AUCTION' ? 'Auction' : 'Setup';
}

function render(full) {
  const team = state.selection.team ?? null, upTo = current().logId;   // rewound: only what happened up to that tick
  const key = `${filter}|${team}|${state.match.gameId}|${upTo}`;
  if (key !== shownKey) { full = true; shownKey = key; }
  let entries = visibleEntries(state.match.log, filter, team).filter(e => e.id <= upTo);
  if (full) { box.replaceChildren(); lastHeader = null; shownId = 0; entries = entries.slice(-MAX_SHOWN); }
  else entries = entries.filter(e => e.id > shownId);
  const frag = document.createDocumentFragment();
  for (const e of entries) {
    const h = heading(e);
    if (h !== lastHeader) { frag.append(el('div', { class: 'log-tick' }, h)); lastHeader = h; }
    frag.append(el('div', { class: 'log-line ' + e.kind }, [e.team ? teamChip(e.team) : null, el('span', {}, e.text)]));
    shownId = e.id;
  }
  box.querySelector(':scope > p.muted')?.remove();
  box.append(frag);
  while (box.children.length > MAX_SHOWN) box.firstElementChild.remove();
  if (!box.children.length) box.append(el('p', { class: 'muted pad' }, 'Events appear here as the game runs.'));
  if (full) follow = true;
  if (follow) box.scrollTop = box.scrollHeight;
}
