// Top bar (game, progress, pause / step / speed), the phase card and the standings table.
import { admin } from './api.mjs';
import { state, subscribe, notify, placeName, current } from './state.mjs';
import { setClock, startAuction, cancelGame, exitImport } from './controller.mjs';
import { el, fmt, toast, teamChip } from './dom.mjs';
import { botName } from './labels.mjs';

const $ = id => document.getElementById(id);
const SPEEDS = [0.25, 0.5, 1, 2, 4, 10, 40];
const guard = fn => async (...a) => { try { await fn(...a); } catch (error) { toast(error.message); } };
const PHASE_LABEL = { LOBBY: 'Lobby', AUCTION: 'Auction', PLAYING: 'Playing', FINISHED: 'Finished', CANCELLED: 'Cancelled' };

export function mountBoard() {
  for (const t of ['match', 'auction', 'select', 'standings', 'view']) subscribe(t, phaseCard);
  for (const t of ['match', 'standings', 'select', 'view']) subscribe(t, standings);
  subscribe('match', topBar);
  setInterval(() => document.querySelectorAll('[data-ends]').forEach(n => {
    n.textContent = Math.max(0, (Number(n.dataset.ends) - Date.now()) / 1000).toFixed(1) + ' s'; }), 100);
}

// ------------------------------------------------------------------ helpers

const phaseOf = m => !m.gameId ? null : m.game?.status === 'CANCELLED' ? 'CANCELLED' : m.phase;
const botOf = team => state.match.bots.find(b => b.teamName === team) ?? null;
const ownedBy = team => [...current().stores.values()].filter(s => s.owner === team);
const select = sel => { state.selection = sel; notify('select'); };

/** running / done (clean exit) / crashed (any non-zero exit). */
export function botState(bot) {
  if (!bot) return { text: '', cls: '' };
  if (bot.alive) return { text: 'running', cls: 'ok' };
  if (bot.exitCode === 0) return { text: 'done', cls: '' };
  return { text: `crashed (exit ${bot.exitCode})`, cls: 'bad' };
}
function botCell(team) {
  const bot = botOf(team), st = botState(bot);
  return el('span', { class: 'bot' + (bot && botName(bot).startsWith('★') ? ' starred' : '') }, bot ? [botName(bot), st.cls === 'bad' ? el('span', { class: 'bad' }, ` · ${st.text}`) : null] : '—');
}
function row(label, value) { return el('div', { class: 'drow' }, [el('span', { class: 'muted' }, label), el('span', {}, value)]); }
function back() { return el('button', { class: 'ghost back', onclick: () => select({}) }, '← Back'); }

// ------------------------------------------------------------------ who is doing what (auction and playing)

const maxStores = () => state.match.game?.auctionMaxStoresPerTeam ?? 2;
/** Stores each team won at the auction, with the price paid: team -> [{store, price}]. */
export function wonAtAuction(m) {
  const won = new Map();
  for (const r of [...m.rounds.values()].sort((a, b) => a.roundId - b.roundId))
    if (r.winner) won.set(r.winner, [...(won.get(r.winner) ?? []), { store: r.storeName, price: r.price }]);
  return won;
}
const topBid = r => r.bids.reduce((best, b) => (!best || b.amount > best.amount ? b : best), null);
/** Highest bid of `team` in round `r`, or null. */
const bidOf = (r, team) => r.bids.filter(b => b.team === team).reduce((best, b) => (!best || b.amount > best.amount ? b : best), null);

/** What a team is doing right now: {text, cls}. Auction: leading / outbid / waiting / done. Playing: its last
 *  action (contract, price) if recent, else waiting since tick N. */
