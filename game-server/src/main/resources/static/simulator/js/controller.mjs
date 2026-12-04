// Lifecycle + live data: the only module that mutates state.match.
import { admin, adminHeaders, onHttp } from './api.mjs';
import { state, notify, logEvent, resetMatch } from './state.mjs';
import { connectWithHeaders } from '/player/js/sse.mjs';

let stopStream = null, lobbyTimer = null, refreshing = false, refreshQueued = false;
const seen = new Set();          // dedupe keys of SSE events (reconnects replay the snapshot)

onHttp(entry => { if (!entry.quiet || entry.status >= 400 || entry.status === 0)
  logEvent({ kind: entry.status >= 400 || entry.status === 0 ? 'error' : 'http', name: `${entry.method} ${entry.path}`,
             detail: entry }); });

export async function attach() {
  // Pick up whatever game is active (a page reload must not lose a running match).
  const s = await admin.state().catch(() => null);
  const games = await admin.games().catch(() => []);
  const active = [...games].reverse().find(g => ['CREATED', 'AUCTION', 'PLAYING'].includes(g.status))
    ?? [...games].reverse().find(g => g.status === 'FINISHED');
  if (active) await follow(active.gameId ?? active.id, { quietReset: true });
  else if (s) { state.match.phase = s.phase; notify('match'); }
  startStream();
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

export async function createAndPublish(body) {
  const { gameId } = await admin.init(body);
  logEvent({ kind: 'phase', name: `game ${gameId} created (draft)` });
  await admin.publish(gameId);
  logEvent({ kind: 'phase', name: `game ${gameId} published → LOBBY` });
  await follow(gameId);
  startStream(true);
  return gameId;
}
export async function startAuction() {
  await admin.startAuction(state.match.gameId);
  logEvent({ kind: 'phase', name: 'auction started' });
  await refreshGame(); await refreshState();
}
export async function cancelGame() {
  await admin.cancel(state.match.gameId);
  logEvent({ kind: 'phase', name: `game ${state.match.gameId} cancelled` });
  await refreshGame();
}
export function prepareNew() { resetMatch(); seen.clear(); startLobbyWatch(); }

export async function refreshGame() {
  if (!state.match.gameId) return;
  state.match.game = await admin.gameStatus(state.match.gameId);
  notify('match', 'roster');
}

async function loadMap() {
  const m = await admin.map().catch(() => null);
  if (m?.data) { state.match.mapData = m.data; state.match.mapSource = 'server'; }
  else {   // the Default map has no archive; its geometry ships with the player console
    try {
      const get = p => fetch(p, { cache: 'no-store' }).then(r => { if (!r.ok) throw new Error(p); return r.json(); });
      const [outline, zones, stores] = await Promise.all(['outline', 'zones-geo', 'stores-geo']
        .map(n => get(`/player/assets/${n}.json`)));
      const names = new Set(stores.map(s => s.name));
      // Use it only when it really is this game's map (every store name matches); else schematic.
      const ours = [...state.match.stores.keys()];
      if (ours.length && ours.every(n => names.has(n))) { state.match.mapData = { outline, zones, stores }; state.match.mapSource = 'default'; }
      else { state.match.mapData = null; state.match.mapSource = 'none'; }
    } catch { state.match.mapData = null; state.match.mapSource = 'none'; }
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
      trackOwner(prev, st.owner);
      m.stores.set(st.name, { ...prev, id: st.id, owner: st.owner, rating: st.rating,
        pricing: st.pricing, financials: st.financials });
    }
    if (m.snapshotAvailable !== false) {
      try {
        const snap = await admin.snapshot();
        m.snapshotAvailable = true;
        for (const st of snap.stores) {
          const prev = m.stores.get(st.name) ?? { name: st.name };
          trackOwner(prev, st.owner);
          m.stores.set(st.name, { ...prev, id: st.id, owner: st.owner, rating: st.rating,
            shelfCapacity: st.shelfCapacity, inventory: st.inventory, prices: st.prices });
        }
        if (snap.zones?.length && !m.zones.length) {   // before the first zone-stats event
          m.zones = snap.zones.map(z => ({ id: z.id, name: z.name, population: z.population, stores: z.stores }));
          for (const z of snap.zones) for (const name of z.stores) {
            const st = m.stores.get(name); if (st) st.zones = [...new Set([...(st.zones ?? []), z.name])];
          }
        }
        trackContracts(m.contracts, snap.contracts);
        m.contracts = snap.contracts; m.suppliers = snap.suppliers;
      } catch (error) {
        if (error.status === 404) m.snapshotAvailable = false;   // server without the local profile
      }
    }
    if (m.snapshotAvailable === false) m.suppliers = await admin.suppliers().catch(() => m.suppliers);
    notify('map', 'market', 'leaderboard');
  } finally {
    refreshing = false;
    if (refreshQueued) { refreshQueued = false; void refreshState(); }
  }
}

