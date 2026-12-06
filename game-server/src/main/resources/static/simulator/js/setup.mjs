// "New simulation" dialog. Defaults = competition day: 20 bots, a 40-store map, 2 stores per team,
// sequential auction; tick length, game length and round length are the organizers' estimates.
import { admin } from './api.mjs';
import { runSimulation } from './controller.mjs';
import { el, fmt, toast } from './dom.mjs';
import { botName, randomField } from './labels.mjs';

export const MAX_SEATS = 20;
export const BOT_PRESETS = {
  'Latest: ★ VB-12 vs VB-07..11 + GOAT · 20': { value_bidder_vb12: 4, value_bidder_dnq: 4, value_bidder_second: 2,
    value_bidder_afford: 2, value_bidder_plus_plus: 2, champion: 2, zoo_aggressive: 4 },
  'Latest: ★ VB-11 vs VB-07..10 + GOAT · 20': { value_bidder_dnq: 4, value_bidder_second: 3, value_bidder_afford: 3,
    value_bidder_startup: 2, value_bidder_plus_plus: 2, champion: 2, zoo_aggressive: 4 },
  'Timing A/B: ★ VB-12 vs VB-11 + GOAT · 20': { value_bidder_vb12: 6, value_bidder_dnq: 6, zoo_aggressive: 4,
    champion: 2, cpp_baseline: 2 },
  'Volume vs champion · 20': { volume: 4, champion: 4, value_bidder: 4, zoo_aggressive: 4, cpp_baseline: 4 },
  'Value bidder vs champions · 20': { value_bidder: 4, champion: 4, champion_matei: 4, cpp_baseline: 3,
    zoo_aggressive: 2, go_reference: 3 },
  'Champion A/B (matei vs main) · 20': { champion: 4, champion_matei: 4, cpp_baseline: 4, py_baseline: 2,
    zoo_aggressive: 3, go_reference: 3 },
  'Competition field · 20': { champion: 4, bid_live3: 4, cpp_baseline: 4, py_baseline: 4, zoo_aggressive: 4 },
  'War vs final snipe · 20': { bid_live3: 5, bid_live3_snipe: 5, champion: 5, cpp_baseline: 3, zoo_aggressive: 2 },
  'Bid models vs champion · 20': { bid_uniform: 3, bid_global: 3, bid_top2: 3, bid_live3: 3, bid_live3_snipe: 3,
    champion: 3, cpp_baseline: 2 },
  'Value bidder vs champion · 20': { value_bidder: 4, champion: 4, bid_live3: 3, cpp_baseline: 3, py_baseline: 3,
    zoo_aggressive: 3 },
  'Jump A/B: value bidder ± jump · 20': { value_bidder: 5, value_bidder_jump: 5, bid_live3: 4, champion: 3,
    zoo_aggressive: 3 },
  'Champion vs rivals · 7': { champion: 2, bid_live3: 1, cpp_baseline: 1, py_baseline: 1, zoo_aggressive: 2 },
  'X ideas vs champion · 20': { after_bid: 4, length_robust: 4, champion: 4, bid_live3: 4, zoo_aggressive: 4 },
  'X ideas · quick · 6': { after_bid: 2, length_robust: 2, champion: 2 },
  'Quick test · 4': { champion: 1, bid_live3: 1, cpp_baseline: 1, zoo_aggressive: 1 },
};
// the model under test (★) each preset is about; presets not listed here clear the star
export const PRESET_STAR = {
  'Latest: ★ VB-12 vs VB-07..11 + GOAT · 20': 'value_bidder_vb12',
  'Latest: ★ VB-11 vs VB-07..10 + GOAT · 20': 'value_bidder_dnq',
  'Timing A/B: ★ VB-12 vs VB-11 + GOAT · 20': 'value_bidder_vb12',
};
// "random field" buttons: ★ model x4 + GOAT x4 + 12 seats drawn from every other available bot
export const RANDOM_FIELDS = { '🎲 ★ VB-12 vs random field + GOAT': 'value_bidder_vb12',
  '🎲 ★ VB-11 vs random field + GOAT': 'value_bidder_dnq' };
export const GAME_PRESETS = {
  'Competition day': { playingTicks: 500, tickIntervalMs: 2000, auctionRoundDurationSeconds: 10 },
  'Longer game (600 ticks)': { playingTicks: 600, tickIntervalMs: 2000, auctionRoundDurationSeconds: 10 },
  'Short': { playingTicks: 60, tickIntervalMs: 1000, auctionRoundDurationSeconds: 4 },
};
const SPEEDS = [0.25, 0.5, 1, 2, 4, 10, 40];
const LIMITS = { playingTicks: [1, 100_000], tickIntervalMs: [500, 60_000], auctionRoundDurationSeconds: [1, 600], startingBalance: [1, 10_000_000] };
const LABELS = { playingTicks: 'Game length (ticks)', tickIntervalMs: 'Tick length (ms)',
  auctionRoundDurationSeconds: 'Auction round (s)', startingBalance: 'Starting cash' };