export function doingNow(m, team, won = wonAtAuction(m)) {
  const phase = phaseOf(m), bot = botOf(team), st = botState(bot);
  if (st.cls === 'bad') return { text: st.text, cls: 'bad' };
  const owned = (won.get(team) ?? []).length;
  if (phase === 'LOBBY') return { text: 'waiting for the auction', cls: 'muted' };
  if (phase === 'AUCTION') {
    if (owned >= maxStores()) return { text: `done · ${owned}/${maxStores()} stores`, cls: 'muted' };
    const open = [...m.rounds.values()].filter(r => r.status === 'OPEN');
    const mine = open.map(r => ({ r, b: bidOf(r, team), top: topBid(r) })).filter(x => x.b);
    const lead = mine.find(x => x.top && x.top.team === team);
    if (lead) return { text: `leading ${placeName(lead.r.storeName)} · ${fmt.n(lead.b.amount)}`, cls: 'ok' };
    if (mine.length) {
      const x = mine[0];
      return { text: `outbid on ${placeName(x.r.storeName)} · ${fmt.n(x.b.amount)} < ${fmt.n(x.top.amount)}`, cls: 'warn' };
    }
    const last = m.activity.get(team);
    return { text: open.length ? `waiting · not bidding${owned ? ` (${owned}/${maxStores()} stores)` : ''}` : 'waiting for the next round',
      cls: 'muted', title: last ? `last: ${last.text}` : 'no bid yet' };
  }
  if (phase === 'PLAYING' || phase === 'FINISHED' || phase === 'CANCELLED') {
    if (!owned && !ownedBy(team).length) return { text: 'no store · watching', cls: 'muted' };
    const a = m.activity.get(team), tick = current().tick;
    if (a && a.phase === 'PLAYING' && tick - a.tick <= 2) return { text: a.text, cls: 'ok' };
    return { text: a && a.phase === 'PLAYING' ? `waiting · last action tick ${a.tick}` : 'waiting · no action yet', cls: 'muted',
      title: a ? `last: ${a.text}` : '' };
  }
  return { text: '', cls: '' };
}
function doingCell(m, team, won) {
  const d = doingNow(m, team, won);
  return el('span', { class: 'doing ' + d.cls, title: d.title ?? d.text }, d.text);
}
function wonCell(won, team) {
  const list = won.get(team) ?? [];
  return list.length ? el('span', { class: 'won' }, list.map(w => `${placeName(w.store)} · ${fmt.n(w.price)}`).join(', '))
    : el('span', { class: 'muted' }, '—');
}

// ------------------------------------------------------------------ top bar

function topBar() {
  const m = state.match, g = m.game, phase = phaseOf(m);
  $('game-name').textContent = (m.imported ? 'Imported · ' : '') + (g?.gameName ?? 'No simulation');
  const pill = $('phase');
  pill.hidden = !phase; pill.textContent = PHASE_LABEL[phase] ?? ''; pill.className = 'pill ' + (phase ?? '').toLowerCase();

  const total = g?.playingTicks ?? 0, tick = ['PLAYING', 'FINISHED'].includes(phase) ? current().tick : 0;
  $('tick').textContent = total ? `Tick ${fmt.n(Math.min(tick, total))} / ${fmt.n(total)}` : '';
  $('tick-bar').style.width = total ? `${Math.min(100, 100 * tick / total)}%` : '0%';

  const c = m.clock ?? { paused: false, speed: 1 }, live = ['LOBBY', 'AUCTION', 'PLAYING'].includes(phase);
  const canStep = c.paused && phase === 'PLAYING';
  $('clock').replaceChildren(
    el('button', { class: c.paused && live ? 'primary' : '', disabled: !live, onclick: guard(() => setClock({ paused: !c.paused })) },
      c.paused ? 'Resume' : 'Pause'),
    el('button', { disabled: !canStep, title: 'One tick (while paused)', onclick: guard(() => setClock({ step: 1 })) }, 'Step'),
    el('button', { disabled: !canStep, title: 'Ten ticks (while paused)', onclick: guard(() => setClock({ step: 10 })) }, '+10'),
    el('div', { class: 'seg' }, SPEEDS.map(v => el('button', { class: Math.abs(v - c.speed) < 1e-9 ? 'on' : '', disabled: !live,
      onclick: guard(() => setClock({ speed: v })) }, `${v}×`))),
  );
  const tickMs = g?.tickIntervalMs;
  $('clock-note').textContent = !live ? ''
    : c.paused ? (phase === 'AUCTION' ? 'Paused · round timer frozen, bots can still bid' : 'Paused')
    : c.pauseAtPlay ? 'Will pause at the first tick'
    : phase === 'PLAYING' && tickMs ? tickNote(tickMs / c.speed, c.speed)
    : phase === 'AUCTION' && g ? `${fmt.d(g.auctionRoundDurationSeconds / c.speed, 1)} s per round` : '';
  $('banner').textContent = m.progress ?? '';
  $('banner').hidden = !m.progress;
}