function trackOwner(prev, owner) {
  if (prev.owner === undefined || prev.owner === owner) return;
  const change = { at: Date.now(), tick: state.match.tick, store: prev.name, from: prev.owner, to: owner };
  state.match.ownershipChanges.push(change);
  logEvent({ kind: 'ownership', name: `${prev.name}: ${prev.owner ?? 'unowned'} → ${owner ?? 'unowned'}`,
             store: prev.name, team: owner, detail: change });
}
function trackContracts(before, after) {
  const old = new Map(before.map(c => [c.id, c.status]));
  for (const c of after) if (old.get(c.id) !== c.status)
    logEvent({ kind: 'contract', name: `contract ${c.id} ${old.has(c.id) ? old.get(c.id) + ' → ' : ''}${c.status}`,
               team: c.team, store: c.storeName, detail: c });
}

function phaseChange(phase) {
  const from = state.match.phase;
  state.match.phase = phase;
  logEvent({ kind: 'phase', name: `phase ${from ?? '—'} → ${phase}` });
  if (phase === 'FINISHED') void loadResults();
  if (phase !== 'LOBBY') stopLobbyWatch(); else startLobbyWatch();
  notify('match');
}

export async function loadResults() {
  if (!state.match.gameId) return;
  try {
    state.match.results = await admin.results(state.match.gameId);
    await refreshGame();
    notify('results');
  } catch (error) { logEvent({ kind: 'error', name: 'results unavailable', detail: String(error) }); }
}

// Lobby readiness has no SSE event: poll /admin/lobby only while the lobby/auction is open.
function startLobbyWatch() {
  stopLobbyWatch();
  const tick = async () => {
    try {
      const lobby = await admin.lobby();
      state.match.roster = lobby.teams ?? [];
      notify('roster', 'leaderboard');
    } catch { /* surfaced by the HTTP log */ }
  };
  void tick();
  lobbyTimer = setInterval(tick, 2000);
}
function stopLobbyWatch() { clearInterval(lobbyTimer); lobbyTimer = null; void admin.lobby().then(l => {
  state.match.roster = l.teams ?? []; notify('roster'); }).catch(() => {}); }

function startStream(restart = false) {
  if (stopStream && !restart) return;
  stopStream?.();
  stopStream = connectWithHeaders(adminHeaders(), onEvent, status => {
    state.match.connection = status;
    logEvent({ kind: 'connection', name: `stream ${status}` });
    if (status === 'connected') void refreshState();   // resync after (re)connect
    notify('match');
  });
}
export function stopAll() { stopStream?.(); stopStream = null; stopLobbyWatch(); }

function onEvent({ type, data }) {
  if (!data) return;
  const key = type + JSON.stringify(data);
  if (seen.has(key)) return;                           // duplicate frames after reconnect
  seen.add(key); if (seen.size > 5000) seen.clear();
  logEvent({ kind: 'sse', name: type, detail: data, team: data.currentLeader, store: data.storeName });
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
    const ratings = own.map(s => s.rating).filter(Number.isFinite);
    const inv = own.every(s => Number.isFinite(s.inventory)) ? own.reduce((a, s) => a + s.inventory, 0) : null;
    const cap = own.reduce((a, s) => a + (s.shelfCapacity ?? 0), 0);
    teams[row.teamName] = { score: row.score, balance: row.balance, revenue: row.totalRevenue, rank: i + 1,
      stores: own.length, avgRating: ratings.length ? ratings.reduce((a, b) => a + b, 0) / ratings.length : null,
      inventory: inv, shelfUtil: inv != null && cap > 0 ? inv / cap : null };
  });
  m.history.push({ tick: ev.tick, teams });
  notify('charts');
}

function onAuction(ev) {
  const m = state.match;
  if (m.phase !== 'AUCTION' && ev.status === 'OPEN') phaseChange('AUCTION');
  const round = m.auctions.get(ev.roundId) ?? { roundId: ev.roundId, bids: [], openedAt: Date.now() };
  const last = round.bids[round.bids.length - 1];
  if (ev.currentLeader && (!last || last.amount !== ev.currentHighBid || last.team !== ev.currentLeader))
    round.bids.push({ at: Date.now(), amount: ev.currentHighBid, team: ev.currentLeader });
  Object.assign(round, { storeName: ev.storeName, shelfCapacity: ev.shelfCapacity, status: ev.status,
    high: ev.currentHighBid, leader: ev.currentLeader, endsAt: ev.endsAtEpochMs, zoneNames: ev.zoneNames,
    restricted: ev.restricted, outcome: ev.winOutcome ?? round.outcome });
  m.auctions.set(ev.roundId, round);
  if (ev.status === 'CLOSED') {
    logEvent({ kind: 'auction', name: `round ${ev.roundId} closed: ${ev.storeName} (${ev.winOutcome})`, store: ev.storeName });
    void refreshState().then(() => {   // the actual owner can differ from the highest bidder (FALLBACK)
      round.winner = m.stores.get(ev.storeName)?.owner ?? null; notify('auction', 'map');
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
    trackOwner(prev, s.ownerTeam);
    m.stores.set(s.storeName, { ...prev, id: s.storeId, owner: s.ownerTeam, rating: s.rating,
      zones: [...new Set([...(prev.zones ?? []), z.zoneName])] });
  }
  notify('map', 'market');
}
