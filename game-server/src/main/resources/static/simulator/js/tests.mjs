// Unit tests for the dashboard's pure logic; open /simulator/tests.html. Result also in document.body.dataset.result.
import { validate, estimate, expandSeats, BOT_PRESETS, GAME_PRESETS, MAX_SEATS } from './setup.mjs';
import { computeLayout } from './map.mjs';
import { series } from './charts.mjs';
import { visibleEntries } from './log.mjs';
import { colorOf, symbolOf, PALETTE } from './colors.mjs';
import { state, resetMatch, addLog, current, snapshotFrame } from './state.mjs';
import { buildExport, standingsRows, botState, doingNow, wonAtAuction } from './board.mjs';
import { importGame } from './controller.mjs';
import { botName, randomField, GOAT_ID } from './labels.mjs';
import { PRESET_STAR, RANDOM_FIELDS } from './setup.mjs';

const results = [];
function test(name, fn) { try { fn(); results.push([name, null]); } catch (error) { results.push([name, error]); } }
function eq(a, b, msg = '') { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`${msg} expected ${JSON.stringify(b)}, got ${JSON.stringify(a)}`); }
function ok(v, msg = 'expected truthy') { if (!v) throw new Error(msg); }

const cfg = { playingTicks: 100, tickIntervalMs: 1000, auctionRoundDurationSeconds: 2, startingBalance: 100000 };
const CATALOG = ['value_bidder_vb12', 'value_bidder_dnq', 'value_bidder_second', 'value_bidder_afford', 'value_bidder_startup',
  'value_bidder_plus_plus', 'champion', 'volume', 'value_bidder', 'champion_matei', 'bid_uniform', 'bid_global', 'bid_top2', 'bid_live3', 'bid_live3_snipe', 'cpp_baseline', 'py_baseline', 'zoo_aggressive', 'zoo_passive', 'zoo_undercut', 'zoo_premium',
  'zoo_go', 'zoo_random', 'go_reference'].map(id => ({ id }));

test('validate accepts a normal setup', () => eq(validate(cfg, ['champion', 'zoo_go']), []));
test('validate enforces GameInitRequest limits and 1..20 bots', () => {
  const e = validate({ ...cfg, tickIntervalMs: 100, playingTicks: 0, startingBalance: 2e7 }, []);
  ok(e.some(x => x.includes('Tick length')), 'tick'); ok(e.some(x => x.includes('Game length')), 'ticks');
  ok(e.some(x => x.includes('Starting cash')), 'cash'); ok(e.some(x => x.includes('at least one bot')), 'bots');
  ok(validate(cfg, Array(MAX_SEATS + 1).fill('zoo_go')).some(x => x.includes('At most')), 'max seats');
});
test('the default bot preset is the 20-team competition field', () => {
  eq(expandSeats(Object.values(BOT_PRESETS)[0], CATALOG).length, 20);
  for (const counts of Object.values(BOT_PRESETS)) ok(expandSeats(counts, CATALOG).length <= MAX_SEATS);
  eq(Object.values(GAME_PRESETS)[0], { playingTicks: 500, tickIntervalMs: 2000, auctionRoundDurationSeconds: 10 });
});
test('botName: (GOAT) after Zoo aggressive, star before the model under test only', () => {
  eq(botName({ bot: 'zoo_aggressive', label: 'Zoo aggressive' }, null), 'Zoo aggressive (GOAT)');
  eq(botName({ bot: 'value_bidder_vb12', label: 'VB-12' }, 'value_bidder_vb12'), '★ VB-12');
  eq(botName({ bot: 'value_bidder_dnq', label: 'VB-11' }, 'value_bidder_vb12'), 'VB-11');
  eq(botName({ label: 'Zoo aggressive' }, null), 'Zoo aggressive (GOAT)');          // imported row without the id
  eq(botName({ label: 'VB-12', star: true, goat: false }, null), '★ VB-12');         // imported flags win
  eq(botName(null), '—');
});
test('presets: every star is in its preset; random field = star x4 + GOAT x4 + 12 others, 20 seats', () => {
  for (const [name, star] of Object.entries(PRESET_STAR)) ok((BOT_PRESETS[name] ?? {})[star] > 0, name);
  const ids = CATALOG.map(b => b.id);
  let seed = 1; const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (const star of Object.values(RANDOM_FIELDS)) {
    const c = randomField(ids, star, { rand });
    eq(c[star], 4); eq(c[GOAT_ID], 4);
    eq(expandSeats(c, CATALOG).length, 20);
  }
  eq(randomField(['a', GOAT_ID], 'a', { rand })[GOAT_ID], 4);   // nothing else available: no crash, fewer seats
});
test('expandSeats keeps catalog order, one bot per seat', () =>
  eq(expandSeats({ zoo_go: 2, champion: 1 }, CATALOG), ['champion', 'zoo_go', 'zoo_go']));
