// Auction rounds as observed on the SSE stream (sequential and zone-parallel).
// "Leader" = highest bidder; "Owner" = who actually got the store (the server may award a FALLBACK bidder).
import { state, subscribe, displayName } from './state.mjs';
import { colorOf, symbolOf } from './colors.mjs';
import { el, fmt } from './dom.mjs';

let root;
export function mountAuction(container) {
  root = container; subscribe('auction', render); subscribe('match', render);
  setInterval(() => root.querySelectorAll('[data-ends]').forEach(n => {
    const s = Math.max(0, (Number(n.dataset.ends) - Date.now()) / 1000); n.textContent = s.toFixed(1) + ' s'; }), 200);
}

const team = t => t ? el('span', { style: { color: colorOf(t) } }, `${symbolOf(t)} ${displayName(t)}`) : '—';

function render() {
  const rounds = [...state.match.auctions.values()].sort((a, b) => b.roundId - a.roundId);
  const open = rounds.filter(r => r.status === 'OPEN'), closed = rounds.filter(r => r.status !== 'OPEN');
  const g = state.match.game;
  root.replaceChildren(
    el('p', { class: 'note' }, g ? `Strategy ${g.auctionStrategy ?? '—'} · round ${g.auctionRoundDurationSeconds} s · max ${g.auctionMaxStoresPerTeam} stores/team · bids ${fmt.n(g.auctionMinBid)}–${fmt.n(g.auctionMaxBid)}`
      : 'No game.'),
    el('p', { class: 'note' }, 'Bid history = changes of the highest bid observed by this dashboard (the server does not stream every bid).'),
    el('h3', {}, `Open rounds (${open.length})`),
    ...(open.length ? open.map(card) : [el('p', { class: 'muted' }, state.match.phase === 'AUCTION' ? 'Waiting for the next round…' : 'None.')]),
    el('h3', {}, `Closed rounds (${closed.length})`),
    el('div', { class: 'scroll' }, el('table', {}, [
      el('thead', {}, el('tr', {}, ['#', 'Store', 'Cap', 'High bid', 'Leader', 'Outcome', 'Owner'].map(h => el('th', {}, h)))),
      el('tbody', {}, closed.map(r => el('tr', {}, [el('td', {}, r.roundId), el('td', {}, r.storeName), el('td', { class: 'num' }, r.shelfCapacity),
        el('td', { class: 'num' }, fmt.n(r.high)), el('td', {}, team(r.leader)),
        el('td', { class: r.outcome === 'FALLBACK' ? 'warn' : '' }, r.outcome ?? '—'),
        el('td', {}, r.winner === undefined ? '…' : team(r.winner))]))),
    ])));
}

function card(r) {
  return el('div', { class: 'round open' }, [
    el('div', { class: 'row' }, [el('b', {}, r.storeName), el('span', { class: 'muted' }, `round ${r.roundId} · shelf ${r.shelfCapacity}`),
      r.restricted ? el('span', { class: 'badge' }, 'restricted') : null]),
    el('div', { class: 'muted' }, `zones: ${(r.zoneNames ?? []).join(', ') || '—'}`),
    el('div', { class: 'row' }, ['High bid ', el('b', {}, fmt.n(r.high)), ' · leader ', team(r.leader), ' · ends in ',
      el('span', { class: 'countdown', 'data-ends': r.endsAt }, '…')]),
    el('div', { class: 'bids' }, r.bids.slice(-12).reverse().map(b => el('div', {}, [fmt.time(b.at), ' ', fmt.n(b.amount), ' — ', team(b.team)]))),
  ]);
}
