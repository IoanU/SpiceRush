// Line chart of the per-tick history this browser observed (net worth / cash / revenue per team),
// with a crosshair tooltip. The selected team is highlighted; the others fade.
import { state, subscribe, current } from './state.mjs';
import { colorOf, symbolOf, shortName } from './colors.mjs';
import { el, fmt } from './dom.mjs';

export const METRICS = { score: 'Net worth', balance: 'Cash', revenue: 'Revenue' };
const PAD = { l: 76, r: 32, t: 14, b: 28 };
let canvas, tip, metric = 'score', hoverX = null;

export function mountCharts() {
  canvas = document.getElementById('chart');
  const box = canvas.parentElement;
  tip = el('div', { class: 'tip', hidden: true });
  box.append(tip);
  document.getElementById('chart-metrics').replaceChildren(...Object.entries(METRICS).map(([key, label]) =>
    el('button', { class: key === metric ? 'on' : '', onclick: e => {
      metric = key; e.target.parentElement.querySelectorAll('button').forEach(b => b.classList.toggle('on', b === e.target)); draw(); } }, label)));
  canvas.addEventListener('pointermove', e => { hoverX = e.offsetX; draw(); });
  canvas.addEventListener('pointerleave', () => { hoverX = null; tip.hidden = true; draw(); });
  subscribe('charts', draw); subscribe('select', draw); subscribe('view', draw);
  new ResizeObserver(() => draw()).observe(box);
}

/** [tick, value] points for one team; ticks where the value was not observed are skipped (never invented). */
export function series(history, team, key) {
  const out = [];
  for (const h of history) { const v = h.teams[team]?.[key]; if (v !== null && v !== undefined && Number.isFinite(v)) out.push([h.tick, v]); }
  return out;
}

const axisLabel = (v, span) => span < 20_000 ? fmt.n(v) : Math.abs(v) >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : (v / 1e3).toFixed(0) + 'k';

export function draw() {
  if (!canvas || canvas.parentElement.hidden) return;
  const box = canvas.parentElement, dpr = devicePixelRatio || 1, w = box.clientWidth, h = box.clientHeight;
  if (!w || !h) return;
  canvas.width = w * dpr; canvas.height = h * dpr; canvas.style.width = w + 'px'; canvas.style.height = h + 'px';
  const ctx = canvas.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);
  const css = getComputedStyle(document.documentElement), ink = css.getPropertyValue('--muted').trim(), grid = css.getPropertyValue('--grid').trim();
  const hist = state.match.history;
  const teams = [...new Set(hist.flatMap(x => Object.keys(x.teams)))];
  const all = teams.map(t => [t, series(hist, t, metric)]).filter(([, p]) => p.length);
  ctx.font = '500 13px Inter, system-ui, sans-serif'; ctx.fillStyle = ink;
  if (!all.length) { ctx.fillText('Fills in once the playing phase starts.', 16, 28); return; }
  const xs = all.flatMap(([, p]) => p.map(q => q[0])), ys = all.flatMap(([, p]) => p.map(q => q[1]));
  const x0 = Math.min(...xs), x1 = Math.max(x0 + 1, ...xs);
  let y0 = Math.min(...ys), y1 = Math.max(...ys); if (y0 === y1) { y0 -= 1; y1 += 1; }
  const X = x => PAD.l + (x - x0) / (x1 - x0) * (w - PAD.l - PAD.r);
  const Y = y => h - PAD.b - (y - y0) / (y1 - y0) * (h - PAD.t - PAD.b);
  ctx.strokeStyle = grid; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = y0 + (y1 - y0) * i / 4, py = Math.round(Y(y)) + 0.5;
    ctx.beginPath(); ctx.moveTo(PAD.l, py); ctx.lineTo(w - PAD.r, py); ctx.stroke();
    const label = axisLabel(y, y1 - y0); ctx.fillText(label, PAD.l - 10 - ctx.measureText(label).width, py + 4);
  }
  ctx.fillText(`tick ${x0}`, PAD.l, h - 8);
  const end = `tick ${x1}`; ctx.fillText(end, w - PAD.r - ctx.measureText(end).width, h - 8);

  const focus = state.selection.team, px = Math.max(1, w - PAD.l - PAD.r);
  for (const [team, p] of [...all].sort(([a], [b]) => (a === focus) - (b === focus))) {   // focused team on top
    const step = Math.max(1, Math.floor(p.length / px));
    ctx.globalAlpha = focus && team !== focus ? 0.15 : 1;
    ctx.strokeStyle = colorOf(team); ctx.lineWidth = 2; ctx.lineJoin = 'round'; ctx.beginPath();
    for (let i = 0; i < p.length; i += step) { const [x, y] = p[i]; i ? ctx.lineTo(X(x), Y(y)) : ctx.moveTo(X(x), Y(y)); }
    const [lx, ly] = p[p.length - 1]; ctx.lineTo(X(lx), Y(ly)); ctx.stroke();
    ctx.fillStyle = colorOf(team); ctx.font = '600 13px Inter, system-ui, sans-serif'; ctx.fillText(symbolOf(team), X(lx) + 5, Y(ly) + 4);
  }
  ctx.globalAlpha = 1;
  const cur = current();
  if (cur.replay) {   // the tick the timeline is rewound to
    ctx.strokeStyle = css.getPropertyValue('--brand').trim(); ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(X(cur.tick), PAD.t); ctx.lineTo(X(cur.tick), h - PAD.b); ctx.stroke();
  }
  crosshair(ctx, all, X, Y, x0, x1, h);
}

function crosshair(ctx, all, X, Y, x0, x1, h) {
  if (hoverX === null || hoverX < PAD.l) { tip.hidden = true; return; }
  const tick = Math.round(x0 + (hoverX - PAD.l) / (canvas.clientWidth - PAD.l - PAD.r) * (x1 - x0));
  const at = all.map(([team, p]) => [team, p.find(q => q[0] === tick)?.[1]]).filter(([, v]) => v !== undefined).sort((a, b) => b[1] - a[1]);
  if (!at.length) { tip.hidden = true; return; }
  ctx.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue('--muted').trim();
  ctx.beginPath(); ctx.moveTo(X(tick) + 0.5, PAD.t); ctx.lineTo(X(tick) + 0.5, h - PAD.b); ctx.stroke();
  for (const [team, v] of at.slice(0, 5)) { ctx.fillStyle = colorOf(team); ctx.beginPath(); ctx.arc(X(tick), Y(v), 4, 0, 7); ctx.fill(); }
  tip.replaceChildren(el('b', {}, `Tick ${tick} · ${METRICS[metric]}`), ...at.slice(0, 8).map(([team, v]) =>
    el('div', { class: 'tip-row' }, [el('span', { class: 'dot', style: { background: colorOf(team) } }), ` ${symbolOf(team)} ${shortName(team)}`,
      el('span', { class: 'num' }, fmt.n(v))])), at.length > 8 ? el('div', { class: 'muted' }, `${at.length - 8} more`) : null);
  tip.hidden = false;
  const left = X(tick) + 16 + 230 > canvas.clientWidth ? X(tick) - 246 : X(tick) + 16;
  tip.style.left = `${left}px`; tip.style.top = `${PAD.t}px`;
}
