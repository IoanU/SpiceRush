// The map: customer zones (shaded areas, size = population) and stores (squares, color = owner).
// Geographic when the map ships coordinates; otherwise a schematic layout where each store sits
// next to the zones it serves. Plain SVG, rebuilt on every update (≤ 40 stores, cheap).
import { state, subscribe, notify, placeName, current } from './state.mjs';
import { botName } from './labels.mjs';
import { colorOf, symbolOf, shortName } from './colors.mjs';
import { el, fmt } from './dom.mjs';

const NS = 'http://www.w3.org/2000/svg';
let W = 1000;   // the viewBox is the panel's size in pixels, so labels and stores keep their on-screen size
let H = 620;
let svg, wrap, tip, layoutKey = '', geo = null, view = { x: 0, y: 0, w: W, h: H }, hover = null, showNames = false;

const s = (tag, attrs = {}, children = []) => {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null && v !== false) n.setAttribute(k, v);
  for (const c of [].concat(children)) if (c != null) n.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return n;
};

// ------------------------------------------------------------------ layout (pure, tested)

/** Positions in a W×H box. zones: [{name,population,center?:[lng,lat]}], stores: [{name,shelfCapacity,zones,lng?,lat?}] */
export function computeLayout(zones, stores, { geographic = false } = {}) {
  const maxPop = Math.max(1, ...zones.map(z => z.population ?? 0));
  const caps = stores.map(st => st.shelfCapacity ?? 0), cMin = Math.min(...caps), cMax = Math.max(...caps);
  const crowd = Math.sqrt(Math.max(1, zones.length) / 8);       // more zones → smaller circles
  const radius = z => (46 + 58 * Math.sqrt((z.population ?? 0) / maxPop)) / crowd;
  let shrink = 1;   // smaller squares when zones are small (many zones on a small panel)
  const size = st => shrink * (20 + (cMax > cMin ? 14 * ((st.shelfCapacity ?? 0) - cMin) / (cMax - cMin) : 7));
  let Z, S;
  if (geographic) {
    const pts = [...zones.map(z => z.center), ...stores.map(st => [st.lng, st.lat])].filter(p => p && p.every(Number.isFinite));
    const x0 = Math.min(...pts.map(p => p[0])), x1 = Math.max(...pts.map(p => p[0]));
    const y0 = Math.min(...pts.map(p => p[1])), y1 = Math.max(...pts.map(p => p[1]));
    const pad = 36 + Math.max(...zones.map(radius)), k = Math.min((W - 2 * pad) / Math.max(1e-9, x1 - x0), (H - 2 * pad) / Math.max(1e-9, y1 - y0));
    const ox = (W - k * (x1 - x0)) / 2, oy = (H - k * (y1 - y0)) / 2;
    const P = ([lng, lat]) => [ox + (lng - x0) * k, H - (oy + (lat - y0) * k)];
    Z = zones.map(z => { const [x, y] = P(z.center); return { name: z.name, population: z.population, x, y, r: radius(z) }; });
    S = stores.map(st => { const [x, y] = P([st.lng, st.lat]); return { name: st.name, x, y, ax: x, ay: y, size: size(st), zones: st.zones ?? [] }; });
  } else {
    // Zones on a grid; zones that share stores are placed in neighbouring cells (BFS order, snake fill).
    const n = zones.length, index = new Map(zones.map((z, i) => [z.name, i]));
    const adj = zones.map(() => new Map());
    for (const st of stores) { const ids = (st.zones ?? []).map(z => index.get(z)).filter(i => i !== undefined);
      for (const a of ids) for (const b of ids) if (a !== b) adj[a].set(b, (adj[a].get(b) ?? 0) + 1); }
    const order = [], seen = new Set();
    for (const start of [...zones.keys()].sort((a, b) => adj[b].size - adj[a].size)) {
      if (seen.has(start)) continue;
      const queue = [start]; seen.add(start);
      while (queue.length) { const z = queue.shift(); order.push(z);
        for (const [nb] of [...adj[z]].sort((a, b) => b[1] - a[1])) if (!seen.has(nb)) { seen.add(nb); queue.push(nb); } }
    }
    const cols = Math.max(1, Math.min(n, Math.round(Math.sqrt(n * W / H)))), rows = Math.ceil(n / cols);
    const cw = W / cols, ch = H / rows, LABEL = 30;
    const rMax = Math.min(cw * 0.42, (ch - LABEL) * 0.46);
    shrink = Math.max(0.65, Math.min(1, rMax / 60));
    Z = new Array(n);
    order.forEach((zi, k) => {
      const row = Math.floor(k / cols), c0 = k % cols;
      const inRow = row === rows - 1 ? n - row * cols : cols, offset = (cols - inRow) * cw / 2;  // centre a short last row
      const col = row % 2 ? inRow - 1 - c0 : c0;                                                  // snake keeps BFS neighbours adjacent
      const z = zones[zi];
      Z[zi] = { name: z.name, population: z.population, r: rMax * (0.62 + 0.38 * Math.sqrt((z.population ?? 0) / maxPop)),
        x: offset + (col + 0.5) * cw, y: row * ch + LABEL + (ch - LABEL) / 2 };
    });
    const byName = new Map(Z.map(z => [z.name, z]));
    const ringCount = new Map(), ringIndex = new Map();
    for (const st of stores) if ((st.zones ?? []).length === 1) { const z = st.zones[0]; ringIndex.set(st.name, ringCount.get(z) ?? 0); ringCount.set(z, (ringCount.get(z) ?? 0) + 1); }
    S = stores.map(st => {
      const zs = (st.zones ?? []).map(n => byName.get(n)).filter(Boolean);
      let x = W / 2, y = H / 2;
      if (zs.length === 1) {   // inside its zone, on a small ring
        const z = zs[0], k = ringIndex.get(st.name), cnt = ringCount.get(z.name), rr = cnt > 1 ? z.r * 0.48 : 0;
        x = z.x + rr * Math.cos(-Math.PI / 2 + 2 * Math.PI * k / cnt); y = z.y + rr * Math.sin(-Math.PI / 2 + 2 * Math.PI * k / cnt);
      } else if (zs.length) {  // between the zones it serves
        x = zs.reduce((a, z) => a + z.x, 0) / zs.length; y = zs.reduce((a, z) => a + z.y, 0) / zs.length;
      }
      return { name: st.name, x, y, ax: x, ay: y, size: size(st), zones: st.zones ?? [] };
    });
  }
  // Stores never overlap: push apart, with a weak pull back to their anchor.
  const separate = () => {
    let moved = false;
    for (let a = 0; a < S.length; a++) for (let b = a + 1; b < S.length; b++) {
      const A = S[a], B = S[b];
      let dx = B.x - A.x, dy = B.y - A.y, d = Math.hypot(dx, dy);
      if (d < 0.5) { const t = (a * 7 + b * 13) * 0.61803; dx = Math.cos(t); dy = Math.sin(t); d = 1; }   // coincident: deterministic direction
      const min = (A.size + B.size) / 2 * Math.SQRT2 + 10;   // squares never touch, whatever the angle
      if (d < min) { const f = (min - d) / d / 2; A.x -= dx * f; A.y -= dy * f; B.x += dx * f; B.y += dy * f; moved = true; }
    }
    for (const st of S) { st.x = Math.max(st.size, Math.min(W - st.size, st.x)); st.y = Math.max(st.size, Math.min(H - st.size, st.y)); }
    return moved;
  };
  for (let it = 0; it < 200; it++) {
    const moved = separate();
    for (const st of S) { st.x += (st.ax - st.x) * 0.02; st.y += (st.ay - st.y) * 0.02; }
    if (!moved && it > 20) break;
  }
  for (let it = 0; it < 200 && separate(); it++);   // final pass without the anchor pull
  return { zones: Z, stores: S };
}

