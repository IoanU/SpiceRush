// One line chart of the per-tick history this dashboard observed (net worth / cash / revenue per team).
import { state, subscribe, notify } from './state.mjs';
import { colorOf, symbolOf } from './colors.mjs';

export const METRICS = { score: 'Net worth', balance: 'Cash', revenue: 'Revenue' };
let canvas, metric = 'score';

export function mountCharts() {
  canvas = document.getElementById('chart');
  const tabs = document.getElementById('chart-tabs');
  for (const [key, label] of Object.entries(METRICS)) {
    const b = document.createElement('button');
    b.textContent = label; b.dataset.metric = key; b.className = key === metric ? 'on' : '';
    b.addEventListener('click', () => { metric = key; tabs.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); draw(); });
    tabs.append(b);
  }
  subscribe('charts', draw); subscribe('select', draw); subscribe('results', draw);
  new ResizeObserver(() => draw()).observe(canvas.parentElement);
}

/** [tick, value] points for one team; ticks where the value was not observed are skipped (never invented). */
export function series(history, team, key) {
  const out = [];
  for (const h of history) { const v = h.teams[team]?.[key]; if (v !== null && v !== undefined && Number.isFinite(v)) out.push([h.tick, v]); }
  return out;
}

const compact = v => Math.abs(v) >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : Math.abs(v) >= 1e3 ? (v / 1e3).toFixed(0) + 'k' : String(Math.round(v));

function draw() {
  if (!canvas) return;
  const box = canvas.parentElement, dpr = devicePixelRatio || 1, w = box.clientWidth, h = box.clientHeight;
  if (!w || !h) return;
  canvas.width = w * dpr; canvas.height = h * dpr; canvas.style.width = w + 'px'; canvas.style.height = h + 'px';
  const ctx = canvas.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);
  const hist = state.match.history;
  const teams = [...new Set(hist.flatMap(x => Object.keys(x.teams)))];
  const all = teams.map(t => [t, series(hist, t, metric)]).filter(([, p]) => p.length);
  ctx.font = '14px system-ui, sans-serif'; ctx.fillStyle = '#8d98a8';
  if (!all.length) { ctx.fillText('The chart fills in once the playing phase starts.', 16, 28); return; }
  const pad = { l: 72, r: 28, t: 12, b: 26 };
  const xs = all.flatMap(([, p]) => p.map(q => q[0])), ys = all.flatMap(([, p]) => p.map(q => q[1]));
  const x0 = Math.min(...xs), x1 = Math.max(x0 + 1, ...xs);
  let y0 = Math.min(...ys), y1 = Math.max(...ys); if (y0 === y1) { y0 -= 1; y1 += 1; }
  const X = x => pad.l + (x - x0) / (x1 - x0) * (w - pad.l - pad.r);
  const Y = y => h - pad.b - (y - y0) / (y1 - y0) * (h - pad.t - pad.b);
  ctx.strokeStyle = '#243041'; ctx.lineWidth = 1; ctx.font = '13px system-ui, sans-serif';
  for (let i = 0; i <= 4; i++) {
    const y = y0 + (y1 - y0) * i / 4, py = Y(y);
    ctx.beginPath(); ctx.moveTo(pad.l, py); ctx.lineTo(w - pad.r, py); ctx.stroke();
    ctx.fillText(y1 - y0 < 20_000 ? Math.round(y).toLocaleString('en-US') : compact(y), 6, py + 4);   // full digits when lines are close
  }
  ctx.fillText(`tick ${x0}`, pad.l, h - 6);
  const lbl = `tick ${x1}`; ctx.fillText(lbl, w - pad.r - ctx.measureText(lbl).width, h - 6);
  const focus = state.selection.team;
  const px = Math.max(1, w - pad.l - pad.r);
  for (const [team, p] of [...all].sort(([a], [b]) => (a === focus) - (b === focus))) {   // focused team drawn last
    const step = Math.max(1, Math.floor(p.length / px));
    ctx.globalAlpha = focus && team !== focus ? 0.18 : 1;
    ctx.strokeStyle = colorOf(team); ctx.lineWidth = team === focus ? 3 : 1.8; ctx.beginPath();
    for (let i = 0; i < p.length; i += step) { const [x, y] = p[i]; i ? ctx.lineTo(X(x), Y(y)) : ctx.moveTo(X(x), Y(y)); }
    const [lx, ly] = p[p.length - 1]; ctx.lineTo(X(lx), Y(ly)); ctx.stroke();
    ctx.fillStyle = colorOf(team); ctx.font = 'bold 13px system-ui, sans-serif'; ctx.fillText(symbolOf(team), X(lx) + 4, Y(ly) + 4);
  }
  ctx.globalAlpha = 1;
}
export function refreshChart() { notify('charts'); }
