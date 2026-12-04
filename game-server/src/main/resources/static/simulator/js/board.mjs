// Top bar (game, progress, pause/step/speed), standings and the context card next to the map.
import { admin } from './api.mjs';
import { state, subscribe, notify, placeName } from './state.mjs';
import { colorOf, symbolOf, shortName } from './colors.mjs';
import { setClock, startAuction, cancelGame } from './controller.mjs';
import { el, fmt, toast } from './dom.mjs';

const $ = id => document.getElementById(id);
const SPEEDS = [0.25, 0.5, 1, 2, 4];
const guard = fn => async (...a) => { try { await fn(...a); } catch (error) { toast(error.message); } };

export function mountBoard() {
  subscribe('match', top); subscribe('match', side); subscribe('roster', side); subscribe('auction', side);
  subscribe('select', side); subscribe('results', side); subscribe('leaderboard', side);
  subscribe('match', standings); subscribe('leaderboard', standings); subscribe('roster', standings);
  subscribe('select', standings); subscribe('results', standings); subscribe('map', standings);
  setInterval(() => document.querySelectorAll('[data-ends]').forEach(n => {
    n.textContent = Math.max(0, (Number(n.dataset.ends) - Date.now()) / 1000).toFixed(1) + ' s'; }), 200);
}

// ------------------------------------------------------------------ helpers

function botOf(team) { return state.match.bots.find(b => b.teamName === team) ?? null; }
/** running / done (clean exit, normal after the game) / crashed (non-zero exit while the game needed it). */
function botState(bot) {
  if (bot.alive) return { text: 'running', cls: 'ok' };
  if (bot.exitCode === 0) return { text: 'done', cls: '' };
  return { text: `crashed (exit ${bot.exitCode})`, cls: 'bad' };
}
function teamChip(team, { big = false } = {}) {
  return el('span', { class: 'team' + (big ? ' big' : '') }, [
    el('span', { class: 'chip', style: { background: colorOf(team) } }, symbolOf(team)),
    el('span', { class: 'tname' }, shortName(team))]);
}
function select(sel) { state.selection = sel; notify('select'); }
function ownedBy(team) { return [...state.match.stores.values()].filter(s => s.owner === team); }
const PHASE_LABEL = { LOBBY: 'Waiting for bots', AUCTION: 'Auction', PLAYING: 'Playing', FINISHED: 'Finished' };

// ------------------------------------------------------------------ top bar

function top() {
  const m = state.match, g = m.game, phase = !m.gameId ? null : m.game?.status === 'CANCELLED' ? 'CANCELLED' : m.phase;
  $('game-name').textContent = g?.gameName ?? g?.name ?? 'No simulation';
  const pill = $('phase'); pill.textContent = PHASE_LABEL[phase] ?? (phase ? phase.toLowerCase() : '—'); pill.className = 'pill ' + (phase ?? '').toLowerCase(); pill.hidden = !phase;

  const total = g?.playingTicks ?? 0, tick = phase === 'PLAYING' || phase === 'FINISHED' ? m.tick : 0;
  $('tick').textContent = total ? `Tick ${fmt.n(Math.min(tick, total))} / ${fmt.n(total)}` : '';
  $('tick-bar').style.width = total ? `${Math.min(100, 100 * tick / total)}%` : '0%';

  const c = m.clock ?? { paused: false, speed: 1 }, playing = phase === 'PLAYING';
  const live = ['LOBBY', 'AUCTION', 'PLAYING'].includes(phase);   // pacing can be preset before play starts
  const ctl = $('clock');
  const pauseLabel = c.paused ? '▶ Resume' : '⏸ Pause';
  ctl.replaceChildren(
    el('button', { class: c.paused && live ? 'primary' : '', disabled: !live, onclick: guard(() => setClock({ paused: !c.paused })),
      title: 'Pause or resume the playing phase' }, pauseLabel),
    el('button', { disabled: !c.paused || !playing, onclick: guard(() => setClock({ step: 1 })), title: 'Advance exactly one tick (while paused)' }, 'Step +1'),
    el('button', { disabled: !c.paused || !playing, onclick: guard(() => setClock({ step: 10 })), title: 'Advance ten ticks (while paused)' }, '+10'),
    el('div', { class: 'seg', title: 'Playing speed (1× = the game\'s tick length)' }, SPEEDS.map(v =>
      el('button', { class: Math.abs(v - c.speed) < 1e-9 ? 'on' : '', disabled: !live, onclick: guard(() => setClock({ speed: v })) }, `${v}×`))),
  );
  const tickMs = g?.tickIntervalMs;
  $('clock-note').textContent = !live ? '' : phase !== 'PLAYING' ? (c.paused ? 'Will start paused' : `Speed ${c.speed}× once playing`) : c.paused ? 'Paused' + (c.pendingSteps ? ` · ${c.pendingSteps} step(s) queued` : '')
    : tickMs ? `1 tick every ${fmt.d(tickMs / 1000 / c.speed, tickMs / c.speed < 1000 ? 2 : 1)} s` : '';
  $('banner').textContent = m.progress ?? '';
  $('banner').hidden = !m.progress;
}

