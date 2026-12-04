// Unit tests for the dashboard's pure logic; open /simulator/tests.html. Result also in document.body.dataset.result.
import { redact } from './api.mjs';
import { validate, estimate, expandSeats, PRESETS, MAX_SEATS } from './setup.mjs';
import { computeLayout } from './map.mjs';
import { series } from './charts.mjs';
import { colorOf, symbolOf, PALETTE } from './colors.mjs';
import { state, resetMatch } from './state.mjs';
import { buildExport } from './board.mjs';

const results = [];
function test(name, fn) { try { fn(); results.push([name, null]); } catch (error) { results.push([name, error]); } }
function eq(a, b, msg = '') { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`${msg} expected ${JSON.stringify(b)}, got ${JSON.stringify(a)}`); }
function ok(v, msg = 'expected truthy') { if (!v) throw new Error(msg); }

const cfg = { playingTicks: 100, tickIntervalMs: 1000, auctionRoundDurationSeconds: 2, startingBalance: 100000 };
const CATALOG = ['champion', 'cpp_baseline', 'py_baseline', 'zoo_aggressive', 'zoo_passive', 'zoo_undercut', 'zoo_premium',
  'zoo_go', 'zoo_random', 'go_reference'].map(id => ({ id }));

test('validate accepts a normal setup', () => eq(validate(cfg, ['champion', 'zoo_go']), []));
test('validate enforces GameInitRequest limits and 1..20 bots', () => {
  const e = validate({ ...cfg, tickIntervalMs: 100, playingTicks: 0, startingBalance: 2e7 }, []);
  ok(e.some(x => x.includes('Tick length')), 'tick'); ok(e.some(x => x.includes('Game length')), 'ticks');
  ok(e.some(x => x.includes('Starting cash')), 'cash'); ok(e.some(x => x.includes('at least one bot')), 'bots');
  ok(validate(cfg, Array(MAX_SEATS + 1).fill('zoo_go')).some(x => x.includes('At most')), 'max seats');
});
test('presets fit the 20 competition seats; final day is exactly 20', () => {
  for (const [name, counts] of Object.entries(PRESETS)) ok(expandSeats(counts, CATALOG).length <= MAX_SEATS, name);
  eq(expandSeats(PRESETS['Final day · 20 bots'], CATALOG).length, 20);
});
test('expandSeats keeps catalog order, one bot id per seat', () =>
  eq(expandSeats({ zoo_go: 2, champion: 1 }, CATALOG), ['champion', 'zoo_go', 'zoo_go']));
test('estimate: playing = ticks × interval / speed, auction ≤ one round per store', () => {
  const e = estimate(cfg, 40, 2); eq(e.playingS, 50); eq(e.auctionS, 80); eq(e.totalS, 130);
  eq(estimate(cfg, null).auctionS, null);
});
test('redact hides keys and secrets at any depth', () =>
  eq(redact({ apiKey: 'k', nested: [{ 'X-Admin-Secret': 's', ok: 1 }] }), { apiKey: '<redacted>', nested: [{ 'X-Admin-Secret': '<redacted>', ok: 1 }] }));
test('series skips ticks where a metric was not observed (no invented points)', () => {
  const hist = [{ tick: 1, teams: { A: { score: 1 } } }, { tick: 2, teams: {} }, { tick: 3, teams: { A: { score: 3 } } }];
  eq(series(hist, 'A', 'score'), [[1, 1], [3, 3]]); eq(series(hist, 'A', 'revenue'), []);
});
test('20 teams get 20 distinct colors and their own Greek letter', () => {
  const names = ['Alpha', 'Beta', 'Gamma', 'Delta', 'Epsilon', 'Zeta', 'Eta', 'Theta', 'Iota', 'Kappa', 'Lambda', 'Mu', 'Nu', 'Xi',
    'Omicron', 'Pi', 'Rho', 'Sigma', 'Tau', 'Upsilon'].map(n => 'Team ' + n);
  eq(new Set(names.map(colorOf)).size, 20); eq(new Set(names.map(symbolOf)).size, 20); eq(PALETTE.length, 20);
  eq(symbolOf('Team Alpha'), 'α');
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
  const L = computeLayout(zones, stores, { geographic: true });
  const by = Object.fromEntries(L.stores.map(s => [s.name, s]));
  ok(by.west.x < by.east.x, 'west is left of east'); eq(overlaps(L), []);
});
test('export carries no credentials and separates official from observed data', () => {
  resetMatch(); state.match.bots = [{ teamName: 'Team Alpha', label: 'Champion' }];
  const out = JSON.stringify(buildExport());
  ok(!/api-?key|secret/i.test(out), 'no credentials'); ok(out.includes('officialResults') && out.includes('observed'));
});

const failed = results.filter(([, e]) => e);
document.getElementById('summary').textContent = `${results.length - failed.length} / ${results.length} passed`;
document.getElementById('summary').className = failed.length ? 'fail' : 'pass';
document.getElementById('out').replaceChildren(...results.map(([n, e]) => {
  const d = document.createElement('div'); d.className = e ? 'fail' : 'pass';
  d.textContent = (e ? '✗ ' : '✓ ') + n + (e ? ' — ' + e.message : ''); return d;
}));
document.body.dataset.result = failed.length ? 'fail' : 'pass';
