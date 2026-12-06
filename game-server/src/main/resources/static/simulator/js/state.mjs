// Dashboard state. Views render from here; only the controller mutates `state.match`.
// The whole game is kept (the export carries it; a 500-tick, 20-team game logs ~20-40k entries). The cap only
// guards very long games against unbounded memory.
const MAX_LOG = 500_000;

export function emptyMatch() {
  return {
    gameId: null, game: null, phase: null, tick: 0,
    star: null,             // catalog id of the model under test (★), set by New simulation
    roster: [],             // lobby teams of this game: name, connected
    leaderboard: [],        // latest tick leaderboard (official)
    prevLeaderboard: [],    // the one before, for per-tick deltas
    stores: new Map(),      // name -> {id, name, owner, rating, shelfCapacity, inventory, prices, zones}
    zones: [],              // [{id, name, population, stores:[names]}]
    contracts: [],          // all contracts of all teams (local snapshot)
    rounds: new Map(),      // roundId -> {roundId, storeName, status, endsAt, winner, price, outcome, bids:[{team, amount, at}]}
    history: [],            // [{tick, teams:{name:{score, balance, revenue}}}] as observed by this browser
    activity: new Map(),    // team -> last own action {tick, phase, kind, text} (the 'Doing now' column)
    log: [],                // [{id, tick, kind, team, text}]
    results: null,          // official final results
    mapData: null,          // geometry when the map has coordinates
    bots: [],               // bots started by the server: teamName, label, alive, exitCode
    clock: null,            // {paused, speed, pendingSteps}
    progress: null,         // setup progress text
    auctionTarget: null,    // bots the auction auto-start waits for
    frames: [],             // one recorded frame per observed playing tick (timeline)
    view: null,             // index into frames while rewound; null = live
    imported: false,        // a game loaded from a file (Import game): the live server never touches it
  };
}

/** What the views show: a recorded frame while the timeline is rewound, otherwise the live state. */
export function current() {
  const m = state.match, f = m.view === null ? null : m.frames[m.view];
  if (f) return { replay: true, tick: f.tick, stores: f.stores, leaderboard: f.leaderboard, prevLeaderboard: f.prevLeaderboard,
    contracts: f.contracts, logId: f.logId };
  return { replay: false, tick: m.tick, stores: m.stores, leaderboard: m.leaderboard, prevLeaderboard: m.prevLeaderboard,
    contracts: m.contracts, logId: Infinity };
}

/** Frame of the current tick: copies of what changes per tick (stores, leaderboard, active contracts, log position). */
export function snapshotFrame(m) {
  return { tick: m.tick, at: Date.now(), logId: m.log.length ? m.log[m.log.length - 1].id : 0,
    stores: new Map([...m.stores].map(([k, v]) => [k, { ...v }])),
    leaderboard: m.leaderboard.map(r => ({ ...r })), prevLeaderboard: m.prevLeaderboard.map(r => ({ ...r })),
    contracts: m.contracts.filter(c => c.status === 'ACTIVE') };
}

export const state = { match: emptyMatch(), selection: {} };

const subscribers = new Map();
export function subscribe(topic, fn) {
  if (!subscribers.has(topic)) subscribers.set(topic, new Set());
  subscribers.get(topic).add(fn);
}
let pending = new Set(), scheduled = false;
/** Notifications are coalesced into one animation frame. */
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
  state.selection = {};
  notify('match', 'map', 'standings', 'charts', 'auction', 'log', 'select', 'view');
}

let logSeq = 0;
export function addLog(kind, text, team = null) {
  const log = state.match.log;
  log.push({ id: ++logSeq, tick: state.match.tick, phase: state.match.phase, kind, team, text });
  if (team && ['auction', 'contract', 'price'].includes(kind))
    state.match.activity.set(team, { tick: state.match.tick, phase: state.match.phase, kind, text });
  if (log.length > MAX_LOG) log.splice(0, log.length - MAX_LOG);
  notify('log');
}

/** Generated maps prefix every zone/store with the map name ("final20-s1 Store 18"); show "Store 18". */
export function placeName(name) {
  const prefix = state.match.game?.mapName ? state.match.game.mapName + ' ' : null;
  return prefix && name?.startsWith(prefix) ? name.slice(prefix.length) : name;
}