// ------------------------------------------------------------------ phase card

function phaseCard() {
  const m = state.match, root = $('phase-card'), phase = phaseOf(m);
  const put = (...nodes) => root.replaceChildren(...nodes.flat().filter(n => n !== null && n !== undefined && n !== false));
  if (!m.gameId) return put(el('h2', {}, 'No game yet'),
    el('p', { class: 'muted' }, 'Pick the bots and settings, then watch the auction and the game here.'),
    el('button', { class: 'primary', onclick: () => $('btn-new').click() }, 'New simulation'));
  if (state.selection.store) return put(storeDetail(state.selection.store));
  if (state.selection.team) return put(teamDetail(state.selection.team));
  if (current().replay) return put(overview());
  if (phase === 'LOBBY') return put(lobby());
  if (phase === 'AUCTION') return put(auction());
  if (phase === 'FINISHED' || phase === 'CANCELLED') return put(finished(phase));
  put(overview());
}

function lobby() {
  const m = state.match, joined = m.roster.filter(t => t.connected).length;
  return [el('h2', {}, 'Waiting for bots'),
    el('p', { class: 'big-num' }, `${joined} / ${m.auctionTarget?.count ?? m.roster.length}`),
    el('p', { class: 'muted' }, m.auctionTarget ? 'The auction starts when every bot has connected.' : 'Start the auction when the teams are ready.'),
    el('div', { class: 'row' }, [
      el('button', { class: 'primary', disabled: joined === 0, onclick: guard(startAuction) }, 'Start auction'),
      el('button', { onclick: guard(async () => { if (confirm('Cancel this game and stop its bots?')) await cancelGame(); }) }, 'Cancel game')])];
}

function bidsTable(round, limit = 8) {
  if (!round.bids.length) return el('p', { class: 'muted' }, 'No bids yet.');
  const t0 = Math.min(...round.bids.map(b => b.at));
  return el('table', { class: 'bids' }, el('tbody', {}, round.bids.slice(0, limit).map((b, i) => el('tr', { class: i === 0 ? 'lead' : '' }, [
    el('td', {}, teamChip(b.team)), el('td', { class: 'num strong' }, fmt.n(b.amount)),
    el('td', { class: 'num muted' }, `+${((b.at - t0) / 1000).toFixed(1)} s`)]))));
}

/** Teams with a free slot and a live bot that have not bid in this round. */
function waitingLine(r) {
  const m = state.match, won = wonAtAuction(m), bidders = new Set(r.bids.map(b => b.team));
  const teams = (m.roster.length ? m.roster.map(t => t.name) : (m.game?.participatingTeams ?? []).map(t => t.name));
  const waiting = teams.filter(t => !bidders.has(t) && (won.get(t) ?? []).length < maxStores() && botState(botOf(t)).cls !== 'bad');
  const full = teams.filter(t => (won.get(t) ?? []).length >= maxStores()).length;
  if (!waiting.length) return null;
  return el('div', { class: 'waiting small' }, [el('span', { class: 'muted' }, `Waiting (${waiting.length})${full ? ` · ${full} full` : ''}: `),
    ...waiting.map(t => el('span', { class: 'wchip', title: t }, teamChip(t)))]);
}

