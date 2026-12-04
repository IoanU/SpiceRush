// "New simulation" dialog: map, bots (count per bot type), game length/speed, start mode → runSimulation().
import { admin } from './api.mjs';
import { runSimulation } from './controller.mjs';
import { el, fmt, toast } from './dom.mjs';

export const MAX_SEATS = 20;
export const PRESETS = {
  'Quick test · 4 bots': { champion: 1, zoo_aggressive: 1, zoo_undercut: 1, go_reference: 1 },
  'Champion vs zoo · 7 bots': { champion: 1, zoo_aggressive: 1, zoo_passive: 1, zoo_undercut: 1, zoo_premium: 1, zoo_go: 1, zoo_random: 1 },
  'Final day · 20 bots': { champion: 2, cpp_baseline: 2, py_baseline: 2, go_reference: 2, zoo_aggressive: 2, zoo_passive: 2,
    zoo_undercut: 2, zoo_premium: 2, zoo_go: 2, zoo_random: 2 },
};
const SPEEDS = [0.25, 0.5, 1, 2, 4];
const LIMITS = { playingTicks: [1, 100_000], tickIntervalMs: [500, 60_000], auctionRoundDurationSeconds: [1, 600], startingBalance: [1, 10_000_000] };

/** One bot type id per seat, in catalog order (seat 1 = Team Alpha, …). */
export function expandSeats(counts, catalog) {
  const out = [];
  for (const b of catalog) for (let i = 0; i < (counts[b.id] ?? 0); i++) out.push(b.id);
  return out;
}

export function validate(cfg, seats) {
  const errors = [];
  if (!seats.length) errors.push('Add at least one bot.');
  if (seats.length > MAX_SEATS) errors.push(`At most ${MAX_SEATS} bots (the competition has 20 teams).`);
  for (const [k, [lo, hi]] of Object.entries(LIMITS)) {
    const v = Number(cfg[k]);
    if (!Number.isInteger(v) || v < lo || v > hi) errors.push(`${LABELS[k]} must be a whole number between ${fmt.n(lo)} and ${fmt.n(hi)}.`);
  }
  return errors;
}
const LABELS = { playingTicks: 'Game length (ticks)', tickIntervalMs: 'Tick length (ms)',
  auctionRoundDurationSeconds: 'Auction round (s)', startingBalance: 'Starting cash' };

/** Upper bounds in seconds: auction ≤ one round per store; playing = ticks × interval / speed. */
export function estimate(cfg, storeCount, speed = 1) {
  const playingS = Number(cfg.playingTicks) * Number(cfg.tickIntervalMs) / 1000 / speed;
  const auctionS = storeCount ? storeCount * Number(cfg.auctionRoundDurationSeconds) : null;
  return { playingS, auctionS, totalS: auctionS == null ? null : auctionS + playingS };
}

let dialog, catalog = [], maps = [];
const form = {
  counts: { ...PRESETS['Quick test · 4 bots'] }, mapId: null,
  playingTicks: 100, tickIntervalMs: 1000, auctionRoundDurationSeconds: 2, startingBalance: null,
  mode: 'live', speed: 1,
};

export async function openSetup() {
  dialog ??= document.getElementById('setup');
  dialog.replaceChildren(el('div', { class: 'dlg-body' }, el('p', { class: 'muted' }, 'Loading bots and maps…')));
  if (!dialog.open) dialog.showModal();
  try {
    await admin.importMaps().catch(() => null);   // competition-shape maps from workflow/maps (once)
    [catalog, maps] = await Promise.all([admin.catalog(), admin.maps()]);
  } catch (error) { toast(error.message); dialog.close(); return; }
  form.mapId ??= maps.find(m => m.name.startsWith('final20'))?.id ?? maps[0]?.id ?? null;
  form.startingBalance ??= globalThis.GameConfiguration?.defaults?.startingBalance ?? 100_000;
  render();
}

function seats() { return expandSeats(form.counts, catalog.filter(b => b.available)); }

