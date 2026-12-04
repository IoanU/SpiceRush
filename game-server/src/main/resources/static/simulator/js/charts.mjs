// Canvas line charts of the observed per-tick history (no library). Long games are downsampled per pixel.
import { state, subscribe, notify, teamNames, displayName } from './state.mjs';
import { colorOf, symbolOf } from './colors.mjs';
import { el } from './dom.mjs';

let canvas, metric = 'score';
export function mountCharts() {
  canvas = document.getElementById('chart');
  const select = document.getElementById('chart-metric');
  select.addEventListener('change', () => { metric = select.value; draw(); });
  subscribe('charts', draw); subscribe('roster', chips); subscribe('charts', chips);
  new ResizeObserver(draw).observe(canvas);
}

function visible() { return teamNames().filter(t => !state.visibleTeams || state.visibleTeams.has(t)); }
function chips() {
  document.getElementById('chart-teams').replaceChildren(...teamNames().map(t => el('span', {
    class: 'chip' + (state.visibleTeams && !state.visibleTeams.has(t) ? ' off' : ''), style: { borderColor: colorOf(t) },
    onclick: () => {
      state.visibleTeams ??= new Set(teamNames());
      state.visibleTeams.has(t) ? state.visibleTeams.delete(t) : state.visibleTeams.add(t);
      notify('charts');
    } }, `${symbolOf(t)} ${displayName(t)}`)));
}

export function series(history, team, key) {
  const out = [];
  for (const h of history) { const v = h.teams[team]?.[key]; if (v !== null && v !== undefined && Number.isFinite(v)) out.push([h.tick, v]); }
  return out;
}

function draw() {
  const dpr = devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight;
  if (!w || !h) return;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const ctx = canvas.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);
  const hist = state.match.history, teams = visible();
  const all = teams.map(t => [t, series(hist, t, metric)]).filter(([, s]) => s.length);
  ctx.fillStyle = '#8d98a8'; ctx.font = '11px system-ui';
  if (!all.length) { ctx.fillText(hist.length ? `no observed data for this metric` : 'History starts with the first PLAYING tick', 12, 20); return; }
  const pad = { l: 64, r: 12, t: 10, b: 22 };
  const xs = all.flatMap(([, s]) => s.map(p => p[0])), ys = all.flatMap(([, s]) => s.map(p => p[1]));
  const x0 = Math.min(...xs), x1 = Math.max(x0 + 1, ...xs);
  let y0 = Math.min(...ys), y1 = Math.max(...ys); if (y0 === y1) { y0 -= 1; y1 += 1; }
  const invert = metric === 'rank';
  const X = x => pad.l + (x - x0) / (x1 - x0) * (w - pad.l - pad.r);
  const Y = y => invert ? pad.t + (y - y0) / (y1 - y0) * (h - pad.t - pad.b) : h - pad.b - (y - y0) / (y1 - y0) * (h - pad.t - pad.b);
  ctx.strokeStyle = '#2a3442'; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = y0 + (y1 - y0) * i / 4, py = Y(y);
    ctx.beginPath(); ctx.moveTo(pad.l, py); ctx.lineTo(w - pad.r, py); ctx.stroke();
    ctx.fillText(metric === 'shelfUtil' ? (y * 100).toFixed(0) + '%' : Math.abs(y) >= 1000 ? Math.round(y).toLocaleString() : y.toFixed(2), 4, py + 4);
  }
  ctx.fillText(`tick ${x0}`, pad.l, h - 6); ctx.fillText(`tick ${x1}`, w - pad.r - 50, h - 6);
  const px = Math.max(1, w - pad.l - pad.r);
  for (const [team, s] of all) {
    const step = Math.max(1, Math.floor(s.length / px));           // ≤ one point per pixel
    ctx.strokeStyle = colorOf(team); ctx.lineWidth = 1.6; ctx.beginPath();
    for (let i = 0; i < s.length; i += step) { const [x, y] = s[i]; i ? ctx.lineTo(X(x), Y(y)) : ctx.moveTo(X(x), Y(y)); }
    const [lx, ly] = s[s.length - 1]; ctx.lineTo(X(lx), Y(ly)); ctx.stroke();
    ctx.fillStyle = colorOf(team); ctx.fillText(symbolOf(team), X(lx) - 10, Y(ly) - 3);
  }
}