// ------------------------------------------------------------------ context card

function side() {
  const m = state.match, root = $('side-card');
  const put = (...nodes) => root.replaceChildren(...nodes.flat().filter(n => n !== null && n !== undefined && n !== false));
  const phase = m.game?.status === 'CANCELLED' ? 'CANCELLED' : m.phase;
  if (!m.gameId) return put(el('h2', {}, 'Start here'),
    el('p', {}, 'Choose bots, a map and a speed, then watch the game here.'),
    el('button', { class: 'primary big', onclick: () => $('btn-new').click() }, '+ New simulation'));
  if (state.selection.store) return put(...storeDetail(state.selection.store));
  if (state.selection.team) return put(...teamDetail(state.selection.team));
  if (phase === 'LOBBY') return put(...lobby());
  if (phase === 'AUCTION') return put(...auction());
  if (phase === 'FINISHED' || phase === 'CANCELLED') return put(...finished(phase));
  put(...overview());
}

function lobby() {
  const m = state.match, roster = m.roster.filter(t => t.name !== 'Spectator');
  const joined = roster.filter(t => t.connected).length;
  return [el('h2', {}, 'Waiting for bots'),
    el('p', { class: 'big-num' }, `${joined} / ${m.auctionTarget?.count ?? roster.length}`),
    el('p', { class: 'muted' }, m.auctionTarget ? 'The auction starts automatically when every bot has connected.' : 'Start the auction when the teams are ready.'),
    el('div', { class: 'row' }, [
      el('button', { class: 'primary', disabled: joined === 0, onclick: guard(startAuction) }, 'Start auction now'),
      el('button', { onclick: guard(async () => { if (confirm('Cancel this game and stop its bots?')) await cancelGame(); }) }, 'Cancel game')])];
}

function auction() {
  const m = state.match, rounds = [...m.auctions.values()];
  const open = rounds.filter(r => r.status === 'OPEN'), closed = rounds.filter(r => r.status !== 'OPEN').sort((a, b) => b.roundId - a.roundId);
  const total = m.stores.size;
  const sold = [...m.stores.values()].filter(s => s.owner).length;
  return [el("h2", {}, `Auction · ${sold} of ${total} stores sold`),
    ...open.map(r => el('div', { class: 'auction-card' }, [
      el('div', { class: 'a-store' }, placeName(r.storeName)),
      el('div', { class: 'muted' }, `Shelf ${fmt.n(r.shelfCapacity)} units · serves ${(r.zoneNames ?? []).map(placeName).join(', ') || '—'}`),
      el('div', { class: 'a-bid' }, [el('span', { class: 'big-num' }, fmt.n(r.high)),
        r.leader ? el('span', {}, [' leading: ', teamChip(r.leader)]) : el('span', { class: 'muted' }, ' no bids yet')]),
      el('div', { class: 'muted' }, ['Closes in ', el('b', { 'data-ends': r.endsAt }, '…')]),
    ])),
    open.length ? null : el('p', { class: 'muted' }, 'Next round opening…'),
    el('h3', {}, 'Sold so far'),
    closed.length ? el('table', { class: 'compact' }, el('tbody', {}, closed.slice(0, 12).map(r => el('tr', {}, [
      el('td', {}, placeName(r.storeName)), el('td', { class: 'num' }, fmt.n(r.high)),
      el('td', {}, r.winner === undefined ? '…' : r.winner ? teamChip(r.winner) : el('span', { class: 'muted' }, 'unsold'))]))))
      : el('p', { class: 'muted' }, 'Nothing yet.')];
}

