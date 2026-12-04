// One color + one symbol per team, shared by map, charts and tables (symbols help colorblind users).
import { getTeamColor } from '/map-renderer/theme.mjs';
import { teamNames } from './state.mjs';

const SYMBOLS = ['●', '■', '▲', '◆', '★', '✚', '⬟', '⬢', '▼', '◐', '✖', '◼', '⬤', '♦', '♠', '♣', '♥', '☀', '☾', '✦'];
let rosterKey = '', roster = [];
function currentRoster() {
  const names = teamNames(), key = names.join('|');
  if (key !== rosterKey) { rosterKey = key; roster = names; }   // stable array identity per roster
  return roster;
}
export function colorOf(team) { return team ? getTeamColor(team, { state: { teamRoster: currentRoster() } }) : '#7b8698'; }
export function symbolOf(team) {
  const i = currentRoster().indexOf(team);
  return i < 0 ? '○' : SYMBOLS[i % SYMBOLS.length];
}
