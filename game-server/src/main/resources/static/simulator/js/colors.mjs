// One color + one Greek letter per team (Team Alpha … Team Upsilon). The letter is the secondary encoding:
// 20 identities cannot all be told apart by color alone, so every mark that shows a team also shows its letter.
const GREEK = { Alpha: 'α', Beta: 'β', Gamma: 'γ', Delta: 'δ', Epsilon: 'ε', Zeta: 'ζ', Eta: 'η', Theta: 'θ', Iota: 'ι',
  Kappa: 'κ', Lambda: 'λ', Mu: 'μ', Nu: 'ν', Xi: 'ξ', Omicron: 'ο', Pi: 'π', Rho: 'ρ', Sigma: 'σ', Tau: 'τ', Upsilon: 'υ' };
const ORDER = Object.keys(GREEK);
// Dark-surface categorical steps (8 base hues, then their lighter steps, then 4 extra hues) — fixed order, never cycled.
export const PALETTE = ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#2f9a2f', '#9085e9', '#e66767',
  '#82b3ef', '#ef8f62', '#5cc9a0', '#e5b84c', '#e993b4', '#72c372', '#bab3f4', '#f0a0a0',
  '#4fb3c8', '#a98a62', '#b0b35a', '#c47fd2'];

export function shortName(team) { return team ? String(team).replace(/^Team\s+/, '') : ''; }
function index(team) {
  const i = ORDER.indexOf(shortName(team));
  if (i >= 0) return i;
  let h = 0; for (const c of String(team)) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return h % PALETTE.length;
}
export function colorOf(team) { return team ? PALETTE[index(team)] : '#6f6e68'; }
export function symbolOf(team) { return team ? (GREEK[shortName(team)] ?? shortName(team).slice(0, 1).toUpperCase()) : ''; }