function render() {
  const s = seats(), map = maps.find(m => m.id === Number(form.mapId));
  const est = estimate(form, map?.storeCount, form.speed);
  const errors = validate(form, s);
  const num = (key, label, hint) => el('label', { class: 'field' }, [
    el('span', {}, label),
    el('input', { type: 'number', value: form[key], min: LIMITS[key][0], max: LIMITS[key][1],
      oninput: e => { form[key] = e.target.value === '' ? '' : Number(e.target.value); renderSummary(); } }),
    hint ? el('small', {}, hint) : null]);

  const groups = [...new Set(catalog.map(b => b.group))];
  dialog.replaceChildren(el('form', { class: 'dlg-body', method: 'dialog', onsubmit: e => e.preventDefault() }, [
    el('header', { class: 'dlg-head' }, [el('h2', {}, 'New simulation'),
      el('button', { type: 'button', class: 'icon', title: 'Close', onclick: () => dialog.close() }, '✕')]),

    el('section', {}, [
      el('h3', {}, ['1 · Bots ', el('span', { class: 'count' + (s.length > MAX_SEATS ? ' bad' : '') }, `${s.length} / ${MAX_SEATS}`)]),
      el('div', { class: 'presets' }, Object.keys(PRESETS).map(name => el('button', { type: 'button',
        onclick: () => { form.counts = { ...PRESETS[name] }; render(); } }, name)).concat(
        el('button', { type: 'button', class: 'ghost', onclick: () => { form.counts = {}; render(); } }, 'Clear'))),
      el('div', { class: 'bot-grid' }, groups.map(g => el('div', { class: 'bot-group' }, [
        el('h4', {}, g),
        ...catalog.filter(b => b.group === g).map(b => el('div', { class: 'bot-row' + (b.available ? '' : ' off'),
          title: b.available ? b.description : `${b.description} — ${b.missing}` }, [
          el('span', { class: 'bot-name' }, [b.label, b.warning ? el('span', { class: 'stale', title: b.warning }, ' ⚠ old build') : null]),
          b.available ? stepper(b.id) : el('small', { class: 'muted' }, 'not built'),
        ])),
      ]))),
    ]),

    el('section', {}, [
      el('h3', {}, '2 · Map & game'),
      el('div', { class: 'fields' }, [
        el('label', { class: 'field wide' }, [el('span', {}, 'Map'),
          el('select', { onchange: e => { form.mapId = Number(e.target.value); render(); } },
            maps.map(m => el('option', { value: m.id, selected: m.id === Number(form.mapId) },
              `${m.name} — ${m.storeCount} stores, ${m.zoneCount} zones`)))]),
        num('playingTicks', 'Game length (ticks)'),
        num('tickIntervalMs', 'Tick length (ms)', 'min 500'),
        num('auctionRoundDurationSeconds', 'Auction round (s)', 'one round per store'),
        num('startingBalance', 'Starting cash'),
      ]),
    ]),

    el('section', {}, [
      el('h3', {}, '3 · How to watch'),
      el('div', { class: 'modes' }, [
        mode('live', 'Live', 'Ticks run on their own at the chosen speed.'),
        mode('step', 'Step by step', 'The game pauses at the first tick; advance with Step.'),
      ]),
      el('div', { class: 'speed-row' }, [el('span', {}, 'Speed'),
        el('div', { class: 'seg' }, SPEEDS.map(v => el('button', { type: 'button', class: v === form.speed ? 'on' : '',
          onclick: () => { form.speed = v; render(); } }, `${v}×`)))]),
      el('p', { class: 'muted small' }, 'Pause, step and speed apply to the playing phase and can be changed at any time from the top bar.'),
    ]),

    el('footer', { class: 'dlg-foot' }, [
      el('div', { id: 'setup-summary' }),
      el('button', { type: 'button', class: 'primary big', id: 'setup-go', disabled: errors.length > 0, onclick: go }, '▶ Start simulation'),
    ]),
  ]));
  renderSummary();

  function mode(id, label, help) {
    return el('label', { class: 'mode' + (form.mode === id ? ' on' : '') }, [
      el('input', { type: 'radio', name: 'mode', checked: form.mode === id, onchange: () => { form.mode = id; render(); } }),
      el('b', {}, label), el('small', {}, help)]);
  }
  function renderSummary() {
    const sx = seats(), errs = validate(form, sx), e = estimate(form, map?.storeCount, form.speed);
    const box = dialog.querySelector('#setup-summary'); if (!box) return;
    box.replaceChildren(errs.length
      ? el('div', { class: 'errors' }, errs.map(x => el('div', {}, x)))
      : el('div', { class: 'muted' }, `${sx.length} bots · auction up to ${fmt.duration(e.auctionS)} · play ≈ ${fmt.duration(e.playingS)}`
        + (form.mode === 'step' ? ' (paused, you step)' : '')));
    const btn = dialog.querySelector('#setup-go'); if (btn) btn.disabled = errs.length > 0;
  }
  void est;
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
    name: `Sim ${new Date().toLocaleTimeString()} · ${s.length} bots · ${map?.name ?? 'map'}`,
    mapId: map?.id ?? null, playingTicks: form.playingTicks, tickIntervalMs: form.tickIntervalMs,
    auctionRoundDurationSeconds: form.auctionRoundDurationSeconds, startingBalance: form.startingBalance,
    auctionStrategy: 'SEQUENTIAL' };
  delete config.participatingTeamIds;
  dialog.close();
  try { await runSimulation({ config, seats: s, startPaused: form.mode === 'step', speed: form.speed }); }
  catch (error) { toast(error.message); }
}
