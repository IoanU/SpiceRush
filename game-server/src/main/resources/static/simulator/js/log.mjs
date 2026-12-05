// Game log: what happened, grouped by tick (auction bids and sales, contracts, prices, stock, alerts).
import { state, subscribe, current } from './state.mjs';
import { el, teamChip } from './dom.mjs';

export const KINDS = { all: 'Everything', auction: 'Auction', sales: 'Sales', contract: 'Contracts', price: 'Prices', alert: 'Alerts' };
// The DOM holds a window of the log (MAX_SHOWN lines while following the live end); scrolling to the top loads
// older entries in chunks of OLDER_CHUNK, back to the start of the game. The state keeps the whole log.
const MAX_SHOWN = 1500, OLDER_CHUNK = 1000;
let box, filter = 'all', shownId = 0, oldestId = Infinity, shownKey = '', lastHeader = null, follow = true;

export function mountLog() {
  box = document.getElementById('log');
  box.addEventListener('scroll', () => {
    follow = box.scrollHeight - box.scrollTop - box.clientHeight < 40;   // scrolled up = stop following
    if (box.scrollTop < 60) loadOlder();
  });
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

function lines(entries, prevHeader) {
  const frag = document.createDocumentFragment();
  let h0 = prevHeader;
  for (const e of entries) {
    const h = heading(e);
    if (h !== h0) { frag.append(el('div', { class: 'log-tick', 'data-h': h }, h)); h0 = h; }
    frag.append(el('div', { class: 'log-line ' + e.kind, 'data-id': e.id }, [e.team ? teamChip(e.team) : null, el('span', {}, e.text)]));
  }
  return { frag, last: h0 };
}

function shown() {
  const team = state.selection.team ?? null, upTo = current().logId;   // rewound: only what happened up to that tick
  return visibleEntries(state.match.log, filter, team).filter(e => e.id <= upTo);
}

function render(full) {
  const team = state.selection.team ?? null, upTo = current().logId;
  const key = `${filter}|${team}|${state.match.gameId}|${upTo}`;
  if (key !== shownKey) { full = true; shownKey = key; }
  let entries = shown();
  if (full) { box.replaceChildren(); lastHeader = null; shownId = 0; entries = entries.slice(-MAX_SHOWN); oldestId = Infinity; }
  else entries = entries.filter(e => e.id > shownId);
  if (entries.length) {
    const { frag, last } = lines(entries, lastHeader);
    lastHeader = last;
    shownId = entries[entries.length - 1].id;
    oldestId = Math.min(oldestId, entries[0].id);
    box.querySelector(':scope > p.muted')?.remove();
    box.append(frag);
  }
  // trim the top only while following the live end (reading older lines keeps them)
  if (follow) {
    while (box.children.length > MAX_SHOWN) box.firstElementChild.remove();
    const first = box.querySelector(':scope > .log-line');
    if (first) oldestId = Number(first.dataset.id);
  }
  if (!box.children.length) box.append(el('p', { class: 'muted pad' }, 'Events appear here as the game runs.'));
  if (full) follow = true;
  if (follow) box.scrollTop = box.scrollHeight;
}

/** Prepend the next older chunk of the (filtered) log, keeping the reader's position. */
function loadOlder() {
  if (!Number.isFinite(oldestId)) return;
  const older = shown().filter(e => e.id < oldestId);
  if (!older.length) return;
  const chunk = older.slice(-OLDER_CHUNK);
  const { frag, last } = lines(chunk, null);
  const top = box.firstElementChild;
  if (top?.classList.contains('log-tick') && top.dataset.h === last) top.remove();   // same tick continues: one header
  const before = box.scrollHeight;
  box.prepend(frag);
  box.scrollTop += box.scrollHeight - before;
  oldestId = chunk[0].id;
}