/** One bot type per seat, in catalog order (seat 1 = Team Alpha, …). */
export function expandSeats(counts, catalog) {
  const out = [];
  for (const b of catalog) for (let i = 0; i < (counts[b.id] ?? 0); i++) out.push(b.id);
  return out;
}

export function validate(cfg, seats) {
  const errors = [];
  if (!seats.length) errors.push('Add at least one bot.');
  if (seats.length > MAX_SEATS) errors.push(`At most ${MAX_SEATS} bots.`);
  for (const [k, [lo, hi]] of Object.entries(LIMITS)) {
    const v = Number(cfg[k]);
    if (!Number.isInteger(v) || v < lo || v > hi) errors.push(`${LABELS[k]}: a whole number from ${fmt.n(lo)} to ${fmt.n(hi)}.`);
  }
  return errors;
}

/** Seconds: auction ≤ one round per store; playing = ticks × tick length; both divided by the speed. */
export function estimate(cfg, storeCount, speed = 1) {
  const playingS = Number(cfg.playingTicks) * Number(cfg.tickIntervalMs) / 1000 / speed;
  const auctionS = storeCount ? storeCount * Number(cfg.auctionRoundDurationSeconds) / speed : null;
  return { playingS, auctionS };
}

let dialog, catalog = [], maps = [];
const form = {
  counts: { ...BOT_PRESETS['Latest: ★ VB-12 vs VB-07..11 + GOAT · 20'] }, star: 'value_bidder_vb12', mapId: null,
  ...GAME_PRESETS['Competition day'], startingBalance: null, mode: 'live', speed: 1,
};

export async function openSetup() {
  dialog ??= document.getElementById('setup');
  dialog.replaceChildren(el('div', { class: 'dlg-body' }, el('p', { class: 'muted' }, 'Loading bots and maps…')));
  if (!dialog.open) dialog.showModal();
  try {
    await admin.importMaps().catch(() => null);
    [catalog, maps] = await Promise.all([admin.catalog(), admin.maps()]);
  } catch (error) { toast(error.message); dialog.close(); return; }
  form.mapId ??= maps.find(m => m.storeCount === 40)?.id ?? maps[0]?.id ?? null;
  form.startingBalance ??= globalThis.GameConfiguration?.defaults?.startingBalance ?? 100_000;
  render();
}

const seats = () => expandSeats(form.counts, catalog.filter(b => b.available));