function auction() {
  const m = state.match, rounds = [...m.rounds.values()].sort((a, b) => a.roundId - b.roundId);
  const open = rounds.filter(r => r.status === 'OPEN'), closed = rounds.filter(r => r.status === 'CLOSED');
  const last = closed[closed.length - 1], paused = m.clock?.paused;
  const sold = closed.filter(r => r.winner).length;
  return [el('h2', {}, `Auction · ${sold} of ${m.stores.size} stores sold`),
    ...open.map(r => el('div', { class: 'round-card' }, [
      el('div', { class: 'round-head' }, [el('span', { class: 'round-store' }, placeName(r.storeName)),
        paused ? el('span', { class: 'pill auction' }, 'Paused') : el('span', { class: 'countdown', 'data-ends': r.endsAt }, '')]),
      el('div', { class: 'muted small' }, `Shelf ${fmt.n(m.stores.get(r.storeName)?.shelfCapacity)} units · serves `
        + ((m.stores.get(r.storeName)?.zones ?? []).map(placeName).join(', ') || '—')),
      bidsTable(r), waitingLine(r)])),
    open.length ? null : el('p', { class: 'muted' }, 'Next round opening…'),
    last ? el('div', { class: 'round-card closed' }, [
      el('div', { class: 'round-head' }, [el('span', {}, ['Last: ', el('b', {}, placeName(last.storeName))]),
        last.winner ? el('span', {}, [teamChip(last.winner), ` ${fmt.n(last.price)}`]) : el('span', { class: 'muted' }, 'no sale')]),
      bidsTable(last, 5)]) : null];
}

function overview() {
  const cur = current(), owned = [...cur.stores.values()].filter(s => s.owner);
  const empty = owned.filter(s => s.inventory === 0).length;
  const active = cur.contracts.filter(c => c.status === 'ACTIVE').length;
  const lead = [...cur.leaderboard].sort((a, b) => b.score - a.score)[0];
  const kpi = (label, value, cls = '') => el('div', { class: 'kpi ' + cls }, [el('div', { class: 'k-label' }, label), el('div', { class: 'k-value' }, value)]);
  return [el('h2', {}, cur.replay ? `Tick ${cur.tick} (replay)` : 'Game'),
    el('div', { class: 'kpis' }, [
      kpi('Leader', lead ? teamChip(lead.teamName) : '—'),
      kpi('Stores owned', `${owned.length} / ${cur.stores.size}`),
      kpi('Empty shelves', String(empty), empty ? 'warn' : ''),
      kpi('Active contracts', String(active))]),
    el('p', { class: 'muted small' }, 'Click a store on the map or a team in the standings for details.')];
}

function finished(phase) {
  const m = state.match, r = m.results, winner = r?.standings?.find(x => x.rank === 1);
  return [el('h2', {}, m.imported ? 'Imported game' : phase === 'CANCELLED' ? 'Game cancelled' : 'Game over'),
    m.imported ? el('p', { class: 'muted small' }, m.frames.length
      ? 'Use the timeline (or ← / →) to replay it tick by tick.' : 'No per-tick frames in this file: final state only.') : null,
    winner ? el('div', { class: 'winner' }, [teamChip(winner.teamName, { big: true }), botCell(winner.teamName),
      el('div', { class: 'big-num' }, fmt.n(winner.finalScore))]) : null,
    el('div', { class: 'row' }, m.imported ? [
      el('button', { class: 'primary', onclick: guard(exitImport) }, 'Back to live'),
      el('button', { onclick: () => $('btn-import').click() }, 'Import another')] : [
      el('button', { class: 'primary', onclick: () => $('btn-new').click() }, 'New simulation'),
      el('button', { onclick: exportJson }, 'Export JSON')])];
}

function storeDetail(name) {
  const m = state.match, cur = current(), st = cur.stores.get(name) ?? { name };
  const cap = st.shelfCapacity ?? 0, inv = st.inventory, frac = cap && Number.isFinite(inv) ? inv / cap : null;
  const zones = (st.zones ?? []).map(z => m.zones.find(x => x.name === z)).filter(Boolean);
  const contracts = cur.contracts.filter(c => c.storeName === name && c.status === 'ACTIVE').length;
  return [back(), el('h2', {}, placeName(st.name)),
    el('div', { class: 'detail' }, [
      row('Owner', st.owner ? el('a', { href: '#', onclick: e => { e.preventDefault(); select({ team: st.owner }); } }, teamChip(st.owner)) : 'nobody'),
      row('Shelf', `${Number.isFinite(inv) ? fmt.n(inv) + ' / ' : ''}${fmt.n(cap)} units`),
      frac !== null ? el('div', { class: 'bar' }, el('i', { class: frac < 0.15 ? 'low' : frac < 0.5 ? 'mid' : 'ok',
        style: { width: `${Math.min(100, frac * 100)}%` } })) : null,
      st.owner ? row('Rating', fmt.d(st.rating, 2)) : null,
      st.prices?.length ? row('Price', st.prices.map(fmt.n).join(', ')) : null,
      row('Active contracts', String(contracts)),
      row('Serves', zones.map(z => `${placeName(z.name)} (${fmt.n(z.population)})`).join(', ') || '—')])];
}

