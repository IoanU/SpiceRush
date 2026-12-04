// Simulation setup: GameInitRequest fields (same names, limits and defaults as the admin configuration).
import { admin } from './api.mjs';
import { state } from './state.mjs';
import { createAndPublish } from './controller.mjs';
import { el, fmt, toast } from './dom.mjs';

const PRESETS_KEY = 'spice-sim.presets';   // configuration only; never credentials
const base = () => ({ ...(globalThis.GameConfiguration?.defaults ?? {}) });
// [key, label, type, {min,max,step}] — limits from dto/GameInitRequest.java
const FIELDS = [
  ['name', 'Game name', 'text', {}], ['competitionLabel', 'Competition label (optional)', 'text', {}],
  ['startingBalance', 'Starting balance', 'number', { min: 1, max: 10_000_000 }],
  ['playingTicks', 'Playing ticks', 'number', { min: 1, max: 100_000 }],
  ['tickIntervalMs', 'Tick interval (ms)', 'number', { min: 500, max: 60_000 }],
  ['auctionRoundDurationSeconds', 'Auction round (s)', 'number', { min: 1, max: 600 }],
  ['auctionStrategy', 'Auction strategy', 'select', { options: ['SEQUENTIAL', 'ZONE_PARALLEL'] }],
  ['auctionMaxStoresPerTeam', 'Max stores / team', 'number', { min: 1 }],
  ['auctionMinBid', 'Min bid', 'number', { min: 1 }], ['auctionMaxBid', 'Max bid', 'number', { min: 1 }],
  ['auctionPollIntervalMs', 'Auction poll (ms)', 'number', { min: 1 }], ['auctionBidCooldownMs', 'Bid cooldown (ms)', 'number', { min: 0 }],
  ['contractCancelPenaltyPercent', 'Cancel penalty %', 'number', { min: 0, max: 100 }],
  ['maxContractDurationFraction', 'Max contract duration (fraction)', 'number', { min: 0, max: 1, step: 0.01 }],
  ['demandPerCustomer', 'Demand per customer', 'number', { min: 0, step: 0.01 }],
  ['demandElasticityK', 'Demand elasticity k', 'number', { min: 0, step: 0.01 }],
  ['initialRating', 'Initial rating', 'number', { min: 0, step: 0.1 }], ['minRating', 'Min rating', 'number', { min: 0, step: 0.1 }],
  ['maxRating', 'Max rating', 'number', { min: 0, step: 0.1 }], ['fulfillmentTarget', 'Fulfillment target', 'number', { min: 0, max: 1, step: 0.01 }],
  ['fulfillmentRewardScale', 'Fulfillment reward', 'number', { min: 0, step: 0.001 }],
  ['stockoutPenaltyScale', 'Stockout penalty', 'number', { min: 0, step: 0.001 }],
  ['ratingDeltaScale', 'Rating delta scale', 'number', { min: 0, step: 0.001 }],
  ['publicStoreVisibility', 'Public store visibility', 'bool', {}], ['exposeQueuedDemand', 'Expose queued demand', 'bool', {}],
  ['spectatorPriceVisibility', 'Spectator sees prices', 'bool', {}], ['playerStoreRevenueVisibility', 'Players see store revenue', 'bool', {}],
  ['playerStoreRevenueSummaryVisibility', 'Players see revenue summary', 'bool', {}],
  ['playerSupplierAssociationsVisibility', 'Players see supplier links', 'bool', {}],
];
const BASIC = new Set(['name', 'competitionLabel', 'startingBalance', 'playingTicks', 'tickIntervalMs',
  'auctionRoundDurationSeconds', 'auctionStrategy', 'auctionMaxStoresPerTeam']);

let maps = [], teams = [], root;

export async function mountSetup(container) {
  root = container;
  [maps, teams] = await Promise.all([admin.maps().catch(() => []), admin.teams().catch(() => [])]);
  render(base());
}

function input([key, label, type, opt], value) {
  let field;
  if (type === 'select') field = el('select', { name: key }, opt.options.map(o => el('option', { value: o, selected: o === value }, o)));
  else if (type === 'bool') return el('label', {}, [el('input', { type: 'checkbox', name: key, checked: !!value }), ' ' + label]);
  else field = el('input', { name: key, type, value: value ?? '', min: opt.min, max: opt.max, step: opt.step ?? (type === 'number' ? 1 : undefined) });
  return el('label', { class: key === 'name' ? 'wide' : '' }, [label, field]);
}