function render() {
  const s = seats();
  const num = key => el('label', { class: 'field' }, [el('span', {}, LABELS[key]),
    el('input', { type: 'number', value: form[key], min: LIMITS[key][0], max: LIMITS[key][1],
      oninput: e => { form[key] = e.target.value === '' ? '' : Number(e.target.value); summary(); } })]);
  const groups = [...new Set(catalog.map(b => b.group))];

  dialog.replaceChildren(el('form', { class: 'dlg-body', onsubmit: e => e.preventDefault() }, [
    el('header', { class: 'dlg-head' }, [el('h2', {}, 'New simulation'),
      el('button', { type: 'button', class: 'icon', 'aria-label': 'Close', onclick: () => dialog.close() }, '✕')]),
    el('p', { class: 'muted small' }, 'Defaults follow competition day: 20 teams, 40 stores, at most 2 stores per team, sequential auction. '
      + 'Tick length, game length and auction round length are the organizers\' estimates.'),

    el('section', {}, [
      el('h3', {}, ['Bots ', el('span', { class: 'count' + (s.length > MAX_SEATS ? ' bad' : '') }, `${s.length} / ${MAX_SEATS}`)]),
      el('div', { class: 'presets' }, [...Object.keys(BOT_PRESETS).map(name => el('button', { type: 'button',
        onclick: () => { form.counts = { ...BOT_PRESETS[name] }; form.star = PRESET_STAR[name] ?? null; render(); } }, name)),
        ...Object.entries(RANDOM_FIELDS).map(([name, star]) => el('button', { type: 'button',
          title: 'The ★ model x4 + Zoo aggressive (GOAT) x4 + 12 seats drawn at random from every other available bot; click again for a new draw',
          onclick: () => { form.star = star; form.counts = randomField(catalog.filter(b => b.available).map(b => b.id), star); render(); } }, name)),
        el('button', { type: 'button', class: 'ghost', onclick: () => { form.counts = {}; form.star = null; render(); } }, 'Clear')]),
      el('p', { class: 'muted small' }, ['☆ marks the model under test: it is shown as ★ in the standings, the team panel and the map. ',
        'Zoo aggressive is tagged (GOAT): the rival to beat.']),
      el('div', { class: 'bot-grid' }, groups.map(g => el('div', {}, [
        el('h4', {}, g),
        ...catalog.filter(b => b.group === g).map(b => el('div', { class: 'bot-row' + (b.available ? '' : ' off') + (form.star === b.id ? ' starred' : ''), title: b.description }, [
          el('span', {}, [
            el('button', { type: 'button', class: 'star' + (form.star === b.id ? ' on' : ''), 'aria-label': 'Model under test',
              title: form.star === b.id ? 'Model under test (click to clear)' : 'Mark as the model under test',
              onclick: () => { form.star = form.star === b.id ? null : b.id; render(); } }, form.star === b.id ? '★' : '☆'),
            botName({ bot: b.id, label: b.label }, form.star).replace(/^★ /, ''),
            b.warning ? el('span', { class: 'stale', title: b.warning }, '⚠ old build') : null]),
          b.available ? stepper(b.id) : el('small', { class: 'muted', title: b.missing }, 'not built'),
        ])),
      ]))),
    ]),

    el('section', {}, [
      el('h3', {}, 'Map & game'),
      el('div', { class: 'presets' }, Object.entries(GAME_PRESETS).map(([name, p]) => el('button', { type: 'button',
        class: Object.entries(p).every(([k, v]) => form[k] === v) ? 'on' : '',
        onclick: () => { Object.assign(form, p); render(); } }, name))),
      el('div', { class: 'fields' }, [
        el('label', { class: 'field wide' }, [el('span', {}, 'Map'),
          el('select', { onchange: e => { form.mapId = Number(e.target.value); summary(); } },
            maps.map(m => el('option', { value: m.id, selected: m.id === Number(form.mapId) },
              `${m.name} · ${m.storeCount} stores · ${m.zoneCount} zones`)))]),
        num('playingTicks'), num('tickIntervalMs'), num('auctionRoundDurationSeconds'), num('startingBalance'),
      ]),
    ]),

    el('section', {}, [
      el('h3', {}, 'Watching'),
      el('div', { class: 'modes' }, [
        mode('live', 'Live', 'Runs on its own at the chosen speed.'),
        mode('step', 'Step by step', 'The auction runs, then the game waits at tick 1; advance with Step.'),
      ]),
      el('div', { class: 'speed-row' }, [el('span', {}, 'Speed'),
        el('div', { class: 'seg' }, SPEEDS.map(v => el('button', { type: 'button', class: v === form.speed ? 'on' : '',
          onclick: () => { form.speed = v; render(); } }, `${v}×`)))]),
      el('p', { class: 'muted small' }, 'Pause and speed also apply to the auction; both can be changed from the top bar at any time.'),
    ]),

    el('footer', { class: 'dlg-foot' }, [el('div', { id: 'setup-summary' }),
      el('button', { type: 'button', class: 'primary big', id: 'setup-go', onclick: go }, 'Start simulation')]),
  ]));
  summary();

  function mode(id, label, help) {
    return el('label', { class: 'mode' + (form.mode === id ? ' on' : '') }, [
      el('input', { type: 'radio', name: 'mode', checked: form.mode === id, onchange: () => { form.mode = id; render(); } }),
      el('b', {}, label), el('small', {}, help)]);
  }
}

function summary() {
  const s = seats(), errors = validate(form, s), map = maps.find(m => m.id === Number(form.mapId));
  const e = estimate(form, map?.storeCount, form.speed);
  dialog.querySelector('#setup-summary')?.replaceChildren(errors.length
    ? el('div', { class: 'errors' }, errors.map(x => el('div', {}, x)))
    : el('div', { class: 'muted' }, `Auction up to ${fmt.duration(e.auctionS)} · playing ${fmt.duration(e.playingS)}`));
  const go = dialog.querySelector('#setup-go'); if (go) go.disabled = errors.length > 0;
}

function stepper(id) {
  const n = form.counts[id] ?? 0;
  const set = v => { form.counts[id] = Math.max(0, Math.min(MAX_SEATS, v)); render(); };
  return el('div', { class: 'stepper' }, [
    el('button', { type: 'button', disabled: n === 0, onclick: () => set(n - 1), 'aria-label': 'fewer' }, '−'),
    el('span', { class: n ? 'n' : 'n zero' }, String(n)),
    el('button', { type: 'button', onclick: () => set(n + 1), 'aria-label': 'more' }, '+'),
  ]);
}

async function go() {
  const s = seats();
  if (validate(form, s).length) return;
  const map = maps.find(m => m.id === Number(form.mapId));
  const config = { ...(globalThis.GameConfiguration?.defaults ?? {}),
    name: `${s.length} bots · ${map?.name ?? 'map'} · ${new Date().toLocaleTimeString()}`,
    mapId: map?.id ?? null, playingTicks: form.playingTicks, tickIntervalMs: form.tickIntervalMs,
    auctionRoundDurationSeconds: form.auctionRoundDurationSeconds, startingBalance: form.startingBalance,
    auctionStrategy: 'SEQUENTIAL', auctionMaxStoresPerTeam: 2 };
  dialog.close();
  try { await runSimulation({ config, seats: s, startPaused: form.mode === 'step', speed: form.speed, star: s.includes(form.star) ? form.star : null }); }
  catch (error) { toast(error.message); }
}
