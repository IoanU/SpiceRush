// Final results (official, from /admin/game/{id}/results) + observed history, exports and saved-run comparison.
import { state, subscribe, displayName } from './state.mjs';
import { symbolOf } from './colors.mjs';
import { el, fmt, toast } from './dom.mjs';

const RUNS_KEY = 'spice-sim.runs';   // completed-run summaries only; no credentials
let root;
export function mountResults(container) { root = container; subscribe('results', render); subscribe('match', render); render(); }

export function buildExport() {
  const m = state.match;
  return { exportedAt: new Date().toISOString(), gameId: m.gameId,
    configuration: m.game,                                   // official game status/settings
    officialResults: m.results,                              // official server results
    observed: { note: 'client-side observations: one sample per tick seen by this dashboard', history: m.history,
      auctions: [...m.auctions.values()], ownershipChanges: m.ownershipChanges } };
}
export function historyCsv(history) {
  const lines = ['tick,team,score,balance,revenue,rank,stores,avgRating,inventory,shelfUtil'];
  for (const h of history) for (const [team, v] of Object.entries(h.teams))
    lines.push([h.tick, JSON.stringify(team), v.score, v.balance, v.revenue, v.rank, v.stores,
      v.avgRating ?? '', v.inventory ?? '', v.shelfUtil ?? ''].join(','));
  return lines.join('\n');
}
function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  el('a', { href: url, download: name }).click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function runs() { try { return JSON.parse(localStorage.getItem(RUNS_KEY) || '[]'); } catch { return []; } }
function saveRun() {
  const m = state.match; if (!m.results) return;
  const all = runs().filter(r => r.gameId !== m.gameId);
  all.push({ gameId: m.gameId, name: m.game?.gameName, savedAt: Date.now(), config: m.game, standings: m.results.standings,
    history: m.history.filter((_, i) => m.history.length < 600 || i % Math.ceil(m.history.length / 600) === 0) });
  try { localStorage.setItem(RUNS_KEY, JSON.stringify(all.slice(-20))); toast('Run saved in this browser'); } catch { toast('Browser storage full or unavailable'); }
  render();
}

function render() {
  const m = state.match, r = m.results, saved = runs();
  const standings = r?.standings ?? [];
  const cls = new Map(m.leaderboard.map(x => [x.teamName, x.classificationStatus]));
  root.replaceChildren(...[
    m.phase !== 'FINISHED' && !r ? el('p', { class: 'muted' }, 'Results appear when the game is FINISHED.') : null,
    r ? el('p', { class: 'note' }, 'Official server results (net worth = cash + inventory value + contract refund value).') : null,
    r ? el('table', {}, [el('thead', {}, el('tr', {}, ['#', 'Team', 'Net worth', 'Cash', 'Revenue', 'Stores', 'Class'].map(h => el('th', {}, h)))),
      el('tbody', {}, standings.map(s => el('tr', {}, [el('td', {}, s.rank), el('td', {}, `${symbolOf(s.teamName)} ${displayName(s.teamName)}`),
        el('td', { class: 'num' }, fmt.n(s.finalScore)), el('td', { class: 'num' }, fmt.n(s.balance)),
        el('td', { class: 'num' }, fmt.n(s.totalRevenue)), el('td', { class: 'num' }, s.ownedStores),
        el('td', {}, cls.get(s.teamName) ?? '—')])))]) : null,
    r?.stores ? el('details', {}, [el('summary', {}, `Store ownership (${r.stores.length})`),
      el('ul', {}, r.stores.map(s => el('li', {}, `${s.storeName}: ${s.ownerTeamName ?? 'unowned'} · rating ${fmt.d(s.rating)}`)))]) : null,
    el('div', { class: 'row' }, [
      el('button', { disabled: !m.gameId, onclick: () => download(`spice-sim-game-${m.gameId}.json`, JSON.stringify(buildExport(), null, 2), 'application/json') }, 'Export JSON'),
      el('button', { disabled: !m.history.length, onclick: () => download(`spice-sim-game-${m.gameId}-history.csv`, historyCsv(m.history), 'text/csv') }, 'Export history CSV'),
      el('button', { disabled: !r, onclick: saveRun }, 'Save run locally')]),
    el('h3', {}, `Saved runs (${saved.length})`),
    saved.length ? compare(saved) : el('p', { class: 'muted' }, 'Save finished runs to compare them here.'),
  ].filter(Boolean));
}

function compare(saved) {
  const teams = [...new Set(saved.flatMap(s => s.standings.map(x => x.teamName)))].sort();
  return el('div', { class: 'scroll' }, [el('table', {}, [
    el('thead', {}, el('tr', {}, ['Team', ...saved.map(s => `#${s.gameId}`)].map(h => el('th', {}, h)))),
    el('tbody', {}, teams.map(t => el('tr', {}, [el('td', {}, displayName(t)),
      ...saved.map(s => el('td', { class: 'num' }, fmt.n(s.standings.find(x => x.teamName === t)?.finalScore)))]))),
  ]), el('button', { onclick: () => { localStorage.removeItem(RUNS_KEY); render(); } }, 'Clear saved runs')]);
}