function overview() {
  const m = state.match, owned = [...m.stores.values()].filter(s => s.owner);
  const empty = owned.filter(s => s.inventory === 0).length;
  const active = m.contracts.filter(c => c.status === 'ACTIVE').length;
  const lead = [...m.leaderboard].sort((a, b) => b.score - a.score)[0];
  return [el('h2', {}, 'Game overview'),
    el('div', { class: 'kpis' }, [
      kpi('Leader', lead ? teamChip(lead.teamName) : '—'),
      kpi('Stores owned', `${owned.length} / ${m.stores.size}`),
      kpi('Empty shelves', String(empty), empty ? 'warn' : ''),
      kpi('Active contracts', String(active)),
    ]),
    el('p', { class: 'muted' }, 'Click a store on the map or a team in the standings for details.')];
}
function kpi(label, value, cls = '') { return el('div', { class: 'kpi ' + cls }, [el('div', { class: 'k-label' }, label), el('div', { class: 'k-value' }, value)]); }

function finished(phase) {
  const r = state.match.results, rows = r?.standings ?? [];
  const winner = rows.find(x => x.rank === 1);
  return [el('h2', {}, phase === 'CANCELLED' ? 'Game cancelled' : 'Game finished'),
    winner ? el('div', { class: 'winner' }, ['🏆 ', teamChip(winner.teamName, { big: true }),
      el('span', { class: 'muted' }, ` ${botOf(winner.teamName)?.label ?? ''}`), el('div', { class: 'big-num' }, fmt.n(winner.finalScore))]) : null,
    el('p', { class: 'muted' }, r?.resultsAvailable === false ? 'The server has no final results for this game.' : 'Final standings are the official server results.'),
    el('div', { class: 'row' }, [
      el('button', { class: 'primary', onclick: () => $('btn-new').click() }, '+ New simulation'),
      el('button', { onclick: exportJson }, 'Export JSON')])];
}

function storeDetail(name) {
  const m = state.match, st = m.stores.get(name) ?? { name };
  const cap = st.shelfCapacity ?? 0, inv = st.inventory, frac = cap && Number.isFinite(inv) ? inv / cap : null;
  const zones = (st.zones ?? []).map(z => m.zones.find(x => x.name === z)).filter(Boolean);
  const contracts = m.contracts.filter(c => c.storeName === name && c.status === 'ACTIVE');
  return [back(), el('h2', {}, placeName(st.name)),
    el('div', { class: 'detail' }, [
      row('Owner', st.owner ? el('a', { href: '#', onclick: e => { e.preventDefault(); select({ team: st.owner }); } }, teamChip(st.owner)) : 'nobody yet'),
      row('Shelf', `${Number.isFinite(inv) ? fmt.n(inv) + ' / ' : ''}${fmt.n(cap)} units`),
      frac !== null ? el('div', { class: 'bar' }, el('i', { style: { width: `${Math.min(100, frac * 100)}%` }, class: frac < 0.15 ? 'low' : frac < 0.5 ? 'mid' : 'ok' })) : null,
      st.owner ? row('Rating', fmt.d(st.rating, 2)) : null,
      st.prices?.length ? row('Price', st.prices.map(fmt.n).join(', ')) : null,
      row('Active contracts', String(contracts.length)),
      row('Serves', zones.map(z => `${placeName(z.name)} (${fmt.n(z.population)})`).join(', ') || '—'),
    ])];
}

function teamDetail(team) {
  const m = state.match, lb = m.leaderboard.find(r => r.teamName === team), bot = botOf(team);
  const stores = ownedBy(team), contracts = m.contracts.filter(c => c.team === team && c.status === 'ACTIVE');
  const logBox = el('pre', { class: 'log', hidden: true });
  return [back(), el('h2', {}, teamChip(team, { big: true })),
    el('div', { class: 'detail' }, [
      row('Bot', bot ? [bot.label, el('span', { class: botState(bot).cls }, ` · ${botState(bot).text}`)] : '—'),
      lb ? row('Net worth', fmt.n(lb.score)) : null, lb ? row('Cash', fmt.n(lb.balance)) : null,
      lb ? row('Revenue', fmt.n(lb.totalRevenue)) : null, row('Active contracts', String(contracts.length)),
    ]),
    el('h3', {}, `Stores (${stores.length})`),
    stores.length ? el('table', { class: 'compact' }, el('tbody', {}, stores.map(s => el('tr', { class: 'click', onclick: () => select({ store: s.name }) }, [
      el('td', {}, placeName(s.name)), el('td', { class: 'num' }, `${fmt.n(s.inventory)} / ${fmt.n(s.shelfCapacity)}`), el('td', { class: 'num' }, `★ ${fmt.d(s.rating, 1)}`)]))))
      : el('p', { class: 'muted' }, 'No stores.'),
    bot ? el('button', { onclick: guard(async () => { logBox.hidden = false; logBox.textContent = (await admin.botLog(bot.teamId)).log || '(empty)'; logBox.scrollTop = 1e9; }) }, 'Show bot log') : null,
    logBox];
}
function back() { return el('button', { class: 'ghost back', onclick: () => select({}) }, '← Back'); }
function row(label, value) { return el('div', { class: 'drow' }, [el('span', { class: 'muted' }, label), el('span', {}, value)]); }

