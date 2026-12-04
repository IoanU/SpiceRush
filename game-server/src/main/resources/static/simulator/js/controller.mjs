// Lifecycle + live data: the only module that mutates state.match.
import { admin, adminHeaders } from './api.mjs';
import { state, notify, logEvent, resetMatch } from './state.mjs';
import { connectWithHeaders } from '/player/js/sse.mjs';

let stopStream = null, lobbyTimer = null, botTimer = null, refreshing = false, refreshQueued = false;
const seen = new Set();          // dedupe keys of SSE events (reconnects replay the snapshot)
const AUTO_START_TIMEOUT_MS = 60_000;

export async function attach() {
  // Pick up whatever game is active (a page reload must not lose a running match).
  const games = [...await admin.games().catch(() => [])].sort((a, b) => (b.gameId ?? b.id) - (a.gameId ?? a.id));  // newest first
  const active = games.find(g => ['CREATED', 'AUCTION', 'PLAYING'].includes(g.status))
    ?? games.find(g => ['FINISHED', 'CANCELLED'].includes(g.status));
  if (active) await follow(active.gameId ?? active.id, { quietReset: true });
  else { const s = await admin.state().catch(() => null); if (s) { state.match.phase = s.phase; notify('match'); } }
  await refreshClockAndBots();
  startStream();
  startBotWatch();
}

export async function follow(gameId, { quietReset = false } = {}) {
  if (!quietReset || state.match.gameId !== gameId) resetMatch();
  seen.clear();
  state.match.gameId = gameId;
  await refreshGame();
  await refreshState();
  await loadMap();
  if (state.match.game?.status === 'FINISHED') await loadResults();
  startLobbyWatch();
}

// ---------------------------------------------------------------- one-click simulation

const step = text => { state.match.progress = text; notify('match'); };

/**
 * Full lifecycle from the dashboard: seats → game (draft → published lobby) → bots started → auction
 * auto-starts once every bot joined. `seats` is a list of bot type ids, one per team.
 */
export async function runSimulation({ config, seats, startPaused, speed }) {
  const current = state.match.game?.status;
  if (state.match.gameId && ['CREATED', 'AUCTION', 'PLAYING'].includes(current)) {
    step('Cancelling the previous game…');
    await admin.cancel(state.match.gameId).catch(() => {});
  }
  step('Stopping previous bots…');
  await admin.stopBots().catch(() => {});
  step(`Preparing ${seats.length} teams…`);
  const teams = await admin.seats(seats.length);
  step('Creating the game…');
  const { gameId } = await admin.init({ ...config, participatingTeamIds: teams.map(t => t.id) });
  await admin.publish(gameId);
  await admin.clock({ paused: !!startPaused, speed: speed ?? 1 });
  resetMatch();
  await follow(gameId);
  startStream(true);
  step(`Starting ${seats.length} bots…`);
  state.match.bots = await admin.launch(teams.map((t, i) => ({ teamId: t.id, bot: seats[i] })));
  state.match.auctionTarget = { count: seats.length, deadline: Date.now() + AUTO_START_TIMEOUT_MS };
  step(`Waiting for bots to connect (0/${seats.length})…`);
  logEvent({ kind: 'phase', name: `game ${gameId} started with ${seats.length} bots` });
  return gameId;
}

export async function startAuction() {
  state.match.auctionTarget = null;
  state.match.progress = null;
  await admin.startAuction(state.match.gameId);
  await refreshGame(); await refreshState();
}
export async function cancelGame() {
  await admin.cancel(state.match.gameId);
  state.match.auctionTarget = null; state.match.progress = null;
  await admin.stopBots().catch(() => {});
  await refreshGame(); await refreshClockAndBots();
}

// ---------------------------------------------------------------- clock (playing phase pacing)

export async function setClock(body) {
  state.match.clock = await admin.clock(body);
  notify('match');
}

// ---------------------------------------------------------------- data refresh

export async function refreshGame() {
  if (!state.match.gameId) return;
  state.match.game = await admin.gameStatus(state.match.gameId);
  notify('match', 'roster');
}

async function refreshClockAndBots() {
  const [clock, bots] = await Promise.all([admin.clock().catch(() => null), admin.bots().catch(() => null)]);
  if (clock) state.match.clock = clock;
  if (bots) state.match.bots = bots;
  notify('match', 'roster');
}
function startBotWatch() {
  clearInterval(botTimer);
  botTimer = setInterval(() => { if (state.match.bots.length || state.match.phase === 'PLAYING') void refreshClockAndBots(); }, 3000);
}

