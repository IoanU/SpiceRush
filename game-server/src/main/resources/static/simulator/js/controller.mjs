// Lifecycle + live data: the only module that mutates state.match. It also writes the game log
// by comparing consecutive server snapshots (bids, sales, contracts, prices, stock, bot crashes).
import { admin, adminHeaders } from './api.mjs';
import { state, notify, resetMatch, addLog, placeName, snapshotFrame } from './state.mjs';
import { botName } from './labels.mjs';
import { shortName } from './colors.mjs';
import { fmt } from './dom.mjs';
import { connectWithHeaders } from '/player/js/sse.mjs';

const AUTO_START_TIMEOUT_MS = 60_000;
let stopStream = null, pollTimer = null, refreshing = false, refreshQueued = false, logging = false;
const seen = new Set();   // SSE frames already handled (a reconnect replays the snapshot)

export async function attach() {
  await followLatest();
  startStream();
  startPolling();
}

async function followLatest() {
  const games = [...await admin.games().catch(() => [])].sort((a, b) => b.gameId - a.gameId);   // newest first
  const game = games.find(g => ['CREATED', 'AUCTION', 'PLAYING'].includes(g.status)) ?? games[0];
  if (game) await follow(game.gameId);
  else resetMatch();
}

// ---------------------------------------------------------------- imported games (Import game)

/**
 * Show a game from a file: a dashboard export (Export JSON) or a sim game written by bots/learn/replay.py.
 * The file's "replay" section (zones, stores, one frame per tick) drives the map and the timeline; without it the
 * standings, rounds, chart and log are still shown. Live polling and the event stream leave it alone.
 */
export function importGame(data) {
  if (!data?.configuration || !data?.observed) throw new Error('Not a game file (no configuration / observed data)');
  resetMatch();
  const m = state.match, rep = data.replay ?? {};
  m.imported = true;
  m.gameId = data.gameId ?? data.configuration.gameId ?? 'imported';
  m.game = { ...data.configuration, status: data.configuration.status ?? 'FINISHED' };
  m.phase = 'FINISHED';
  m.results = data.officialResults ?? null;
  m.bots = (data.bots ?? []).map(b => ({ teamName: b.team, label: b.bot, bot: b.id, star: b.star, goat: b.goat, alive: false,
    exitCode: b.exitCode ?? 0 }));
  m.history = data.observed.history ?? [];
  m.log = data.observed.log ?? [];
  for (const r of data.observed.auctionRounds ?? []) m.rounds.set(r.roundId, r);
  m.zones = rep.zones ?? [];
  const finalStores = new Map((m.results?.stores ?? []).map(s => [s.storeName, s]));
  for (const s of rep.stores ?? [...finalStores.values()].map(f => ({ name: f.storeName, id: f.storeId }))) {
    const f = finalStores.get(s.name);
    m.stores.set(s.name, { ...s, owner: f?.ownerTeamName ?? null, rating: f?.rating,
      inventory: Array.isArray(f?.inventory) ? f.inventory.reduce((a, x) => a + (x.quantity ?? x ?? 0), 0) : f?.inventory,
      prices: (f?.prices ?? []).map(p => (typeof p === 'object' ? p.price : p)) });
  }
  const logUpTo = tick => { let id = 0; for (const e of m.log) if (e.tick <= tick) id = e.id; return id; };
  let prev = [];
  for (const f of rep.frames ?? []) {
    const stores = new Map([...m.stores].map(([name, s]) => [name, { ...s, ...(f.stores?.[name] ?? {}) }]));
    m.frames.push({ tick: f.tick, at: 0, logId: logUpTo(f.tick), stores, leaderboard: f.leaderboard ?? [],
      prevLeaderboard: prev, contracts: [] });
    prev = f.leaderboard ?? [];
  }
  const last = m.frames[m.frames.length - 1];
  m.tick = last?.tick ?? m.game.playingTicks ?? 0;
  if (last) { m.stores = new Map(last.stores); m.leaderboard = last.leaderboard; m.prevLeaderboard = last.prevLeaderboard; }
  notify('match', 'standings', 'map', 'charts', 'auction', 'log', 'select', 'view');
}

/** Leave an imported game and follow the server's newest game again. */
export async function exitImport() {
  await followLatest();
  notify('match', 'standings', 'map', 'charts', 'auction', 'log', 'select', 'view');
}

