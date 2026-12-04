// Map integration: the shared map-renderer draws server geometry; ownership/ratings come from state.
import { createMapRenderer } from '/map-renderer/renderer.mjs';
import { normalizeMapData } from '/map-renderer/data.mjs';
import { attachMapInteractions } from '/map-renderer/interactions.mjs';
import { createMapControls } from '/map-renderer/controls.mjs';
import { state, subscribe, notify, teamNames, displayName } from './state.mjs';
import { colorOf, symbolOf } from './colors.mjs';
import { el } from './dom.mjs';

let renderer = null, interactions = null, dataKey = null, canvas, wrap, filter = '';

export function mountMap() {
  canvas = document.getElementById('map-canvas'); wrap = document.getElementById('map-wrap');
  const select = document.getElementById('map-team-filter');
  select.addEventListener('change', () => { filter = select.value; draw(); });
  subscribe('map', draw); subscribe('roster', () => { syncFilter(select); legend(); });
  new ResizeObserver(() => renderer?.render(liveState())).observe(wrap);
}

function syncFilter(select) {
  const names = teamNames(), current = select.value;
  select.replaceChildren(el('option', { value: '' }, 'All teams'),
    ...names.map(n => el('option', { value: n, selected: n === current }, `${symbolOf(n)} ${displayName(n)}`)));
}

/** Maps without generator geometry get a schematic layout (clearly labelled, never presented as geography). */
function schematic() {
  const m = state.match;
  if (!m.zones.length) return null;
  const n = m.zones.length, R = 0.03, zones = m.zones.map((z, i) => {
    const a = 2 * Math.PI * i / n;
    return { name: z.name, population: z.population, center: [R * Math.cos(a), R * Math.sin(a) * 0.8], radiusMeters: 900 };
  });
  const byZone = new Map(zones.map(z => [z.name, z]));
  const stores = [...m.stores.values()].map((s, i) => {
    const zs = (s.zones ?? []).map(z => byZone.get(z)).filter(Boolean);
    const cx = zs.reduce((a, z) => a + z.center[0], 0) / (zs.length || 1);
    const cy = zs.reduce((a, z) => a + z.center[1], 0) / (zs.length || 1);
    const k = m.zones.findIndex(z => z.stores.includes(s.name)), j = (i * 2.399) % (2 * Math.PI);
    return { name: s.name, lng: cx + 0.004 * Math.cos(j), lat: cy + 0.004 * Math.sin(j) + (k < 0 ? 0 : 0),
      shelfCapacity: s.shelfCapacity ?? 0, zones: s.zones ?? [] };
  });
  return { outline: { bbox: { minLng: -0.045, minLat: -0.04, maxLng: 0.045, maxLat: 0.04 }, boundary: [] }, zones, stores };
}

function ensureRenderer() {
  const m = state.match;
  let raw = m.mapData, source = m.mapSource;
  if (!raw) { raw = schematic(); source = raw ? 'schematic' : source; }
  const empty = document.getElementById('map-empty');
  document.getElementById('map-source').textContent = { server: 'geometry: uploaded map', default: 'geometry: Default map',
    schematic: 'schematic layout — this map has no geometry; positions are not geographic' }[source] ?? '';
  if (!raw) {
    empty.hidden = false;
    empty.textContent = m.gameId ? 'Waiting for zone data from the server…' : 'No game selected. Create one in Setup.';
    return false;
  }
  empty.hidden = true;
  const key = source + ':' + (source === 'schematic' ? m.zones.length + '/' + m.stores.size : (m.game?.mapId ?? 'default'));
  if (key === dataKey && renderer) return true;
  interactions?.destroy?.(); renderer?.destroy?.();
  const data = normalizeMapData(raw);
  data.zones = data.zones.map(z => ({ ...z, displayName: z.name }));
  renderer = createMapRenderer(canvas, { data, mode: 'live' });
  interactions = attachMapInteractions(canvas, renderer, {
    onStoreActivate: store => { state.selection = { store: store.name }; notify('inspector'); },
    onSelectionChange: sel => { if (sel?.kind === 'zone') { state.selection = { zone: sel.name }; notify('inspector'); } },
    onHoverChange: hit => { canvas.title = hit ? tooltip(hit) : ''; canvas.style.cursor = hit ? 'pointer' : 'grab'; },
  });
  const controls = document.getElementById('map-controls'); controls.replaceChildren();
  createMapControls(controls, renderer, { mode: 'live' });
  dataKey = key;
  return true;
}

function tooltip(hit) {
  if (hit.kind === 'store') {
    const s = state.match.stores.get(hit.name) ?? {};
    return `${hit.name}\nowner: ${s.owner ? displayName(s.owner) : 'unowned'}\nrating: ${s.rating?.toFixed?.(2) ?? '—'}` +
      `\nshelf: ${s.inventory ?? '—'} / ${s.shelfCapacity ?? '—'}`;
  }
  const z = state.match.zones.find(z => z.name === hit.name);
  return `${hit.name}\npopulation: ${z?.population ?? '—'}\nstores: ${z?.stores.length ?? '—'}`;
}

function liveState() {
  const m = state.match, open = new Set([...m.auctions.values()].filter(r => r.status === 'OPEN').map(r => r.storeName));
  const storesByName = {};
  for (const s of m.stores.values()) {
    const visible = !filter || s.owner === filter;
    storesByName[s.name] = { owner: visible ? s.owner : null, rating: visible ? s.rating : undefined,
      markerLabel: open.has(s.name) ? '⚑' : (s.owner && visible ? symbolOf(s.owner) : null) };
  }
  return { team: filter || undefined, storesByName, zonesByName: {}, teamRoster: teamNames() };
}

function draw() { if (ensureRenderer()) { renderer.render(liveState()); legend(); } }

function legend() {
  const node = document.getElementById('map-legend'), owners = new Map();
  for (const s of state.match.stores.values()) if (s.owner) owners.set(s.owner, (owners.get(s.owner) ?? 0) + 1);
  const unowned = [...state.match.stores.values()].filter(s => !s.owner).length;
  node.replaceChildren(...[...owners.entries()].sort().map(([t, n]) => el('span', { class: 'swatch' },
    [el('i', { style: { background: colorOf(t) } }), `${symbolOf(t)} ${displayName(t)} `, el('b', {}, `×${n}`)])),
    el('span', { class: 'swatch' }, [el('i', { style: { background: '#7b8698' } }), `unowned ×${unowned}`]),
    el('span', { class: 'swatch' }, '⚑ open auction'));
}
