// One color + one Greek letter per team, shared by map, chart and tables. Seats are Team Alpha … Team Upsilon,
// so the letter is the team's own initial and stays readable for colorblind viewers.
const GREEK = { Alpha: 'α', Beta: 'β', Gamma: 'γ', Delta: 'δ', Epsilon: 'ε', Zeta: 'ζ', Eta: 'η', Theta: 'θ', Iota: 'ι',
  Kappa: 'κ', Lambda: 'λ', Mu: 'μ', Nu: 'ν', Xi: 'ξ', Omicron: 'ο', Pi: 'π', Rho: 'ρ', Sigma: 'σ', Tau: 'τ', Upsilon: 'υ' };
const ORDER = Object.keys(GREEK);
// 20 colors that stay distinct on the dark background (hue-spaced, two lightness bands).
export const PALETTE = ['#4f9dff', '#ff8a3d', '#3fd18b', '#ff5c7a', '#b98cff', '#ffd23f', '#2fd4d4', '#ff7ae0',
  '#a3d63c', '#ff6b4a', '#8fb4ff', '#ffb36b', '#7ae8b5', '#ff9db0', '#d3b6ff', '#fff07a', '#86eaea', '#ffb3ee',
  '#cfe98c', '#ffa48f'];

export function shortName(team) { return team ? String(team).replace(/^Team\s+/, '') : ''; }
function index(team) {
  const i = ORDER.indexOf(shortName(team));
  if (i >= 0) return i;
  let h = 0; for (const c of String(team)) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return h % PALETTE.length;
}
export function colorOf(team) { return team ? PALETTE[index(team)] : '#6b7686'; }
export function symbolOf(team) { return team ? (GREEK[shortName(team)] ?? shortName(team).slice(0, 1).toUpperCase()) : ''; }