// ------------------------------------------------------------------ view

export function mountMap() {
  wrap = document.getElementById('map-wrap');
  svg = s('svg', { id: 'map-svg', viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: 'xMidYMid meet', role: 'img', 'aria-label': 'Game map' });
  tip = el('div', { class: 'tip', hidden: true });
  wrap.replaceChildren(svg, tip);
  document.getElementById('map-names').addEventListener('change', e => { showNames = e.target.checked; draw(); });
  document.getElementById('map-fit').addEventListener('click', () => { view = { x: 0, y: 0, w: W, h: H }; applyView(); });
  interactions();
  new ResizeObserver(() => {
    const w = wrap.clientWidth, h = wrap.clientHeight; if (!w || !h) return;
    const nw = Math.max(320, Math.round(w)), nh = Math.max(240, Math.round(h));
    if (Math.abs(nw - W) / W > 0.03 || Math.abs(nh - H) / H > 0.03) { W = nw; H = nh; layoutKey = ''; view = { x: 0, y: 0, w: W, h: H }; draw(); }
  }).observe(wrap);
  subscribe('map', draw); subscribe('auction', draw); subscribe('select', draw); subscribe('view', draw);
}

function currentLayout() {
  const m = state.match;
  const stores = [...m.stores.values()];
  const geoData = m.mapData?.stores?.length ? m.mapData : null;
  const key = `${W}x${H}|${m.gameId}|${geoData ? 'geo' : 'sch'}|${stores.length}|${m.zones.length}`;
  if (key === layoutKey && geo) return geo;
  if (!stores.length || (!geoData && !m.zones.length)) return null;
  if (geoData) {
    const gs = new Map(geoData.stores.map(x => [x.name, x]));
    const zones = geoData.zones.map(z => ({ name: z.name, population: z.population, center: z.center }));
    geo = computeLayout(zones, stores.map(st => ({ ...gs.get(st.name), ...st, zones: gs.get(st.name)?.zones ?? st.zones })), { geographic: true });
  } else {
    geo = computeLayout(m.zones, stores.map(st => ({ ...st, zones: st.zones ?? m.zones.filter(z => z.stores.includes(st.name)).map(z => z.name) })));
  }
  layoutKey = key;
  return geo;
}