async function loadMap() {
  const m = await admin.map().catch(() => null);
  if (m?.data?.stores?.length) { state.match.mapData = m.data; state.match.mapSource = 'server'; }
  else {   // the Default map has no archive; its geometry ships with the player console
    try {
      const get = p => fetch(p, { cache: 'no-store' }).then(r => { if (!r.ok) throw new Error(p); return r.json(); });
      const [zones, stores] = await Promise.all(['zones-geo', 'stores-geo'].map(n => get(`/player/assets/${n}.json`)));
      const names = new Set(stores.map(s => s.name));
      // Use it only when it really is this game's map (every store name matches); else a schematic layout.
      const ours = [...state.match.stores.keys()];
      if (ours.length && ours.every(n => names.has(n))) { state.match.mapData = { zones, stores }; state.match.mapSource = 'geo'; }
      else { state.match.mapData = null; state.match.mapSource = 'schematic'; }
    } catch { state.match.mapData = null; state.match.mapSource = 'schematic'; }
  }
  notify('map');
}

/** One REST refresh: public state (owners, ratings, prices) + the local-only snapshot (inventory, contracts). */
export async function refreshState() {
  if (refreshing) { refreshQueued = true; return; }
  refreshing = true;
  try {
    const s = await admin.state();
    const m = state.match;
    if (s.phase && s.phase !== m.phase) phaseChange(s.phase);
    m.tick = Math.max(m.tick, s.tick ?? 0);
    m.displayNames = s.teamDisplayNames ?? m.displayNames;
    for (const st of s.stores ?? []) {
      const prev = m.stores.get(st.name) ?? { name: st.name };
      m.stores.set(st.name, { ...prev, id: st.id, owner: st.owner, rating: st.rating, pricing: st.pricing });
    }
    try {
      const snap = await admin.snapshot();
      for (const st of snap.stores) {
        const prev = m.stores.get(st.name) ?? { name: st.name };
        m.stores.set(st.name, { ...prev, id: st.id, owner: st.owner, rating: st.rating,
          shelfCapacity: st.shelfCapacity, inventory: st.inventory, prices: st.prices });
      }
      if (snap.zones?.length && !m.zones.length) {   // before the first zone-stats event
        m.zones = snap.zones.map(z => ({ id: z.id, name: z.name, population: z.population, stores: z.stores }));
        for (const z of snap.zones) for (const name of z.stores) {
          const st = m.stores.get(name); if (st) st.zones = [...new Set([...(st.zones ?? []), z.name])];
        }
      }
      m.contracts = snap.contracts; m.suppliers = snap.suppliers;
      if (snap.clock) m.clock = snap.clock;
      if (snap.bots) m.bots = snap.bots;
    } catch { /* snapshot is local-profile only */ }
    notify('map', 'leaderboard', 'match');
  } finally {
    refreshing = false;
    if (refreshQueued) { refreshQueued = false; void refreshState(); }
  }
}

function phaseChange(phase) {
  state.match.phase = phase;
  if (phase !== 'LOBBY') { state.match.auctionTarget = null; state.match.progress = null; }
  if (phase === 'FINISHED') void loadResults();
  if (phase !== 'LOBBY') stopLobbyWatch(); else startLobbyWatch();
  notify('match');
}

export async function loadResults() {
  if (!state.match.gameId) return;
  try {
    state.match.results = await admin.results(state.match.gameId);
    await refreshGame();
    notify('results', 'leaderboard');
  } catch (error) { logEvent({ kind: 'error', name: 'results unavailable', detail: String(error) }); }
}

// Lobby readiness has no SSE event: poll /admin/lobby while the lobby is open; auto-start the auction
// once every launched bot has joined (or after a timeout, with whoever made it).
function startLobbyWatch() {
  stopLobbyWatch();
  const poll = async () => {
    try {
      const lobby = await admin.lobby();
      const m = state.match;
      m.roster = participants(lobby.teams);
      if (lobby.phase && lobby.phase !== m.phase && lobby.phase !== 'LOBBY') { await refreshGame(); await refreshState(); }
      const target = m.auctionTarget;
      if (target && m.phase === 'LOBBY') {
        const joined = m.roster.filter(t => t.connected && t.name !== 'Spectator').length;
        m.progress = `Waiting for bots to connect (${joined}/${target.count})…`;
        if (joined >= target.count || (joined > 0 && Date.now() > target.deadline)) {
          m.progress = 'Starting the auction…'; notify('match');
          await startAuction();
        }
      }
      notify('roster', 'leaderboard', 'match');
    } catch { /* next poll retries */ }
  };
  void poll();
  lobbyTimer = setInterval(poll, 1500);
}
function stopLobbyWatch() {
  clearInterval(lobbyTimer); lobbyTimer = null;
  void admin.lobby().then(l => { state.match.roster = participants(l.teams); notify('roster'); }).catch(() => {});
}