function teamDetail(team) {
  const cur = current(), lb = cur.leaderboard.find(r => r.teamName === team), bot = botOf(team), st = botState(bot);
  const stores = ownedBy(team), contracts = cur.contracts.filter(c => c.team === team && c.status === 'ACTIVE').length;
  const logBox = el('pre', { class: 'bot-log', hidden: true });
  return [back(), el('h2', {}, teamChip(team, { big: true })),
    el('div', { class: 'detail' }, [
      row('Bot', bot ? [botName(bot), el('span', { class: st.cls }, ` · ${st.text}`)] : '—'),
      lb ? row('Net worth', fmt.n(lb.score)) : null, lb ? row('Cash', fmt.n(lb.balance)) : null,
      lb ? row('Revenue', fmt.n(lb.totalRevenue)) : null, row('Active contracts', String(contracts)),
      ...stores.map(s => row(placeName(s.name), `${fmt.n(s.inventory)} / ${fmt.n(s.shelfCapacity)} · ★ ${fmt.d(s.rating, 1)}`))]),
    bot ? el('button', { class: 'ghost', onclick: guard(async () => {
      logBox.hidden = false; logBox.textContent = (await admin.botLog(bot.teamId)).log || '(empty)'; logBox.scrollTop = 1e9; }) }, 'Show bot output') : null,
    logBox];
}

// ------------------------------------------------------------------ standings (bottom panel)

/** Rows for the current phase: official results, live leaderboard, or the auction / lobby roster. */
export function standingsRows(m) {
  const phase = phaseOf(m);
  const cur = current();
  if (!cur.replay && m.results?.standings?.length && (phase === 'FINISHED' || phase === 'CANCELLED'))
    return m.results.standings.map(r => ({ team: r.teamName, rank: r.rank, worth: r.finalScore, cash: r.balance,
      revenue: r.totalRevenue, stores: r.ownedStores }));
  if (cur.leaderboard.length && (phase === 'PLAYING' || cur.replay)) {
    const prev = new Map(cur.prevLeaderboard.map(r => [r.teamName, r.score]));
    return [...cur.leaderboard].sort((a, b) => b.score - a.score).map((r, i) => ({ team: r.teamName, rank: i + 1, worth: r.score,
      delta: prev.has(r.teamName) ? r.score - prev.get(r.teamName) : null, cash: r.balance, revenue: r.totalRevenue,
      stores: ownedBy(r.teamName).length, stock: ownedBy(r.teamName).reduce((a, s) => a + (s.inventory ?? 0), 0) }));
  }
  const spent = new Map();
  for (const r of m.rounds.values()) if (r.winner) spent.set(r.winner, (spent.get(r.winner) ?? 0) + (r.price ?? 0));
  const teams = m.roster.length ? m.roster : (m.game?.participatingTeams ?? []).map(t => ({ name: t.name }));
  return teams.map(t => ({ team: t.name, connected: t.connected, stores: ownedBy(t.name).length, spent: spent.get(t.name) ?? 0 }))
    .sort((a, b) => b.stores - a.stores || b.spent - a.spent || a.team.localeCompare(b.team)).map((r, i) => ({ ...r, rank: i + 1 }));
}