function openAuctionStore() {
  for (const r of state.match.rounds.values()) if (r.status === 'OPEN') return r.storeName;
  return null;
}

function draw() {
  if (!svg) return;
  const m = state.match, L = currentLayout();
  const src = document.getElementById('map-source');
  src.textContent = !L ? '' : m.mapData?.stores?.length ? '' : 'schematic: this map has no coordinates, each store sits in the zones it serves';
  const empty = document.getElementById('map-empty');
  empty.hidden = !!L;
  if (!L) { svg.replaceChildren(); return; }

  const cur = current(), sel = state.selection, team = sel.team, auction = cur.replay ? null : openAuctionStore();
  const focusStore = hover ?? sel.store;
  const focus = focusStore ? L.stores.find(x => x.name === focusStore) : null;
  const zoneMax = Math.max(1, ...L.zones.map(z => z.population ?? 0));

  const zonesG = s('g', { class: 'zones' }, L.zones.map(z => {
    const served = focus?.zones.includes(z.name);
    return s('g', { class: 'zone' + (served ? ' served' : ''), 'data-zone': z.name }, [
      s('circle', { cx: z.x, cy: z.y, r: z.r, 'fill-opacity': (0.07 + 0.16 * (z.population ?? 0) / zoneMax).toFixed(3) }),
      s('text', { x: z.x, y: z.y - z.r - 8, class: 'zone-name' }, [placeName(z.name),
        s('tspan', { class: 'zone-pop', dx: 6 }, `${fmt.n(z.population)} customers`)]),
    ]);
  }));

  const links = s('g', { class: 'links' }, focus ? focus.zones.map(n => L.zones.find(z => z.name === n)).filter(Boolean)
    .map(z => s('line', { x1: focus.x, y1: focus.y, x2: z.x, y2: z.y })) : []);

  const storesG = s('g', { class: 'stores' }, L.stores.map(p => {
    const st = cur.stores.get(p.name) ?? {}, owner = st.owner ?? null, half = p.size / 2;
    const dim = team && owner !== team;
    const cap = st.shelfCapacity ?? 0, inv = st.inventory;
    const frac = cap > 0 && Number.isFinite(inv) ? Math.max(0, Math.min(1, inv / cap)) : null;
    const isFocus = p.name === focusStore, onAuction = p.name === auction;
    return s('g', { class: 'store' + (owner ? '' : ' free') + (dim ? ' dim' : '') + (isFocus ? ' focus' : ''),
      'data-store': p.name, transform: `translate(${p.x.toFixed(1)},${p.y.toFixed(1)})` }, [
      onAuction ? s('circle', { class: 'auction-ring', r: half + 9 }) : null,
      s('rect', { x: -half, y: -half, width: p.size, height: p.size, rx: 5, fill: owner ? colorOf(owner) : null }),
      owner ? s('text', { class: 'owner-letter', y: 1 }, symbolOf(owner)) : null,
      frac !== null && owner ? s('g', { class: 'stock' }, [
        s('rect', { x: -half, y: half + 3, width: p.size, height: 5, rx: 2, class: 'stock-bg' }),
        s('rect', { x: -half, y: half + 3, width: Math.max(0.5, p.size * frac), height: 5, rx: 2,
          class: frac < 0.15 ? 'stock-low' : frac < 0.5 ? 'stock-mid' : 'stock-ok' })]) : null,
      showNames || isFocus || onAuction ? s('text', { class: 'store-name', y: half + 24 }, placeName(p.name)) : null,
    ]);
  }));
  const vp = s('g', { id: 'viewport' }, [zonesG, links, storesG]);
  svg.replaceChildren(vp);
  applyView();
}