// ------------------------------------------------------------------ standings

function standings() {
  const m = state.match, root = $('standings');
  const phase = m.phase, focus = state.selection.team;
  let rows;
  if (m.results?.standings?.length && (phase === 'FINISHED' || m.game?.status === 'CANCELLED'))
    rows = m.results.standings.map(r => ({ team: r.teamName, rank: r.rank, worth: r.finalScore, cash: r.balance, stores: r.ownedStores }));
  else if (m.leaderboard.length && phase === 'PLAYING')
    rows = [...m.leaderboard].sort((a, b) => b.score - a.score).map((r, i) => ({ team: r.teamName, rank: i + 1, worth: r.score, cash: r.balance, stores: ownedBy(r.teamName).length }));
  else
    rows = m.roster.filter(t => t.name !== 'Spectator').map(t => ({ team: t.name, connected: t.connected, stores: ownedBy(t.name).length }))
      .sort((a, b) => b.stores - a.stores || a.team.localeCompare(b.team)).map((r, i) => ({ ...r, rank: i + 1 }));
  const money = rows.some(r => r.worth !== undefined);
  $('standings-title').textContent = money ? 'Standings' : 'Teams';
  if (!rows.length) return root.replaceChildren(el('p', { class: 'muted pad' }, 'No teams yet.'));
  root.replaceChildren(el('table', { class: 'board' }, [
    el('thead', {}, el('tr', {}, [el('th', {}, '#'), el('th', {}, 'Team'), ...(money
      ? [el('th', { class: 'num' }, 'Net worth'), el('th', { class: 'num cash' }, 'Cash')] : [el('th', {}, 'Status')]),
      el('th', { class: 'num', title: 'Stores owned' }, 'Stores')])),
    el('tbody', {}, rows.map(r => {
      const bot = botOf(r.team);
      return el('tr', { class: 'click' + (focus === r.team ? ' sel' : '') + (focus && focus !== r.team ? ' faded' : ''),
        onclick: () => select(focus === r.team ? {} : { team: r.team }) }, [
        el('td', { class: 'rank' }, String(r.rank)),
        el('td', {}, [teamChip(r.team), el('div', { class: 'bot ' + (bot ? botState(bot).cls : '') },          bot ? bot.label + (bot.alive ? '' : ` · ${botState(bot).text}`) : '')]),
        ...(money ? [el('td', { class: 'num strong' }, fmt.n(r.worth)), el('td', { class: 'num cash' }, fmt.n(r.cash))]
          : [el('td', {}, r.connected ? el('span', { class: 'ok' }, '● connected') : el('span', { class: 'muted' }, '○ waiting'))]),
        el('td', { class: 'num' }, String(r.stores ?? 0)),
      ]);
    })),
  ]));
}

// ------------------------------------------------------------------ export

export function buildExport() {
  const m = state.match;
  return { exportedAt: new Date().toISOString(), gameId: m.gameId,
    configuration: m.game,                     // official game status/settings
    officialResults: m.results,                // official server results
    bots: m.bots.map(b => ({ team: b.teamName, bot: b.label })),
    observed: { note: 'one sample per tick seen by this dashboard', history: m.history, auctions: [...m.auctions.values()] } };
}
function exportJson() {
  const url = URL.createObjectURL(new Blob([JSON.stringify(buildExport(), null, 2)], { type: 'application/json' }));
  el('a', { href: url, download: `spice-sim-game-${state.match.gameId}.json` }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