function render(config) {
  const selected = new Set(config.participatingTeamIds ?? []);
  const players = teams.filter(t => t.name !== 'Spectator');
  root.replaceChildren(
    el('div', { class: 'row' }, [
      el('button', { onclick: () => render(base()) }, 'Load practice defaults'),
      presetPicker(), el('button', { onclick: savePreset }, 'Save preset'),
    ]),
    el('form', { id: 'setup-form', onsubmit: submit, oninput: updateEstimate }, [
      el('div', { class: 'form-grid' }, [
        ...FIELDS.filter(f => BASIC.has(f[0])).map(f => input(f, config[f[0]])),
        el('label', { class: 'wide' }, ['Map', el('select', { name: 'mapId', onchange: onMapChange }, [
          el('option', { value: '' }, 'Default map (server)'),
          ...maps.map(m => el('option', { value: m.id, selected: String(m.id) === String(config.mapId) },
            `${m.name} — ${m.storeCount} stores, ${m.zoneCount} zones`))])]),
      ]),
      el('details', {}, [el('summary', {}, 'Demand, rating, contract and visibility parameters'),
        el('div', { class: 'form-grid' }, FIELDS.filter(f => !BASIC.has(f[0])).map(f => input(f, config[f[0]])))]),
      el('h3', {}, `Participating teams (${players.length})`),
      el('div', { class: 'row' }, [
        el('button', { type: 'button', onclick: () => checkAll(true) }, 'All'),
        el('button', { type: 'button', onclick: () => checkAll(false) }, 'None'),
        el('button', { type: 'button', onclick: reloadTeams }, 'Reload'),
      ]),
      el('div', { class: 'form-grid' }, players.map(t => el('label', {}, [
        el('input', { type: 'checkbox', class: 'team-pick', value: t.id, checked: selected.size ? selected.has(t.id) : true }),
        ` ${t.displayName || t.name} `, el('span', { class: 'muted' }, `#${t.id}`)]))),
      el('p', { id: 'estimate', class: 'note' }),
      el('p', { class: 'note' }, 'Lifecycle: Create → draft + publish (LOBBY) → bots connect → Start auction → PLAYING starts automatically after the last round → FINISHED.'),
      el('div', { class: 'row' }, [el('button', { type: 'submit', class: 'primary', id: 'btn-create' }, 'Create & publish'),
        el('span', { id: 'setup-error', class: 'error' })]),
    ]));
  updateEstimate();
}

function form() { return root.querySelector('#setup-form'); }
function checkAll(on) { root.querySelectorAll('.team-pick').forEach(c => { c.checked = on; }); updateEstimate(); }
async function reloadTeams() { teams = await admin.teams(); render(read()); }
async function onMapChange(e) {
  const id = e.target.value; if (!id) return;
  try {   // maps generated by the organizers' tool carry their own game configuration
    const cfg = await admin.mapConfiguration(id);
    render({ ...read(), ...cfg, mapId: Number(id) });
    toast('Loaded the map\'s saved game configuration');
  } catch { /* maps without a saved configuration keep the current values */ }
}

export function read() {
  const f = form(), out = {};
  for (const [key, , type] of FIELDS) {
    const node = f.elements[key];
    if (type === 'bool') out[key] = node.checked;
    else if (type === 'number') out[key] = node.value === '' ? null : Number(node.value);
    else out[key] = node.value.trim() || null;
  }
  out.mapId = f.elements.mapId.value ? Number(f.elements.mapId.value) : null;
  out.participatingTeamIds = [...root.querySelectorAll('.team-pick:checked')].map(c => Number(c.value));
  return out;
}

export function validate(c) {
  const errors = [];
  if (!c.name) errors.push('name is required');
  for (const [key, label, type, opt] of FIELDS) {
    if (type !== 'number' || c[key] == null) continue;
    if (!Number.isFinite(c[key])) errors.push(`${label}: not a number`);
    if (opt.min != null && c[key] < opt.min) errors.push(`${label} ≥ ${opt.min}`);
    if (opt.max != null && c[key] > opt.max) errors.push(`${label} ≤ ${opt.max}`);
  }
  for (const k of ['startingBalance', 'playingTicks', 'tickIntervalMs', 'auctionRoundDurationSeconds'])
    if (c[k] == null) errors.push(`${k} is required`);
  if (!c.participatingTeamIds.length) errors.push('select at least one team');
  return errors;
}

/** Upper bound of the auction phase: sequential = one round per store; parallel = one round per zone batch (≥ 1 store each). */
export function estimate(c, storeCount) {
  const rounds = storeCount ?? null;
  const auctionS = rounds == null ? null : rounds * (c.auctionRoundDurationSeconds + 0.5);
  const playingS = c.playingTicks * c.tickIntervalMs / 1000;
  return { auctionS, playingS, totalS: auctionS == null ? null : auctionS + playingS };
}
function updateEstimate() {
  const c = read(), node = root.querySelector('#estimate');
  const map = maps.find(m => m.id === c.mapId);
  const e = estimate(c, map?.storeCount ?? (c.mapId == null ? 24 : null));
  node.textContent = `Estimated duration: playing ${fmt.duration(e.playingS)}` +
    (e.auctionS == null ? '' : ` + auction ≤ ${fmt.duration(e.auctionS)} (${c.auctionStrategy === 'ZONE_PARALLEL' ? 'parallel rounds are shorter' : 'one round per store'})` +
      ` ≈ ${fmt.duration(e.totalS)} total`);
}

async function submit(event) {
  event.preventDefault();
  const c = read(), errors = validate(c), out = root.querySelector('#setup-error');
  out.textContent = errors.join('; ');
  if (errors.length) return;
  const body = Object.fromEntries(Object.entries(c).filter(([, v]) => v !== null && v !== ''));
  root.querySelector('#btn-create').disabled = true;
  try {
    const id = await createAndPublish(body);
    toast(`Game ${id} published — waiting for bots in the lobby`);
    document.querySelector('[data-tab="roster"]').click();
  } catch (error) { out.textContent = error.message; }
  finally { root.querySelector('#btn-create').disabled = false; }
}

function presets() { try { return JSON.parse(localStorage.getItem(PRESETS_KEY) || '{}'); } catch { return {}; } }
function presetPicker() {
  const all = presets();
  return el('select', { onchange: e => { const p = presets()[e.target.value]; if (p) render(p); e.target.value = ''; } },
    [el('option', { value: '' }, `Presets (${Object.keys(all).length})`), ...Object.keys(all).map(n => el('option', { value: n }, n))]);
}
function savePreset() {
  const name = prompt('Preset name'); if (!name) return;
  const all = presets(); all[name] = read();
  try { localStorage.setItem(PRESETS_KEY, JSON.stringify(all)); } catch { toast('Browser storage unavailable'); }
  render(read());
}
export { state };