function applyView() { svg?.setAttribute('viewBox', `${view.x} ${view.y} ${view.w} ${view.h}`); }

function tooltip(name, ev) {
  const st = current().stores.get(name); if (!st) { tip.hidden = true; return; }
  const zones = (st.zones ?? []).map(z => state.match.zones.find(x => x.name === z)).filter(Boolean);
  const cap = st.shelfCapacity, inv = st.inventory;
  const ownerBot = state.match.bots.find(b => b.teamName === st.owner);
  const bot = ownerBot ? botName(ownerBot) : undefined;
  tip.replaceChildren(
    el('b', {}, placeName(st.name)),
    el('div', {}, st.owner ? [el('span', { class: 'dot', style: { background: colorOf(st.owner) } }), ` ${shortName(st.owner)}`, bot ? el('span', { class: 'muted' }, ` · ${bot}`) : null]
      : el('span', { class: 'muted' }, 'No owner yet')),
    el('div', {}, `Shelf: ${Number.isFinite(inv) ? fmt.n(inv) + ' / ' : ''}${fmt.n(cap)} units`),
    st.owner ? el('div', {}, `Rating: ${fmt.d(st.rating, 2)}`) : null,
    st.prices?.length ? el('div', {}, `Price: ${st.prices.map(fmt.n).join(', ')}`) : null,
    el('div', { class: 'muted' }, `Serves: ${zones.map(z => `${placeName(z.name)} (${fmt.n(z.population)})`).join(', ') || '—'}`),
  );
  tip.hidden = false;
  const r = wrap.getBoundingClientRect();
  let x = ev.clientX - r.left + 16, y = ev.clientY - r.top + 16;
  if (x + 280 > r.width) x = ev.clientX - r.left - 290;
  if (y + 160 > r.height) y = ev.clientY - r.top - 170;
  tip.style.left = `${Math.max(4, x)}px`; tip.style.top = `${Math.max(4, y)}px`;
}

function interactions() {
  let drag = null;
  svg.addEventListener('pointermove', ev => {
    if (drag) {
      const k = view.w / svg.clientWidth;
      view.x = drag.vx - (ev.clientX - drag.x) * k; view.y = drag.vy - (ev.clientY - drag.y) * k; applyView();
      drag.moved = true; return;
    }
    const name = ev.target.closest?.('[data-store]')?.dataset.store ?? null;
    if (name !== hover) { hover = name; draw(); }
    if (name) tooltip(name, ev); else tip.hidden = true;
  });
  svg.addEventListener('pointerleave', () => { hover = null; tip.hidden = true; draw(); });
  svg.addEventListener('pointerdown', ev => { drag = { x: ev.clientX, y: ev.clientY, vx: view.x, vy: view.y, moved: false }; });
  window.addEventListener('pointerup', ev => {
    if (drag && !drag.moved && svg.contains(ev.target)) {
      const name = ev.target.closest?.('[data-store]')?.dataset.store ?? null;
      state.selection = name && name !== state.selection.store ? { store: name } : {};
      notify('select');
    }
    drag = null;
  });
  svg.addEventListener('wheel', ev => {
    ev.preventDefault();
    const r = svg.getBoundingClientRect(), k = ev.deltaY > 0 ? 1.15 : 1 / 1.15;
    const w = Math.max(W / 8, Math.min(W * 1.5, view.w * k)), h = w * H / W;
    const scale = Math.max(view.w / r.width, view.h / r.height);
    const px = view.x + (ev.clientX - r.left - (r.width - view.w / scale) / 2) * scale;
    const py = view.y + (ev.clientY - r.top - (r.height - view.h / scale) / 2) * scale;
    view = { x: px - (px - view.x) * w / view.w, y: py - (py - view.y) * h / view.h, w, h }; applyView();
  }, { passive: false });
}