async function follow(gameId) {
  resetMatch();
  seen.clear();
  logging = false;
  state.match.gameId = gameId;
  await refreshGame();
  await refreshState();
  await loadMap();
  if (['FINISHED', 'CANCELLED'].includes(state.match.game?.status)) await loadResults();
  logging = true;   // only changes from here on are logged
}

// ---------------------------------------------------------------- one-click simulation

const progress = text => { state.match.progress = text; notify('match'); };

/** Seats → game (draft → published lobby) → bots started → auction starts once every bot joined. */
export async function runSimulation({ config, seats, startPaused, speed, star = null }) {
  if (state.match.gameId && ['CREATED', 'AUCTION', 'PLAYING'].includes(state.match.game?.status)) {
    progress('Cancelling the previous game…');
    await admin.cancel(state.match.gameId).catch(() => {});
  }
  progress('Stopping previous bots…');
  await admin.stopBots().catch(() => {});
  progress(`Preparing ${seats.length} teams…`);
  const teams = await admin.seats(seats.length);
  progress('Creating the game…');
  const { gameId } = await admin.init({ ...config, participatingTeamIds: teams.map(t => t.id) });
  await admin.publish(gameId);
  await admin.clock({ paused: false, speed, pauseAtPlay: !!startPaused });
  await follow(gameId);
  state.match.star = star;  // the model under test (★)
  startStream(true);
  progress(`Starting ${seats.length} bots…`);
  state.match.bots = await admin.launch(teams.map((t, i) => ({ teamId: t.id, bot: seats[i] })));
  state.match.auctionTarget = { count: seats.length, deadline: Date.now() + AUTO_START_TIMEOUT_MS };
  addLog('phase', `Game created: ${seats.length} bots on ${state.match.game?.mapName ?? 'the map'}`);
}

export async function startAuction() {
  state.match.auctionTarget = null;
  state.match.progress = null;
  await admin.startAuction(state.match.gameId);
  await refreshGame();
  await refreshState();
}

export async function cancelGame() {
  await admin.cancel(state.match.gameId);
  state.match.auctionTarget = null;
  state.match.progress = null;
  await admin.stopBots().catch(() => {});
  addLog('phase', 'Game cancelled');
  await refreshGame();
  await refreshState();
}

export async function setClock(body) {
  const before = state.match.clock;
  state.match.clock = await admin.clock(body);
  if (body.paused === true && !before?.paused) addLog('phase', 'Paused');
  if (body.paused === false && before?.paused) addLog('phase', 'Resumed');
  if (body.speed !== undefined && body.speed !== before?.speed) addLog('phase', `Speed ${body.speed}×`);
  notify('match');
}

// ---------------------------------------------------------------- polling (lobby readiness, auction bids, bots)

function startPolling() {
  clearInterval(pollTimer);
  let n = 0;
  pollTimer = setInterval(async () => {
    const m = state.match;
    n++;
    if (m.imported) return;
    try {
      if (m.phase === 'LOBBY') await pollLobby();
      else if (m.phase === 'AUCTION') await refreshState();                                   // bids are not streamed
      else if (m.phase === 'PLAYING' && (m.clock?.paused || n % 4 === 0)) await refreshState(); // ticks drive the rest
    } catch { /* the next poll retries */ }
  }, 700);
}

async function pollLobby() {
  const m = state.match;
  const lobby = await admin.lobby();
  const names = new Set((m.game?.participatingTeams ?? []).map(t => t.name));
  m.roster = (lobby.teams ?? []).filter(t => names.has(t.name));
  if (lobby.phase !== 'LOBBY') { await refreshGame(); await refreshState(); return; }
  await refreshState();
  const target = m.auctionTarget;
  if (target) {
    const joined = m.roster.filter(t => t.connected).length;
    m.progress = `Waiting for bots to connect (${joined}/${target.count})…`;
    if (joined >= target.count || (joined > 0 && Date.now() > target.deadline)) {
      m.progress = 'Starting the auction…';
      await startAuction();
    }
  }
  notify('match', 'standings');
}

// ---------------------------------------------------------------- refresh + change log

