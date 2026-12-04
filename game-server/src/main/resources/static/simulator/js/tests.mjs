// Unit tests for pure dashboard logic; open /simulator/tests.html. Result also in document.body.dataset.result.
import { redact } from './api.mjs';
import { validate, estimate } from './setup.mjs';
import { historyCsv, buildExport } from './results.mjs';
import { matches } from './events.mjs';
import { series } from './charts.mjs';
import { launchCommand } from './roster.mjs';
import { state, logEvent, resetMatch } from './state.mjs';

const results = [];
function test(name, fn) {
  try { fn(); results.push([name, null]); } catch (error) { results.push([name, error]); }
}
function eq(a, b, msg = '') { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`${msg} expected ${JSON.stringify(b)}, got ${JSON.stringify(a)}`); }
function ok(v, msg = 'expected truthy') { if (!v) throw new Error(msg); }

const good = { name: 'g', startingBalance: 100000, playingTicks: 50, tickIntervalMs: 500, auctionRoundDurationSeconds: 2,
  auctionStrategy: 'SEQUENTIAL', participatingTeamIds: [1, 2] };

test('validate accepts a minimal valid configuration', () => eq(validate(good), []));
test('validate enforces GameInitRequest limits', () => {
  const errors = validate({ ...good, tickIntervalMs: 100, playingTicks: 0, startingBalance: 20_000_000 });
  ok(errors.some(e => e.includes('Tick interval')), 'tick interval'); ok(errors.some(e => e.includes('Playing ticks')), 'ticks');
  ok(errors.some(e => e.includes('Starting balance')), 'balance');
});
test('validate requires a name and at least one team', () => {
  const errors = validate({ ...good, name: null, participatingTeamIds: [] });
  ok(errors.includes('name is required')); ok(errors.includes('select at least one team'));
});
test('estimate: playing = ticks x interval, auction <= one round per store', () => {
  const e = estimate(good, 40);
  eq(e.playingS, 25); eq(e.auctionS, 100); eq(e.totalS, 125);
  eq(estimate(good, null).auctionS, null, 'unknown store count');
});
test('redact hides keys and secrets at any depth', () => {
  eq(redact({ apiKey: 'k', nested: [{ 'X-Admin-Secret': 's', ok: 1 }], name: 'n' }),
     { apiKey: '<redacted>', nested: [{ 'X-Admin-Secret': '<redacted>', ok: 1 }], name: 'n' });
});
test('history CSV has one row per observed team-tick, blanks for unavailable metrics', () => {
  const csv = historyCsv([{ tick: 1, teams: { 'Team A': { score: 10, balance: 5, revenue: 2, rank: 1, stores: 1, avgRating: null, inventory: null, shelfUtil: null } } }]);
  eq(csv.split('\n'), ['tick,team,score,balance,revenue,rank,stores,avgRating,inventory,shelfUtil', '1,"Team A",10,5,2,1,1,,,']);
});
test('series skips ticks where a metric was not observed (no fabricated points)', () => {
  const hist = [{ tick: 1, teams: { A: { score: 1 } } }, { tick: 2, teams: {} }, { tick: 3, teams: { A: { score: 3, inventory: null } } }];
  eq(series(hist, 'A', 'score'), [[1, 1], [3, 3]]); eq(series(hist, 'A', 'inventory'), []);
});
test('event filter matches kind, team, store and payload text', () => {
  const ev = { kind: 'sse', name: 'auction', team: 'Team Beta', store: 'Gold Post', tick: 4, detail: { roundId: 77 } };
  ok(matches(ev, '', '')); ok(matches(ev, 'sse', 'beta')); ok(matches(ev, '', 'gold')); ok(matches(ev, '', '77'));
  ok(!matches(ev, 'http', '')); ok(!matches(ev, '', 'gamma'));
});
test('event log is bounded and ids keep increasing', () => {
  state.events.length = 0;
  for (let i = 0; i < 2100; i++) logEvent({ kind: 'http', name: 'x' + i });
  eq(state.events.length, 2000); ok(state.events.at(-1).id - state.events[0].id === 1999, 'contiguous ids');
  state.events.length = 0;
});
test('export carries no credentials and separates official from observed data', () => {
  resetMatch();
  const out = JSON.stringify(buildExport());
  ok(!/api-?key|secret/i.test(out), 'no credentials'); ok(out.includes('officialResults') && out.includes('observed'));
});
test('launch commands use structured arguments for the Go and Python bots', () => {
  ok(launchCommand('go', 'K').endsWith('go run ./cmd/bot --server ' + location.origin + ' --api-key K'));
  ok(launchCommand('py', 'K').includes('python -m spicebot --server'));
});

const failed = results.filter(([, e]) => e);
document.getElementById('summary').textContent = `${results.length - failed.length} / ${results.length} passed`;
document.getElementById('summary').className = failed.length ? 'fail' : 'pass';
document.getElementById('out').replaceChildren(...results.map(([n, e]) => {
  const d = document.createElement('div'); d.className = e ? 'fail' : 'pass';
  d.textContent = (e ? '✗ ' : '✓ ') + n + (e ? ' — ' + e.message : ''); return d;
}));
document.body.dataset.result = failed.length ? 'fail' : 'pass';