function standings() {
  const m = state.match, root = $('standings'), focus = state.selection.team;
  const won = wonAtAuction(m);
  const rows = standingsRows(m), money = rows.some(r => r.worth !== undefined), live = rows.some(r => r.delta !== undefined);
  if (!rows.length) return root.replaceChildren(el('p', { class: 'muted pad' }, 'No teams yet.'));
  const cols = [
    ['#', r => String(r.rank), 'rank'],
    ['Team', r => teamChip(r.team)],
    ['Bot', r => botCell(r.team)],
    ...(money ? [
      ['Net worth', r => fmt.n(r.worth), 'num strong'],
      ...(live ? [['Last tick', r => el('span', { class: r.delta > 0 ? 'ok' : r.delta < 0 ? 'bad' : 'muted' }, fmt.signed(r.delta)), 'num']] : []),
      ['Cash', r => fmt.n(r.cash), 'num'],
      ['Revenue', r => fmt.n(r.revenue), 'num'],
      ['Stores', r => String(r.stores), 'num'],
      ...(live ? [['Stock', r => fmt.n(r.stock), 'num'],
        ['Contracts', r => String(current().contracts.filter(c => c.team === r.team && c.status === 'ACTIVE').length), 'num']] : []),
    ] : [
      ['Connection', r => r.connected === undefined ? '—' : r.connected ? el('span', { class: 'ok' }, 'connected') : el('span', { class: 'muted' }, 'waiting')],
      ['Stores won', r => String(r.stores), 'num'],
      ['Spent', r => fmt.n(r.spent), 'num'],
    ]),
    ...(current().replay ? [] : [['Doing now', r => doingCell(m, r.team, won)]]),
    ['Won at auction (price)', r => wonCell(won, r.team)],
  ];
  root.replaceChildren(el('table', { class: 'standings' }, [
    el('thead', {}, el('tr', {}, cols.map(([h, , cls]) => el('th', { class: cls ?? '' }, h)))),
    el('tbody', {}, rows.map(r => el('tr', { class: 'click' + (focus === r.team ? ' sel' : '') + (focus && focus !== r.team ? ' faded' : ''),
      onclick: () => select(focus === r.team ? {} : { team: r.team }) }, cols.map(([, f, cls]) => el('td', { class: cls ?? '' }, f(r)))))),
  ]));
}

// ------------------------------------------------------------------ export

export function buildExport() {
  const m = state.match;
  const dyn = s => ({ owner: s.owner ?? null, rating: s.rating, inventory: s.inventory, prices: s.prices ?? [] });
  return { exportedAt: new Date().toISOString(), gameId: m.gameId,
    configuration: m.game, officialResults: m.results,
    bots: m.bots.map(b => ({ team: b.teamName, bot: b.label, id: b.bot, exitCode: b.exitCode,
      star: botName(b).startsWith('★ '), goat: botName(b).endsWith(' (GOAT)') })),
    observed: { history: m.history, auctionRounds: [...m.rounds.values()], log: m.log },
    // what "Import game" needs to show the map and the timeline again
    replay: { zones: m.zones,
      stores: [...m.stores.values()].map(s => ({ id: s.id, name: s.name, shelfCapacity: s.shelfCapacity, zones: s.zones ?? [] })),
      frames: m.frames.map(f => ({ tick: f.tick, leaderboard: f.leaderboard,
        stores: Object.fromEntries([...f.stores].map(([name, s]) => [name, dyn(s)])) })) } };
}
function exportJson() {
  const url = URL.createObjectURL(new Blob([JSON.stringify(buildExport(), null, 2)], { type: 'application/json' }));
  el('a', { href: url, download: `spice-sim-game-${state.match.gameId}.json` }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Target tick length at this speed, plus the measured one when the server cannot keep up (it is the limit at high speed). */
function tickNote(ms, speed) {
  const show = v => v < 1000 ? `${Math.round(v)} ms` : `${fmt.d(v / 1000, 1)} s`;
  const f = state.match.frames.slice(-11);
  const real = f.length > 5 ? (f[f.length - 1].at - f[0].at) / (f[f.length - 1].tick - f[0].tick) : null;
  const slow = real && real > ms * 1.5;
  return `1 tick every ${show(slow ? real : ms)}` + (slow ? ` (server limit; target ${show(ms)})` : '') + (speed > 4 ? ' · slow bots may miss ticks' : '');
}