async function refreshGame() {
  if (!state.match.gameId || state.match.imported) return;
  state.match.game = await admin.gameStatus(state.match.gameId);
  notify('match', 'standings');
}

async function loadMap() {
  const m = await admin.map().catch(() => null);
  if (m?.data?.stores?.length) { state.match.mapData = m.data; notify('map'); return; }
  // The Default map ships its geometry with the player console; use it only if every store name matches.
  try {
    const get = p => fetch(p, { cache: 'no-store' }).then(r => { if (!r.ok) throw new Error(p); return r.json(); });
    const [zones, stores] = await Promise.all([get('/player/assets/zones-geo.json'), get('/player/assets/stores-geo.json')]);
    const names = new Set(stores.map(s => s.name)), ours = [...state.match.stores.keys()];
    state.match.mapData = ours.length && ours.every(n => names.has(n)) ? { zones, stores } : null;
  } catch { state.match.mapData = null; }
  notify('map');
}

async function refreshState() {
  if (!state.match.gameId || state.match.imported) return;
  if (refreshing) { refreshQueued = true; return; }
  refreshing = true;
  try {
    const [pub, snap] = await Promise.all([admin.state(), admin.snapshot()]);
    const m = state.match;
    if (pub.phase && pub.phase !== m.phase) phaseChange(pub.phase);
    m.tick = Math.max(m.tick, pub.tick ?? 0);
    applyStores(snap.stores);
    if (snap.zones?.length) {
      m.zones = snap.zones;
      for (const z of snap.zones) for (const name of z.stores) {
        const st = m.stores.get(name); if (st) st.zones = [...new Set([...(st.zones ?? []), z.name])];
      }
    }
    applyContracts(snap.contracts);
    applyRounds(snap.auctionRounds ?? []);
    applyBots(snap.bots ?? []);
    m.clock = snap.clock ?? m.clock;
    notify('map', 'standings', 'match', 'auction');
  } finally {
    refreshing = false;
    if (refreshQueued) { refreshQueued = false; void refreshState(); }
  }
}

function applyStores(rows) {
  const m = state.match;
  for (const s of rows) {
    const prev = m.stores.get(s.name);
    if (logging && prev && s.owner && prev.owner === s.owner) {
      const before = prev.prices?.[0], now = s.prices?.[0];
      if (before !== undefined && now !== undefined && before !== now)
        addLog('price', `${placeName(s.name)} price ${before} → ${now}`, s.owner);
      if (prev.inventory > 0 && s.inventory === 0) addLog('alert', `${placeName(s.name)} ran out of stock`, s.owner);
    }
    m.stores.set(s.name, { ...prev, ...s });
  }
}

function applyContracts(rows) {
  const m = state.match;
  const before = new Map(m.contracts.map(c => [c.id, c.status]));
  if (logging) for (const c of rows) {
    const was = before.get(c.id), store = placeName(c.storeName);
    if (was === undefined)
      addLog('contract', `orders ${fmt.n(c.quantityPerTick)}/tick × ${c.durationTicks} ticks at ${c.offeredPrice} for ${store} (${placeName(c.supplierName)})`, c.team);
    else if (was !== c.status && c.status === 'CANCELLED') addLog('contract', `cancels the ${placeName(c.supplierName)} contract for ${store}`, c.team);
  }
  m.contracts = rows;
}

function applyRounds(rows) {
  const m = state.match;
  for (const r of rows) {
    const prev = m.rounds.get(r.roundId);
    if (logging) {
      const store = placeName(r.storeName), shelf = m.stores.get(r.storeName)?.shelfCapacity;
      if (!prev && r.status === 'OPEN') addLog('auction', `${store} is up for auction${shelf ? ` (shelf ${fmt.n(shelf)})` : ''}`);
      const old = new Set((prev?.bids ?? []).map(b => `${b.team}|${b.amount}|${b.at}`));
      for (const b of [...r.bids].sort((a, c) => a.at - c.at))
        if (!old.has(`${b.team}|${b.amount}|${b.at}`)) addLog('auction', `bids ${fmt.n(b.amount)} for ${store}`, b.team);
      if (r.status === 'CLOSED' && prev?.status !== 'CLOSED') {
        const bidders = new Set(r.bids.map(b => b.team)).size;
        addLog('auction', r.winner ? `${store} sold to ${shortName(r.winner)} for ${fmt.n(r.price)} (${bidders} bidder${bidders === 1 ? '' : 's'})`
          : `${store}: no sale`, r.winner);
      }
    }
    m.rounds.set(r.roundId, r);
  }
}

