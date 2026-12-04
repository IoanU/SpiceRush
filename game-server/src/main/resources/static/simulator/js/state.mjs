// Central state of the dashboard. Every view renders from here; only the controller mutates it.
// "official" data comes from the server (REST/SSE); "observed" history is what this browser saw per tick.
export const PHASES = ['LOBBY', 'AUCTION', 'PLAYING', 'FINISHED'];
const MAX_EVENTS = 2000;
let eventSeq = 0;

export function emptyMatch() {
  return {
    gameId: null, game: null, phase: null, tick: 0, connection: 'disconnected',
    roster: [],                 // /admin/lobby teams: id, name, displayName, connected, active, stores, classification
    displayNames: {},
    leaderboard: [],            // latest tick event leaderboard (official)
    stores: new Map(),          // name -> {id, name, owner, rating, shelfCapacity, inventory, prices, zones, pricing, financials}
    zones: [],                  // [{id, name, population, stores:[names]}]
    suppliers: [],              // snapshot suppliers (price, capacity, used)
    contracts: [],              // snapshot contracts (all teams; local-only endpoint)
    auctions: new Map(),        // roundId -> {roundId, storeName, shelfCapacity, status, high, leader, endsAt, zoneNames, winner, bids:[]}
    history: [],                // [{tick, teams:{name:{score,balance,revenue,rank,stores,avgRating,inventory,shelfUsed,shelfCapacity}}}]
    ownershipChanges: [],       // [{at, tick, store, from, to}]
    results: null,              // /admin/game/{id}/results (official)
    snapshotAvailable: null,    // false when the local-only snapshot endpoint is missing
    mapData: null, mapSource: null,
    bots: [],                   // bots started by this server (/admin/simulator/bots): teamName, label, alive, exitCode
    clock: null,                // playing-phase pacing: {paused, speed, pendingSteps}
    progress: null,             // launch progress text while a simulation is being set up
    auctionTarget: null,        // seats the auto-start waits for
  };
}

export const state = {
  match: emptyMatch(),
  events: [],                   // bounded inspector log
  selection: { team: null, store: null, zone: null },
  visibleTeams: null,           // Set of team names shown in charts (null = all)
};

const subscribers = new Map();  // topic -> Set(fn)
export function subscribe(topic, fn) {
  if (!subscribers.has(topic)) subscribers.set(topic, new Set());
  subscribers.get(topic).add(fn);
  return () => subscribers.get(topic).delete(fn);
}
let pending = new Set(), scheduled = false;
/** Coalesce notifications into one animation frame so long games stay cheap. */
export function notify(...topics) {
  for (const t of topics) pending.add(t);
  if (scheduled) return;
  scheduled = true;
  requestAnimationFrame(() => {
    const due = pending; pending = new Set(); scheduled = false;
    for (const t of due) for (const fn of subscribers.get(t) ?? []) {
      try { fn(state); } catch (error) { console.error(`view ${t} failed`, error); }
    }
  });
}

export function resetMatch() {
  state.match = emptyMatch();
  state.selection = { team: null, store: null, zone: null };
  notify('match', 'map', 'leaderboard', 'charts', 'auction', 'results', 'roster');
}

export function logEvent(entry) {
  state.events.push({ id: ++eventSeq, at: Date.now(), tick: state.match.tick, ...entry });
  if (state.events.length > MAX_EVENTS) state.events.splice(0, state.events.length - MAX_EVENTS);
  notify('events');
}

export function teamNames() {
  const names = new Set(state.match.roster.map(t => t.name));
  for (const row of state.match.leaderboard) names.add(row.teamName);
  return [...names].filter(n => n && n !== 'Spectator').sort();
}
export function displayName(team) { return state.match.displayNames[team] || team; }
/** Generated maps prefix every zone/store with the map name ("final20-s1 Store 18"); show just "Store 18". */
export function placeName(name) {
  const prefix = state.match.game?.mapName ? state.match.game.mapName + ' ' : null;
  return prefix && name?.startsWith(prefix) ? name.slice(prefix.length) : name;
}