test('estimate divides both phases by the speed', () => {
  const e = estimate(cfg, 40, 2); eq(e.playingS, 50); eq(e.auctionS, 40);
  eq(estimate(cfg, null).auctionS, null);
});
test('series skips ticks where a metric was not observed (no invented points)', () => {
  const hist = [{ tick: 1, teams: { A: { score: 1 } } }, { tick: 2, teams: {} }, { tick: 3, teams: { A: { score: 3 } } }];
  eq(series(hist, 'A', 'score'), [[1, 1], [3, 3]]); eq(series(hist, 'A', 'revenue'), []);
});
test('20 teams get 20 distinct colors and their own Greek letter', () => {
  const names = ['Alpha', 'Beta', 'Gamma', 'Delta', 'Epsilon', 'Zeta', 'Eta', 'Theta', 'Iota', 'Kappa', 'Lambda', 'Mu', 'Nu', 'Xi',
    'Omicron', 'Pi', 'Rho', 'Sigma', 'Tau', 'Upsilon'].map(n => 'Team ' + n);
  eq(new Set(names.map(colorOf)).size, 20); eq(new Set(names.map(symbolOf)).size, 20); eq(PALETTE.length, 20);
});
test('bot state: clean exit is done, any non-zero exit is a crash', () => {
  eq(botState({ alive: true }).text, 'running'); eq(botState({ alive: false, exitCode: 0 }).text, 'done');
  eq(botState({ alive: false, exitCode: -1073741819 }).cls, 'bad');
});
test('log filter keeps phase lines and narrows to one team', () => {
  resetMatch();
  addLog('phase', 'Auction started'); addLog('auction', 'bids 10', 'Team Alpha'); addLog('price', 'p', 'Team Beta');
  eq(visibleEntries(state.match.log, 'auction', null).map(e => e.text), ['Auction started', 'bids 10']);
  eq(visibleEntries(state.match.log, 'all', 'Team Beta').map(e => e.text), ['Auction started', 'p']);
});
test('auction standings rank by stores won, then by money spent', () => {
  resetMatch();
  const m = state.match;
  m.gameId = 1; m.phase = 'AUCTION';
  m.roster = [{ name: 'Team Alpha', connected: true }, { name: 'Team Beta', connected: true }];
  m.stores.set('S1', { name: 'S1', owner: 'Team Beta' });
  m.rounds.set(1, { roundId: 1, winner: 'Team Beta', price: 500, bids: [] });
  const rows = standingsRows(m);
  eq(rows.map(r => [r.team, r.stores, r.spent]), [['Team Beta', 1, 500], ['Team Alpha', 0, 0]]);
});