/** Lobby lists every team on the server; keep the ones playing this game. */
function participants(teams = []) {
  const names = new Set((state.match.game?.participatingTeams ?? []).map(t => t.name));
  return teams.filter(t => t.name !== 'Spectator' && (!names.size || names.has(t.name)));
}

function startStream(restart = false) {
  if (stopStream && !restart) return;
  stopStream?.();
  stopStream = connectWithHeaders(adminHeaders(), onEvent, status => {
    state.match.connection = status;
    if (status === 'connected' && state.match.gameId) void refreshState();   // resync after (re)connect
    notify('match');
  });
}

function onEvent({ type, data }) {
  if (!data || !state.match.gameId) return;   // nothing to show until a game is followed
  const key = type + JSON.stringify(data);
  if (seen.has(key)) return;                           // duplicate frames after reconnect
  seen.add(key); if (seen.size > 5000) seen.clear();
  if (type === 'tick') onTick(data);
  else if (type === 'auction') onAuction(data);
  else if (type === 'zone-stats') onZoneStats(data);
}

function onTick(ev) {
  const m = state.match;
  if (ev.phase && ev.phase !== m.phase) phaseChange(ev.phase);
  m.tick = ev.tick;
  m.leaderboard = ev.leaderboard ?? [];
  if (m.phase === 'PLAYING' || m.phase === 'FINISHED') void refreshState().then(() => recordHistory(ev));
  else void refreshState();
  notify('match', 'leaderboard');
}

function recordHistory(ev) {
  const m = state.match;
  if (m.history.length && m.history[m.history.length - 1].tick >= ev.tick) return; // never rewrite observed ticks
  const ranked = [...ev.leaderboard].sort((a, b) => b.score - a.score);
  const teams = {};
  ranked.forEach((row, i) => {
    const own = [...m.stores.values()].filter(s => s.owner === row.teamName);
    const inv = own.every(s => Number.isFinite(s.inventory)) ? own.reduce((a, s) => a + s.inventory, 0) : null;
    teams[row.teamName] = { score: row.score, balance: row.balance, revenue: row.totalRevenue, rank: i + 1,
      stores: own.length, inventory: inv };
  });
  m.history.push({ tick: ev.tick, teams });
  notify('charts');
}

function onAuction(ev) {
  const m = state.match;
  if (m.phase !== 'AUCTION' && ev.status === 'OPEN') phaseChange('AUCTION');
  const round = m.auctions.get(ev.roundId) ?? { roundId: ev.roundId, bids: [], openedAt: Date.now() };
  Object.assign(round, { storeName: ev.storeName, shelfCapacity: ev.shelfCapacity, status: ev.status,
    high: ev.currentHighBid, leader: ev.currentLeader, endsAt: ev.endsAtEpochMs, zoneNames: ev.zoneNames,
    outcome: ev.winOutcome ?? round.outcome });
  m.auctions.set(ev.roundId, round);
  // The stream only carries open rounds, so a round is over once a later round opened after its end time.
  const ended = ev.status === 'CLOSED' ? [round] : [];
  if (ev.status === 'OPEN') for (const r of m.auctions.values())
    if (r.status === 'OPEN' && r.roundId < ev.roundId && r.endsAt <= Date.now() + 250) { r.status = 'CLOSED'; ended.push(r); }
  if (ended.length) {
    void refreshState().then(() => {   // the actual owner can differ from the highest bidder (FALLBACK)
      for (const r of ended) r.winner = m.stores.get(r.storeName)?.owner ?? null;
      notify('auction', 'map');
    });
  }
  notify('auction', 'map');
}

function onZoneStats(ev) {
  const m = state.match;
  m.zones = ev.zones.map(z => ({ id: z.zoneId, name: z.zoneName, population: z.population,
    stores: z.stores.map(s => s.storeName) }));
  for (const z of ev.zones) for (const s of z.stores) {
    const prev = m.stores.get(s.storeName) ?? { name: s.storeName };
    m.stores.set(s.storeName, { ...prev, id: s.storeId, owner: s.ownerTeam, rating: s.rating,
      zones: [...new Set([...(prev.zones ?? []), z.zoneName])] });
  }
  notify('map');
}
