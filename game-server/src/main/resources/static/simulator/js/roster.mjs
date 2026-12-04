// Team roster: connection/readiness, plus copyable launch commands for the Go reference bot or any custom bot.
// Keys are shown only when the user explicitly issues a new one (server keys are visible once), kept in memory.
import { state, subscribe, displayName } from './state.mjs';
import { colorOf, symbolOf } from './colors.mjs';
import { admin } from './api.mjs';
import { el, copy, toast } from './dom.mjs';

const issued = new Map();   // team id -> key (memory only, cleared on reload)
let root;
export function mountRoster(container) { root = container; subscribe('roster', render); subscribe('match', render); render(); }
export function issuedKey(teamId) { return issued.get(teamId) ?? null; }

function server() { return location.origin; }
export function launchCommand(kind, key) {
  if (kind === 'go') return `cd playbot && go run ./cmd/bot --server ${server()} --api-key ${key}`;
  if (kind === 'go-exe') return `cd playbot && .\\bot.exe --server ${server()} --api-key ${key}`;
  return `cd bots && uv run python -m spicebot --server ${server()} --api-key ${key}`;
}

async function issue(t) {
  if (!confirm(`Issue a new API key for ${t.name}? Its current key stops working (a bot already connected with it must restart).`)) return;
  try { issued.set(t.id, (await admin.resetKey(t.id)).apiKey); render(); toast(`New key issued for ${t.name}`); }
  catch (error) { toast(error.message); }
}

function render() {
  const m = state.match, g = m.game, participants = new Set((g?.participatingTeams ?? []).map(p => p.name));
  const teams = m.roster.filter(t => !g || participants.has(t.name));
  const connected = teams.filter(t => t.connected).length;
  root.replaceChildren(
    el('p', { class: 'note' }, g ? `${connected} / ${teams.length} participating teams connected. The auction can start any time; teams that are not connected simply do not bid.`
      : 'Create a game in Setup to see its participants.'),
    el('table', {}, [el('thead', {}, el('tr', {}, ['Team', 'Status', 'Stores', ''].map(h => el('th', {}, h)))),
      el('tbody', {}, teams.map(t => el('tr', {}, [
        el('td', {}, [el('span', { style: { color: colorOf(t.name) } }, symbolOf(t.name) + ' '), displayName(t.name)]),
        el('td', {}, el('span', { class: 'badge ' + (t.connected ? 'ok' : 'bad') }, t.connected ? 'connected' : 'not connected')),
        el('td', {}, (t.stores ?? []).length),
        el('td', {}, el('button', { onclick: () => issue(t) }, issued.has(t.id) ? 'Re-issue key' : 'Issue key')),
      ])))]),
    el('h3', {}, 'Launch commands'),
    el('p', { class: 'note' }, 'Run each in its own terminal. Keys appear only after "Issue key" (the server shows a key once); they are kept in this tab\'s memory and never stored or exported. Seeded local teams can also use their keys from the local seed data.'),
    ...teams.filter(t => issued.has(t.id)).flatMap(t => [el('div', { class: 'muted' }, displayName(t.name)),
      ...['go', 'go-exe', 'py'].map(kind => { const c = launchCommand(kind, issued.get(t.id));
        return el('div', { class: 'cmd' }, [el('code', {}, c), el('button', { onclick: () => copy(c) }, 'Copy')]); })]),
    el('p', { class: 'note' }, 'Custom bots: any client that sends X-Api-Key to this server (REST + /stream) appears here as connected. Bot processes are not started by the dashboard.'),
  );
}