test('doing now: auction leading / outbid / waiting / full; playing last action / waiting', () => {
  resetMatch();
  const m = state.match;
  m.gameId = 1; m.phase = 'AUCTION'; m.game = { auctionMaxStoresPerTeam: 1 };
  m.roster = ['Team A', 'Team B', 'Team C', 'Team D'].map(name => ({ name, connected: true }));
  m.rounds.set(1, { roundId: 1, storeName: 'S1', status: 'CLOSED', winner: 'Team D', price: 700, bids: [] });
  m.rounds.set(2, { roundId: 2, storeName: 'S2', status: 'OPEN', bids: [{ team: 'Team A', amount: 900, at: 2 }, { team: 'Team B', amount: 500, at: 1 }] });
  const d = t => doingNow(m, t);
  eq([d('Team A').cls, d('Team B').cls, d('Team C').cls, d('Team D').text], ['ok', 'warn', 'muted', 'done · 1/1 stores']);
  ok(d('Team A').text.startsWith('leading S2'), d('Team A').text);
  ok(d('Team B').text.includes('500 < 900'), d('Team B').text);
  eq(wonAtAuction(m).get('Team D'), [{ store: 'S1', price: 700 }]);
  m.phase = 'PLAYING'; m.tick = 10;
  addLog('contract', 'orders 5/tick', 'Team D');
  eq(d('Team D'), { text: 'orders 5/tick', cls: 'ok' });
  m.tick = 20;
  eq(d('Team D').text, 'waiting · last action tick 10');
  eq(d('Team C').text, 'no store · watching');
});

test('timeline frames are copies; rewinding shows the recorded tick, not the live one', () => {
  resetMatch();
  const m = state.match;
  m.tick = 5; m.stores.set('S1', { name: 'S1', owner: 'Team Alpha', inventory: 40 });
  m.leaderboard = [{ teamName: 'Team Alpha', score: 100 }];
  addLog('sales', 'tick 5 sale');
  m.frames.push(snapshotFrame(m));
  m.tick = 6; m.stores.get('S1').inventory = 0; m.leaderboard = [{ teamName: 'Team Alpha', score: 90 }];
  addLog('alert', 'tick 6 stock-out');
  eq(current().replay, false); eq(current().stores.get('S1').inventory, 0);
  m.view = 0;
  const cur = current();
  eq([cur.replay, cur.tick, cur.stores.get('S1').inventory, cur.leaderboard[0].score], [true, 5, 40, 100]);
  ok(m.log.filter(e => e.id <= cur.logId).map(e => e.text).join() === 'tick 5 sale', 'log cut at the frame');
});