function applyBots(rows) {
  const m = state.match;
  const before = new Map(m.bots.map(b => [b.teamName, b]));
  if (logging) for (const b of rows) {
    const was = before.get(b.teamName);
    if (was?.alive && !b.alive && b.exitCode !== 0) addLog('alert', `${botName(b)} bot crashed (exit ${b.exitCode})`, b.teamName);
  }
  m.bots = rows;
}

const PHASE_TEXT = { AUCTION: 'Auction started', PLAYING: 'Auction over, playing starts' };
function phaseChange(phase) {
  const m = state.match;
  m.phase = phase;
  if (phase !== 'LOBBY') { m.auctionTarget = null; m.progress = null; }
  if (logging && PHASE_TEXT[phase]) addLog('phase', PHASE_TEXT[phase]);
  if (phase === 'FINISHED') void loadResults();
  notify('match');
}

async function loadResults() {
  const m = state.match;
  try {
    m.results = await admin.results(m.gameId);
    await refreshGame();
    const winner = m.results?.standings?.find(s => s.rank === 1);
    if (logging && winner) addLog('phase', `Game over: ${shortName(winner.teamName)} wins with ${fmt.n(winner.finalScore)}`, winner.teamName);
    notify('standings', 'match');
  } catch { /* results appear once the server archived them */ }
}

// ---------------------------------------------------------------- live stream

function startStream(restart = false) {
  if (stopStream && !restart) return;
  stopStream?.();
  stopStream = connectWithHeaders(adminHeaders(), onEvent, status => {
    if (status === 'connected') void refreshState();
  });
}

function onEvent({ type, data }) {
  if (!data || !state.match.gameId || state.match.imported) return;
  const key = type + JSON.stringify(data);
  if (seen.has(key)) return;
  seen.add(key); if (seen.size > 5000) seen.clear();
  if (type === 'tick') onTick(data);
  else if (type === 'auction' || type === 'zone-stats') void refreshState();
}

function onTick(ev) {
  const m = state.match;
  if (ev.phase && ev.phase !== m.phase) phaseChange(ev.phase);
  m.tick = ev.tick;
  m.prevLeaderboard = m.leaderboard;
  m.leaderboard = ev.leaderboard ?? [];
  void refreshState().then(() => { if (m.phase === 'PLAYING' || m.phase === 'FINISHED') { recordTick(ev); recordFrame(); } });
  notify('match', 'standings');
}

function recordTick(ev) {
  const m = state.match;
  if (m.history.length && m.history[m.history.length - 1].tick >= ev.tick) return;   // never rewrite observed ticks
  const teams = {};
  for (const row of ev.leaderboard) teams[row.teamName] = { score: row.score, balance: row.balance, revenue: row.totalRevenue };
  const prev = m.history[m.history.length - 1]?.teams;
  m.history.push({ tick: ev.tick, teams });
  notify('charts');
  if (!prev) return;   // first observed tick: no per-tick change to report
  const sales = Object.entries(teams).map(([t, v]) => [t, v.revenue - (prev[t]?.revenue ?? 0)]).filter(([, d]) => d > 0)
    .sort((a, b) => b[1] - a[1]);
  if (sales.length) addLog('sales', `Sales: ${sales.slice(0, 6).map(([t, d]) => `${shortName(t)} ${fmt.n(d)}`).join(' · ')}`
    + (sales.length > 6 ? ` · ${sales.length - 6} more` : ''));
  const lead = [...ev.leaderboard].sort((a, b) => b.score - a.score)[0]?.teamName;
  const prevLead = Object.entries(prev).sort((a, b) => b[1].score - a[1].score)[0]?.[0];
  if (lead && prevLead && lead !== prevLead) addLog('sales', 'takes the lead', lead);
}

/** One timeline frame per observed playing tick (the server cannot rewind; the dashboard replays what it saw). */
function recordFrame() {
  const m = state.match, last = m.frames[m.frames.length - 1];
  if (last && last.tick >= m.tick) return;
  m.frames.push(snapshotFrame(m));
  notify('view');
}
