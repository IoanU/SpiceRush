// Developer event inspector: SSE frames, HTTP calls, phases, auctions, ownership, contracts, errors.
import { state, subscribe } from './state.mjs';
import { el, fmt } from './dom.mjs';

let list, kind = '', search = '', follow = true, lastId = 0;
export function mountEvents() {
  list = document.getElementById('events');
  document.getElementById('ev-kind').addEventListener('change', e => { kind = e.target.value; full(); });
  document.getElementById('ev-search').addEventListener('input', e => { search = e.target.value.toLowerCase(); full(); });
  document.getElementById('ev-follow').addEventListener('change', e => { follow = e.target.checked; });
  document.getElementById('ev-clear').addEventListener('click', () => { state.events.length = 0; full(); });
  subscribe('events', append);
}
export function matches(ev, k, q) {
  if (k && ev.kind !== k) return false;
  if (!q) return true;
  return [ev.name, ev.team, ev.store, String(ev.tick)].some(v => v && String(v).toLowerCase().includes(q))
    || (ev.detail && JSON.stringify(ev.detail).toLowerCase().includes(q));
}
function row(ev) {
  return el('details', { class: 'ev ' + ev.kind }, [
    el('summary', {}, [el('span', { class: 'muted' }, fmt.time(ev.at) + ' '), el('span', { class: 'muted' }, `t${ev.tick} `),
      el('span', { class: 'k' }, ev.kind), ev.name]),
    ev.detail === undefined ? null : el('pre', {}, JSON.stringify(ev.detail, null, 1))]);
}
function full() { list.replaceChildren(...state.events.filter(e => matches(e, kind, search)).slice(-400).map(row)); lastId = state.events.at(-1)?.id ?? 0; scroll(); }
function append() {
  if (!state.events.length) return full();
  const fresh = state.events.filter(e => e.id > lastId);   // ids survive trimming of the bounded log
  list.append(...fresh.filter(e => matches(e, kind, search)).map(row)); lastId = state.events.at(-1)?.id ?? lastId;
  while (list.childElementCount > 600) list.firstElementChild.remove();                     // bounded DOM
  scroll();
}
function scroll() { if (follow) list.scrollTop = list.scrollHeight; }