function overlaps(L) {
  const bad = [];
  for (let a = 0; a < L.stores.length; a++) for (let b = a + 1; b < L.stores.length; b++) {
    const A = L.stores[a], B = L.stores[b];
    if (Math.abs(A.x - B.x) < (A.size + B.size) / 2 && Math.abs(A.y - B.y) < (A.size + B.size) / 2) bad.push([A.name, B.name]);
  }
  return bad;
}
test('schematic layout: 40 stores / 13 zones, no two stores overlap, all inside the map', () => {
  const zones = Array.from({ length: 13 }, (_, i) => ({ name: 'Z' + i, population: 200 + 37 * i }));
  const stores = Array.from({ length: 40 }, (_, i) => ({ name: 'S' + i, shelfCapacity: 200 + (i * 53) % 300,
    zones: i % 3 ? ['Z' + (i % 13)] : ['Z' + (i % 13), 'Z' + ((i + 1) % 13)] }));
  const L = computeLayout(zones, stores);
  eq(overlaps(L), []); ok(L.stores.every(s => s.x > 0 && s.x < 1000 && s.y > 0 && s.y < 620), 'inside');
});
test('geographic layout keeps relative positions and separates coincident stores', () => {
  const zones = [{ name: 'A', population: 100, center: [0, 0] }, { name: 'B', population: 300, center: [1, 0] }];
  const stores = [{ name: 'west', shelfCapacity: 100, lng: 0, lat: 0, zones: ['A'] }, { name: 'east', shelfCapacity: 300, lng: 1, lat: 0, zones: ['B'] },
    { name: 'twin', shelfCapacity: 100, lng: 1, lat: 0, zones: ['B'] }];
  const by = Object.fromEntries(computeLayout(zones, stores, { geographic: true }).stores.map(s => [s.name, s]));
  ok(by.west.x < by.east.x, 'west is left of east'); eq(overlaps({ stores: Object.values(by) }), []);
});
test('export carries no credentials and separates official from observed data', () => {
  resetMatch(); state.match.bots = [{ teamName: 'Team Alpha', label: 'Champion', exitCode: 0 }];
  const out = JSON.stringify(buildExport());
  ok(!/api-?key|secret/i.test(out), 'no credentials'); ok(out.includes('officialResults') && out.includes('observed'));
});
test('import: a game file becomes a replay (frames, stores, log position), and an export imports back the same', () => {
  const lb = s => [{ teamName: 'Team Alpha', score: s, balance: s, totalRevenue: s }];
  const file = {
    gameId: 'sim-1', configuration: { gameName: 'Sim game 1', playingTicks: 2, status: 'FINISHED' },
    officialResults: { standings: [{ rank: 1, teamName: 'Team Alpha', finalScore: 7 }],
      stores: [{ storeName: 'S1', ownerTeamName: 'Team Alpha', rating: 3.2, inventory: 4, prices: [11] }] },
    bots: [{ team: 'Team Alpha', bot: 'Champion', exitCode: 0 }],
    observed: { history: [{ tick: 1, teams: {} }, { tick: 2, teams: {} }],
      auctionRounds: [{ roundId: 1, storeName: 'S1', status: 'CLOSED', winner: 'Team Alpha', price: 5, bids: [] }],
      log: [{ id: 1, tick: 0, phase: 'AUCTION', kind: 'auction', text: 'sold' }, { id: 2, tick: 1, phase: 'PLAYING', kind: 'price', text: 'p' },
        { id: 3, tick: 2, phase: 'PLAYING', kind: 'price', text: 'q' }] },
    replay: { zones: [{ id: 1, name: 'Z1', population: 100, stores: ['S1'] }], stores: [{ id: 1, name: 'S1', shelfCapacity: 50, zones: ['Z1'] }],
      frames: [{ tick: 1, stores: { S1: { owner: 'Team Alpha', rating: 3.1, inventory: 9, prices: [10] } }, leaderboard: lb(5) },
        { tick: 2, stores: { S1: { owner: 'Team Alpha', rating: 3.2, inventory: 4, prices: [11] } }, leaderboard: lb(7) }] } };
  importGame(file);
  const m = state.match;
  ok(m.imported, 'imported'); eq(m.frames.length, 2); eq(m.frames.map(f => f.logId), [2, 3]);
  eq(m.frames[0].stores.get('S1').rating, 3.1); eq(m.frames[0].stores.get('S1').shelfCapacity, 50);
  eq(current().tick, 2); eq(m.stores.get('S1').inventory, 4); eq(m.rounds.get(1).winner, 'Team Alpha');
  eq(m.frames[1].prevLeaderboard, lb(5));
  const again = JSON.parse(JSON.stringify(buildExport()));
  importGame(again);
  eq(state.match.frames.length, 2); eq(state.match.frames[1].stores.get('S1').prices, [11]); eq(state.match.zones[0].name, 'Z1');
  resetMatch();
});

const failed = results.filter(([, e]) => e);
document.getElementById('summary').textContent = `${results.length - failed.length} / ${results.length} passed`;
document.getElementById('summary').className = failed.length ? 'fail' : 'pass';
document.getElementById('out').replaceChildren(...results.map(([n, e]) => {
  const d = document.createElement('div'); d.className = e ? 'fail' : 'pass';
  d.textContent = (e ? '✗ ' : '✓ ') + n + (e ? ' — ' + e.message : ''); return d;
}));
document.body.dataset.result = failed.length ? 'fail' : 'pass';
