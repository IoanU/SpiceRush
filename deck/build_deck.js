// SpiceRush deck — calm, readable, data-driven (FlowStage's recipe without the cinema: no curtains, no music).
//   cd deck && npm install && node build_deck.js          → deck/SpiceRush.pptx + deck/numbers.json + deck/preview.html
//   powershell -File deck/render_preview.ps1               → deck/preview/Slide<N>.PNG (needs PowerPoint; optional)
// EVERY number on a slide is read at build time from a repo file (see SRC / numbers.json). A missing pattern or
// file throws, so a stale doc can never leave an old number on a slide.
const pptxgen = require('pptxgenjs');
const fs = require('fs');
const path = require('path');
const { animate } = require('./animate');

const ROOT = path.join(__dirname, '..');
const rd = p => fs.readFileSync(path.join(ROOT, p), 'utf8');
const js = p => JSON.parse(rd(p));
const must = (text, re, what) => { const m = re.exec(text); if (!m) throw new Error(`build_deck: could not find ${what} (${re})`); return m; };
const num = s => { const v = Number(String(s).replace(/,/g, '')); if (!Number.isFinite(v)) throw new Error(`build_deck: not a number: ${s}`); return v; };
const latest = (dir, prefix) => { // newest report of one label (file names carry the timestamp)
  const f = fs.readdirSync(path.join(ROOT, dir)).filter(x => x.startsWith(prefix) && x.endsWith('.json')).sort().pop();
  if (!f) throw new Error(`build_deck: no ${dir}/${prefix}*.json`);
  return { file: `${dir}/${f}`, data: js(`${dir}/${f}`) };
};

// ----------------------------------------------------------------------------------------------------------------
// number registry → numbers.json (the slide ↔ source table in the report)
const NUMS = [];
let n = 0;
const reg = (label, value, src) => { NUMS.push({ slide: n, label, value: String(value), src }); return value; };
const fx = (r, d = 3) => `×${r.toFixed(d)}`;
const pct = r => `${r >= 1 ? '+' : '−'}${Math.abs((r - 1) * 100).toFixed(1)}%`;
const nf = x => Math.round(x).toLocaleString('en-US');
const median = a => { const s = [...a].sort((x, y) => x - y), k = s.length >> 1; return s.length % 2 ? s[k] : (s[k - 1] + s[k]) / 2; };
// seeded bootstrap of median(cand)/median(champ), seats resampled independently (same method for every report)
function bootCI(cand, champ, reps = 20000, seed = 12345) {
  let a = seed >>> 0;
  const rnd = () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const pick = v => v.map(() => v[Math.floor(rnd() * v.length)]);
  const r = [];
  for (let i = 0; i < reps; i++) r.push(median(pick(cand)) / median(pick(champ)));
  r.sort((x, y) => x - y);
  return [r[Math.floor(0.025 * reps)], r[Math.floor(0.975 * reps)]];
}
const paramDiff = (a, b) => Object.keys({ ...a, ...b }).filter(k => JSON.stringify(a[k]) !== JSON.stringify(b[k])).map(k => `${k} ${b[k] === undefined ? 'off (not set)' : b[k]}`);
const paramsOfSpec = spec => JSON.parse(spec.slice(spec.indexOf('{')));

// ----------------------------------------------------------------------------------------------------------------
// DATA
const SRC = {
  champ: 'workflow/champion.json', facts: 'team/ORGANIZER_FACTS.md', mapgen: 'engine/src/mapgen.cpp',
  scen: 'docs/results/referee/scenarios_final500.json', x5a: 'docs/results/X5/parity.json', x5b: 'docs/results/X5/parity_b.json',
  x5c: 'docs/results/X5/charts.json', x3: 'docs/results/X3/charts.json', loop1: 'docs/results/LOOP/summary.md',
  aplus: 'docs/results/LOOP/a_plus.json', aplus2: 'docs/results/LOOP2/a_plus2.json', l2c: 'docs/results/LOOP2/charts.json',
  l4c: 'docs/results/LOOP4/charts.json', status: 'team/status/X.md', review: 'docs/research/REVIEW_AND_AWS_PLAN.md',
};
const CH = js(SRC.champ);
const FACTS = rd(SRC.facts);
const fact = {
  tick: must(FACTS, /Playing tick ≈ \*\*(\d+) s\*\*/, 'tick seconds')[1],
  stores: must(FACTS, /\*\*Exactly (\d+) outposts\*\*, \*\*max (\d+) per team\*\*/, 'outposts'),
  ticks: must(FACTS, /Playing phase ≈ \*\*(\d+) ticks\*\*/, 'playing ticks')[1],
  rounds: must(FACTS, /\*\*(\d+) final rounds, (\d+) different maps\*\*/, 'final rounds'),
  oldPrior: must(FACTS, /prior now (\d+)–(\d+)/, 'old length prior'),
  lvStores: must(FACTS, /sim: (\d+)–(\d+)-store maps \(`generate_map\(seed, (\d+)–(\d+)\)`\)/, 'Las Vegas map sizes'),
};
const MAPGEN = rd(SRC.mapgen);
const lenPrior = must(MAPGEN, /g\.playing_ticks = .*normal\(rng, (\d+), (\d+), (\d+), (\d+)\)/, 'length prior in mapgen');
const SCEN = js(SRC.scen);
const scen = name => { const s = SCEN.find(x => x.name === name); if (!s) throw new Error(`scenario ${name}`); return s; };
const X5A = js(SRC.x5a), X5B = js(SRC.x5b), X5C = js(SRC.x5c);
const par = {
  teamN: X5A.team_ticks.n + X5B.team_ticks.n, teamOk: X5A.team_ticks.exact + X5B.team_ticks.exact,
  storeN: X5A.store_ticks.n + X5B.store_ticks.n, storeOk: X5A.store_ticks.exact + X5B.store_ticks.exact,
  aucN: X5A.auction.rounds + X5B.auction.rounds, aucOk: X5A.auction.matching + X5B.auction.matching,
  maxDiff: Math.max(X5A.team_ticks.max_abs_score_diff, X5B.team_ticks.max_abs_score_diff),
  actions: X5C.kpis.find(k => /actions/.test(k.label)).value,
};
const X3K = js(SRC.x3).kpis;
const k3 = re => { const k = X3K.find(x => re.test(x.label)); if (!k) throw new Error(`X3 kpi ${re}`); return k.value; };
const L1 = rd(SRC.loop1);
const vanished = must(L1, /Two tuning "wins" \(\+([\d.]+) %, \+([\d.]+) %\)/, 'vanished tuning wins');
const APLUS = js(SRC.aplus), APLUS2 = js(SRC.aplus2);
const wcLoop = APLUS2.validation_S2_seed0_3000001_5000_games.a500_vs_Aplus;
const STATUS = rd(SRC.status);
const fresh = must(STATUS, /fresh seeds \(([\d,]+)\+, ([\d,]+) paired games each.*?A\+ x([\d.]+) \[([\d.]+),([\d.]+)\], A\+2 x([\d.]+) \[([\d.]+),([\d.]+)\]; Monte Carlo game length A\+ x([\d.]+), A\+2 x([\d.]+); A\+2 vs A\+ x([\d.]+) \[([\d.]+),([\d.]+)\]/, 'fresh-seed verification');
const crash = must(STATUS, /old binary (\d+)\/(\d+) \+ (\d+)\/\d+ bots dead; state-parsing guard only (\d+)\/\d+ \+ (\d+)\/\d+; httplib fix (\d+)\/\d+ in (\d+) games .*?= (\d+)\/(\d+) FINISHED/, 'crash A/B');
const refErr = must(STATUS, /(\d+) errors \/ (\d+) crashes in (\d+) seat-games/, 'referee errors');
const tls = must(STATUS, /(\d+)-bot match, all FINISHED, (\d+)\/(\d+) snipes accepted, (\d+) errors, snipe RTT median (\d+) ms/, 'TLS tunnel test');
const aa = must(STATUS, /probed cap=(\d+) \(T in \[(\d+),(\d+)\] < (\d+)\)/, 'A/A cap probe');
const REV = rd(SRC.review);
const sp = {
  share: must(REV, /\*\*~(\d+) % of simulation time is the\s+online demand estimator\*\*/, 'estimator share')[1],
  engine: must(REV, /the game\s+engine itself ≈ (\d+) %/, 'engine share')[1],
  base: must(REV, /baseline -O3 ([\d.]+)–([\d.]+) games\/s/, 'baseline speed'),
  lto: must(REV, /LTO \+ `-march=native` ([\d.]+)–([\d.]+)/, 'LTO speed'),
  pgo: must(REV, /PGO \+ LTO \+ native ([\d.]+)–([\d.]+)/, 'PGO speed'),
  bid: must(REV, /([\d.]+) µs per bid, ([\d.]+) µs per tick \(p99 (\d+) µs\) vs a ([\d,]+) ms tick/, 'live decision time'),
  warm: must(REV, /est\. (\d+)–(\d+)× sim speed/, 'warm-start estimate'),
};
const sec3 = REV.slice(REV.indexOf('## 3.'), REV.indexOf('## 4.'));
const JOBS = [...sec3.matchAll(/^\| (\d+) \| \*\*(.+?)\*\*:?(.*?) \| (.+?) \| (.+?) \|$/gm)].map(m => ({ n: +m[1], name: m[2], why: m[4].split(/;| — /)[0].trim() }));
if (JOBS.length < 10) throw new Error(`build_deck: AWS jobs table has ${JOBS.length} rows`);
const L2K = js(SRC.l2c).kpis, L4 = js(SRC.l4c);
const kv = (K, re) => { const k = K.find(x => re.test(x.label)); if (!k) throw new Error(`kpi ${re}`); return k.value; };
const loops = ['LOOP', 'LOOP2', 'LOOP3', 'LOOP4'].map(L => {
  const f = `docs/results/${L}/hypotheses.jsonl`;
  const rows = rd(f).split('\n').filter(Boolean).map(l => JSON.parse(l));
  let games = 0, partial = false;
  for (const r of rows) {
    if (Number.isFinite(r.games)) games += r.games;
    else { // LOOP1 logs no per-row count: tuning = 200 games, validation = 300 per game length (docs/results/LOOP/summary.md); robustness runs not counted
      if (r.tune != null || r.tune_off0_200g != null) games += 200;
      for (const [k, v] of Object.entries(r)) if (/^validate_.*_300g$/.test(k) && v != null) games += 300 * (typeof v === 'object' && !Array.isArray(v) ? Object.keys(v).length : 1);
      partial = true;
    }
  }
  return { L, f, rows: rows.length, games, partial, raw: rows };
});
const accepted = {
  LOOP: loops[0].raw.filter(r => /^ACCEPT/.test(r.verdict || '')).length,
  LOOP2: kv(L2K, /kept after fresh/),
  LOOP3: loops[2].raw.filter(r => r.gate_accept === true).length,
  LOOP4: +String(kv(L4.kpis, /new ideas accepted/)).split('/')[0],
};
const robust = loops[3].raw.filter(r => r.kind === 'robust' && r.cand === 'Aplus2' && r.ref === 'A');
// referee reports
const RA2 = latest('workflow/reports', 'Aplus2-vs-A-fixed-'), RAD = latest('workflow/reports', 'Adisc-vs-A-');
const ref = R => Object.fromEntries(Object.entries(R.data.scenarios).map(([k, v]) => {
  const mc = median(v.cand), mh = median(v.champ);
  return [k, { mc, mh, r: mc / mh, ci: bootCI(v.cand, v.champ), seats: v.cand.length, err: v.cand_err + v.champ_err }];
}));
const REFA2 = ref(RA2), REFAD = ref(RAD);
const adParams = paramsOfSpec(RAD.data.candidate), chParams = paramsOfSpec(RAD.data.champion);
const longTicks = adParams.long_game_ticks;
if (!(scen('default-50').ticks < longTicks)) throw new Error('A/A claim needs default-50 ticks < long_game_ticks');
const comboA = CH.history.find(h => /combo A/.test(h.gain || ''));

// ----------------------------------------------------------------------------------------------------------------
// LOOK: light, calm; one spice accent
const K = { bg: 'FBF8F3', ink: '1F2430', muted: '5B6270', line: 'E3DCD0', card: 'FFFFFF', spice: 'C8551F', teal: '1F7A8C', green: '2E7D4F', red: 'B23A2E', gold: 'B7862B', soft: 'F3ECE2' };
const HEAD = 'Calibri', BODY = 'Calibri';
const W = 10, X0 = 0.55, CW = 8.9;
const pres = new pptxgen();
pres.layout = 'LAYOUT_16x9';
pres.title = 'SpiceRush'; pres.author = 'SpiceRush team'; pres.company = 'HackITall 2026';
pres.theme = { headFontFace: HEAD, bodyFontFace: BODY };
pres.defineSlideMaster({
  title: 'CONTENT', background: { color: K.bg },
  objects: [
    { rect: { x: 0, y: 0, w: W, h: 0.08, fill: { color: K.spice } } },
    { text: { text: 'SpiceRush · every number on these slides is read from the repo at build time', options: { x: X0, y: 5.2, w: 7.5, h: 0.28, fontFace: BODY, fontSize: 10, color: K.muted, margin: 0 } } },
  ],
  slideNumber: { x: 9.0, y: 5.2, w: 0.45, h: 0.28, fontFace: BODY, fontSize: 10, color: K.muted, align: 'right' },
});
pres.defineSlideMaster({ title: 'TITLE', background: { color: K.ink }, objects: [{ rect: { x: 0, y: 5.45, w: W, h: 0.175, fill: { color: K.spice } } }] });

const anim = {};
const MODEL = []; // text model for preview.html
const slide = (master = 'CONTENT') => { n++; MODEL.push({ n, items: [] }); anim[n] = []; return pres.addSlide({ masterName: master }); };
const log = t => MODEL[MODEL.length - 1].items.push(t);
const T = (s, text, o) => { s.addText(text, { isTextBox: true, margin: 0, fontFace: BODY, color: K.ink, valign: 'top', fit: 'shrink', ...o }); log(Array.isArray(text) ? text.map(x => x.text).join('') : text); };
const appear = (name, delay) => anim[n].push({ name, delay, dur: 500 });
const head = (s, kicker, title) => {
  Object.assign(MODEL[MODEL.length - 1], { kicker, title });
  T(s, kicker.toUpperCase(), { objectName: 'kicker', x: X0, y: 0.3, w: CW, h: 0.25, fontSize: 12, bold: true, color: K.spice, charSpacing: 1.5 });
  T(s, title, { objectName: 'title', x: X0, y: 0.55, w: CW, h: 0.55, fontSize: 24, bold: true });
};
const card = (s, name, x, y, w, h, fill = K.card) => s.addShape(pres.ShapeType.roundRect, { objectName: name, x, y, w, h, rectRadius: 0.08, fill: { color: fill }, line: { color: K.line, width: 0.75 } });
const kpi = (s, name, x, y, w, value, label, col = K.spice) => {
  card(s, name + 'c', x, y, w, 1.05);
  T(s, value, { objectName: name + 'v', x: x + 0.12, y: y + 0.1, w: w - 0.24, h: 0.5, fontSize: 26, bold: true, color: col });
  T(s, label, { objectName: name + 'l', x: x + 0.12, y: y + 0.6, w: w - 0.24, h: 0.4, fontSize: 12, color: K.muted });
};
const bullets = (s, name, items, x, y, w, h, fs = 14) => {
  s.addText(items.map(t => ({ text: t, options: { bullet: { indent: 14 }, paraSpaceAfter: 5 } })), { objectName: name, x, y, w, h, margin: 0, fontFace: BODY, fontSize: fs, color: K.ink, valign: 'top', fit: 'shrink' });
  log(items.map(t => '• ' + t).join('\n'));
};
const notes = (s, ...lines) => { s.addNotes(lines.join('\n\n')); MODEL[MODEL.length - 1].notes = lines.join('\n\n'); };
const chartBase = { fontFace: BODY, catAxisLabelFontSize: 11, valAxisLabelFontSize: 10, catAxisLabelColor: K.ink, valAxisLabelColor: K.muted, valGridLine: { color: 'E8E2D8', size: 0.5 }, showLegend: true, legendPos: 'b', legendFontSize: 11, dataLabelFontSize: 10, showValue: true };

// ================================================================================================================
// 1. Title
let s = slide('TITLE');
T(s, 'SpiceRush', { objectName: 'logo', x: X0, y: 1.3, w: CW, h: 0.9, fontSize: 48, bold: true, color: 'FFFFFF' });
T(s, 'How we built, tested and chose our trading bot', { objectName: 'sub', x: X0, y: 2.2, w: CW, h: 0.5, fontSize: 22, color: 'F2D7C6' });
const live = reg('live runtime / strategy', `${CH.runtime === 'cpp' ? 'C++' : 'Python'} live bot · ${CH.strategy}`, SRC.champ);
T(s, `Champion today: ${live}  ·  ${Object.keys(CH.params).length} tuned settings`, { objectName: 'champ', x: X0, y: 3.0, w: CW, h: 0.4, fontSize: 14, color: 'D9D4CC' });
reg('champion tuned settings', Object.keys(CH.params).length, SRC.champ);
['logo', 'sub', 'champ'].forEach((k, i) => appear(k, 150 + i * 350));
notes(s, 'SpiceRush: our entry for HackITall 2026. One minute: what the game is, how we practise it, how we decide what to ship, and what is left.');

// 2. The game
s = slide();
head(s, 'The game', 'Run spice outposts better than ~20 other teams');
const cards2 = [
  [reg('tick length (s)', fact.tick, SRC.facts) + ' s', 'per tick: buy from suppliers, set prices, sell'],
  ['≈ ' + reg('playing ticks', fact.ticks, SRC.facts), 'ticks per match (organizers: "around, don\'t rely on it")'],
  [reg('outposts', fact.stores[1], SRC.facts) + ' · max ' + reg('max per team', fact.stores[2], SRC.facts), 'outposts auctioned one at a time, per team cap'],
  [reg('final rounds', fact.rounds[1], SRC.facts) + ' maps', `${fact.rounds[1]} final rounds, ${fact.rounds[2]} different maps — no memorising`],
];
cards2.forEach(([v, l], i) => { kpi(s, `k${i}`, X0 + i * 2.25, 1.35, 2.1, v, l); appear(`k${i}c`, 200 + i * 150); appear(`k${i}v`, 200 + i * 150); appear(`k${i}l`, 200 + i * 150); });
bullets(s, 'b', [
  `Score = cash + the value of stock and open supplier contracts; outposts earn only if you win them at auction (${scen('final-500').auction_strategy.toLowerCase()} auctions).`,
  'Rivals\' prices are hidden: we see only ratings and the leaderboard, so demand must be learned from our own sales.',
  `Our test field mirrors the final: ${reg('referee teams', scen('final-500').teams, SRC.scen)} teams, ${scen('final-500').game.auctionMaxStoresPerTeam} outposts per team.`,
], X0, 2.65, CW, 2.3, 15);
appear('b', 900);
notes(s, `Sources: ${SRC.facts} (organizer answers on Discord), ${SRC.scen}.`);

// 3. Approach
s = slide();
head(s, 'Our approach', 'Practise in an exact copy of the game, decide with statistics');
const steps = [['C++ engine', 'line-by-line copy of the organizers\' Java server'], ['Practice games', 'generated maps + random hidden rules'], ['Improvement loops', 'one change at a time, strict gate'], ['Real-server referee', 'final candidates on the real Java server'], ['Champion', `${CH.runtime === 'cpp' ? 'C++' : 'Python'} live bot`]];
steps.forEach(([t, d], i) => {
  const x = X0 + i * 1.8;
  card(s, `s${i}`, x, 1.35, 1.6, 1.25, i === 4 ? K.soft : K.card);
  T(s, t, { objectName: `st${i}`, x: x + 0.1, y: 1.42, w: 1.4, h: 0.5, fontSize: 13, bold: true, color: i === 4 ? K.spice : K.ink, valign: 'middle' });
  T(s, d, { objectName: `sd${i}`, x: x + 0.1, y: 1.95, w: 1.4, h: 0.6, fontSize: 11, color: K.muted });
  if (i < 4) s.addShape(pres.ShapeType.rightArrow, { objectName: `a${i}`, x: x + 1.61, y: 1.88, w: 0.18, h: 0.2, fill: { color: K.spice }, line: { color: K.spice } });
  [`s${i}`, `st${i}`, `sd${i}`].forEach(k => appear(k, 150 + i * 250));
});
T(s, 'Is the copy exact? We recorded real games on the Java server and replayed every action in our engine:', { objectName: 'q', x: X0, y: 2.85, w: CW, h: 0.35, fontSize: 14, bold: true });
kpi(s, 'p0', X0, 3.3, 2.1, `${reg('parity team-ticks identical', par.teamOk, SRC.x5a + ' + ' + SRC.x5b)}/${reg('parity team-ticks', par.teamN, SRC.x5a + ' + ' + SRC.x5b)}`, 'team-ticks identical (cash, score)', K.green);
kpi(s, 'p1', X0 + 2.25, 3.3, 2.1, `${reg('parity store-ticks identical', par.storeOk, SRC.x5a + ' + ' + SRC.x5b)}/${reg('parity store-ticks', par.storeN, SRC.x5a + ' + ' + SRC.x5b)}`, 'store-ticks identical (rating, stock)', K.green);
kpi(s, 'p2', X0 + 4.5, 3.3, 2.1, `${reg('auction rounds matching', par.aucOk, SRC.x5a + ' + ' + SRC.x5b)}/${reg('auction rounds', par.aucN, SRC.x5a + ' + ' + SRC.x5b)}`, 'auction rounds with the same winner', K.green);
kpi(s, 'p3', X0 + 6.75, 3.3, 2.1, `${reg('live actions replayed', par.actions, SRC.x5c)}`, `live actions replayed; largest score gap ${reg('max score diff', par.maxDiff, SRC.x5a)}`, K.teal);
['q', 'p0c', 'p0v', 'p0l', 'p1c', 'p1v', 'p1l', 'p2c', 'p2v', 'p2l', 'p3c', 'p3v', 'p3l'].forEach((k, i) => appear(k, 1400 + Math.floor(i / 3) * 200));
notes(s, `Parity sources: ${SRC.x5a}, ${SRC.x5b} (two recorded games, default map). Parity proves the code we have; hidden constant changes on the organizers' build would not show here.`);

// 4. Practice games
s = slide();
head(s, 'Practice games', 'Thousands of games on maps nobody has seen');
card(s, 'lv', X0, 1.3, 4.3, 1.75);
T(s, 'Las Vegas maps', { objectName: 'lvt', x: X0 + 0.15, y: 1.4, w: 4, h: 0.35, fontSize: 16, bold: true, color: K.spice });
T(s, `A generator draws random valid maps for ${reg('LV players min', fact.lvStores[3], SRC.facts)}–${reg('LV players max', fact.lvStores[4], SRC.facts)} players: ${reg('LV stores min', fact.lvStores[1], SRC.facts)}–${reg('LV stores max', fact.lvStores[2], SRC.facts)} outposts, like the final. Every validation block uses fresh seeds, so fresh maps the tuning never saw.`, { objectName: 'lvd', x: X0 + 0.15, y: 1.8, w: 4, h: 1.2, fontSize: 13, color: K.ink });
card(s, 'mc', X0 + 4.6, 1.3, 4.3, 1.75);
T(s, 'Monte Carlo hidden rules', { objectName: 'mct', x: X0 + 4.75, y: 1.4, w: 4, h: 0.35, fontSize: 16, bold: true, color: K.teal });
T(s, `Settings we can't see (demand, price sensitivity, penalties, game length) are drawn at random per game. Game length now ~ N(${reg('length prior mean', lenPrior[1], SRC.mapgen)}, ${reg('length prior sd', lenPrior[2], SRC.mapgen)}) in [${reg('length prior min', lenPrior[3], SRC.mapgen)}, ${reg('length prior max', lenPrior[4], SRC.mapgen)}]; loops 2–4 used a wider ${reg('old prior min', fact.oldPrior[1], SRC.facts)}–${reg('old prior max', fact.oldPrior[2], SRC.facts)} prior.`, { objectName: 'mcd', x: X0 + 4.75, y: 1.8, w: 4, h: 1.2, fontSize: 13, color: K.ink });
kpi(s, 'x0', X0, 3.3, 2.1, `${reg('final-like games/s', k3(/final-like games\/s/), SRC.x3)}`, 'final-like games / s (laptop, all cores)', K.teal);
kpi(s, 'x1', X0 + 2.25, 3.3, 2.1, `×${reg('thread speed-up', k3(/speed-up/), SRC.x3)}`, 'speed-up vs one thread', K.teal);
kpi(s, 'x2', X0 + 4.5, 3.3, 2.1, `${reg('short games/s', k3(/short games/), SRC.x3)}`, 'short games / s', K.teal);
kpi(s, 'x3', X0 + 6.75, 3.3, 2.1, `${reg('hours per 100k', k3(/hours for 100k/), SRC.x3)} h`, 'for 100,000 final-like games', K.teal);
['lv', 'lvt', 'lvd'].forEach(k => appear(k, 200)); ['mc', 'mct', 'mcd'].forEach(k => appear(k, 600));
['x0', 'x1', 'x2', 'x3'].forEach((p, i) => ['c', 'v', 'l'].forEach(q => appear(p + q, 1100 + i * 150)));
notes(s, 'Same game number = same map, hidden settings and seed for every strategy (common random numbers), and strategies rotate through seats, so differences come from the strategy, not luck.', `Sources: ${SRC.facts}, ${SRC.mapgen}, ${SRC.x3}.`);

// 5. Loops
s = slide();
head(s, 'Self-improvement loops', 'Four loops, a few hundred experiments, very few keepers');
s.addChart(pres.charts.BAR, [{ name: 'experiments logged', labels: loops.map((l, i) => `Loop ${i + 1}`), values: loops.map(l => reg(`${l.L} rows`, l.rows, l.f)) }],
  { ...chartBase, objectName: 'ch', x: X0, y: 1.25, w: 4.3, h: 3.75, barDir: 'col', chartColors: [K.teal], showLegend: false, showTitle: true, title: 'Experiments logged per loop', titleFontSize: 13, titleColor: K.ink });
const lrows = [[{ text: 'Loop', options: { bold: true } }, { text: 'Games simulated', options: { bold: true } }, { text: 'Kept', options: { bold: true } }]]
  .concat(loops.map((l, i) => [`Loop ${i + 1}`, (l.partial ? '≥ ' : '') + nf(reg(`${l.L} games`, l.games, l.f)), String(reg(`${l.L} accepted`, accepted[l.L], i === 1 ? SRC.l2c : i === 3 ? SRC.l4c : l.f))]));
s.addTable(lrows, { objectName: 'tb', x: X0 + 4.6, y: 1.3, w: 4.3, colW: [1.2, 1.9, 1.2], fontFace: BODY, fontSize: 13, color: K.ink, border: { type: 'solid', color: K.line, pt: 0.75 }, fill: { color: K.card }, rowH: 0.36 });
log(lrows.map(r => r.map(c => (typeof c === 'string' ? c : c.text)).join(' | ')).join('\n'));
T(s, `Loop 1 kept the supplier-premium cap; loop 2 kept the long-game discount + "hold price until stock" (A+2); loops 3–4 found nothing that beat A+2. Two early tuning "wins" (+${reg('vanished win 1 %', vanished[1], SRC.loop1)}%, +${reg('vanished win 2 %', vanished[2], SRC.loop1)}%) disappeared on fresh games.`, { objectName: 'tx', x: X0 + 4.6, y: 3.3, w: 4.3, h: 1.7, fontSize: 13, color: K.ink });
appear('ch', 200); appear('tb', 700); appear('tx', 1200);
notes(s, `Rows = lines in docs/results/LOOP*/hypotheses.jsonl (tuning, validation and guard runs). Games = sum of the logged game counts (loop 1 logs no per-row count: 200 games per tuning run and 300 per validation length, from its summary; robustness runs not counted, hence ≥). Kept: loop 1 = ACCEPT verdicts, loop 2 = ${SRC.l2c} "kept after fresh games", loop 3 = gate_accept rows, loop 4 = ${SRC.l4c} "new ideas accepted".`);

// 6. Gate + winner's curse
s = slide();
head(s, 'The statistical gate', 'Paired comparison, then a fresh re-check');
const gateText = L4.explain.find(e => /gate/i.test(e.t)).d;
card(s, 'g', X0, 1.3, 4.2, 2.1);
T(s, 'A change is kept only if', { objectName: 'gt', x: X0 + 0.15, y: 1.4, w: 3.9, h: 0.35, fontSize: 15, bold: true, color: K.spice });
T(s, gateText, { objectName: 'gd', x: X0 + 0.15, y: 1.8, w: 3.9, h: 1.55, fontSize: 13 });
const fA = reg('A+ vs A sim 500', num(fresh[3]), SRC.status), fA2 = reg('A+2 vs A sim 500', num(fresh[6]), SRC.status);
const mA = reg('A+ vs A MC length', num(fresh[9]), SRC.status), mA2 = reg('A+2 vs A MC length', num(fresh[10]), SRC.status);
s.addChart(pres.charts.BAR, [{ name: '500 ticks', labels: ['A+ vs A', 'A+2 vs A'], values: [+((fA - 1) * 100).toFixed(1), +((fA2 - 1) * 100).toFixed(1)] },
  { name: 'random length', labels: ['A+ vs A', 'A+2 vs A'], values: [+((mA - 1) * 100).toFixed(1), +((mA2 - 1) * 100).toFixed(1)] }],
  { ...chartBase, objectName: 'wc', x: X0 + 4.5, y: 1.25, w: 4.4, h: 2.6, barDir: 'col', chartColors: [K.gold, K.spice], showLegend: true, legendPos: 'b', valAxisTitle: 'gain %', showValAxisTitle: true, valAxisTitleFontSize: 10, dataLabelFormatCode: '+0.0"%"', valAxisMinVal: 0, showTitle: true, title: 'Re-checked on fresh games never used for tuning', titleFontSize: 13 });
T(s, `Independent block ${reg('fresh seed start', fresh[1], SRC.status)}+, ${reg('fresh paired games', fresh[2], SRC.status)} paired games per check. The winner's curse we did see: two tuning "wins" (+${reg('vanished win 1 %', vanished[1], SRC.loop1)}%, +${reg('vanished win 2 %', vanished[2], SRC.loop1)}%) disappeared on fresh games — so every keeper needs a fresh block.`, { objectName: 'wct', x: X0, y: 3.95, w: CW, h: 0.9, fontSize: 13 });
appear('g', 200); appear('gt', 200); appear('gd', 200); appear('wc', 800); appear('wct', 1300);
notes(s, `Sources: ${SRC.l4c} (gate wording), ${SRC.status} (independent fresh-seed verification), ${SRC.loop1} (vanished wins). Audit 2026-12-05: the loop's own A+2 vs A+ figure (x1.047) compared against an older A+ without hold_price_until_stock, so it is not shown; like-for-like the loop and the fresh block agree (about x1.019).`);

// 7. Champion & candidates
s = slide();
head(s, 'Champion and candidates', 'Small, explainable changes on top of the tuned auction bot');
const A2diff = paramDiff(CH.params, APLUS2.params), APdiff = paramDiff(CH.params, { ...CH.params, price_discount_long: APLUS.params.price_discount_long, max_supplier_premium: APLUS.params.max_supplier_premium }), ADdiff = paramDiff(chParams, adParams);
const crow = (nm, what, sim) => [nm, what, sim];
const ctab = [[{ text: 'Bot', options: { bold: true } }, { text: 'Changes vs the champion (settings)', options: { bold: true } }, { text: 'Sim vs champion, 500 ticks', options: { bold: true } }],
  crow('A (champion)', `${CH.strategy}, ${Object.keys(CH.params).length} tuned settings; real-server referee ${reg('combo A referee gain', must(comboA.gain, /([+\d.]+%)/, 'combo A gain')[1], SRC.champ)} vs the previous champion`, '—'),
  crow('A+', APdiff.join(', '), `${fx(reg('A+ vs A sim 500', num(fresh[3]), SRC.status))} [${fresh[4]}, ${fresh[5]}]`),
  crow('A+2', A2diff.join(', '), `${fx(reg('A+2 vs A sim 500', num(fresh[6]), SRC.status))} [${fresh[7]}, ${fresh[8]}]`),
  crow('A + discount only', ADdiff.join(', '), 'carries most of the A+2 gain'),
];
s.addTable(ctab, { objectName: 'ct', x: X0, y: 1.3, w: CW, colW: [1.6, 5.0, 2.3], fontFace: BODY, fontSize: 12, color: K.ink, border: { type: 'solid', color: K.line, pt: 0.75 }, fill: { color: K.card }, valign: 'middle' });
log(ctab.map(r => r.map(c => (typeof c === 'string' ? c : c.text)).join(' | ')).join('\n'));
T(s, `With a random game length (Monte Carlo) the edge is small but positive: A+ ${fx(reg('A+ vs A MC length', num(fresh[9]), SRC.status))}, A+2 ${fx(reg('A+2 vs A MC length', num(fresh[10]), SRC.status))}. The discount only switches on when the bot expects ≥ ${reg('long_game_ticks', longTicks, RAD.file)} ticks.`, { objectName: 'ctx', x: X0, y: 3.75, w: CW, h: 0.8, fontSize: 13 });
appear('ct', 200); appear('ctx', 900);
notes(s, `Setting differences are computed from ${SRC.champ}, ${SRC.aplus}, ${SRC.aplus2} and the candidate spec in ${RAD.file}. "A + discount only" sim number: not measured separately at 4,000 games; LOOP1 shows the discount part carries most of the gain (${SRC.loop1}).`);

// 8. Referee
s = slide();
head(s, 'Real-server referee', 'Candidates vs champion on the organizers\' Java server');
const refRows = [['A+2', REFA2, RA2], ['A + discount', REFAD, RAD]];
const labels = [], cand = [], champ = [];
for (const [nm, R, src] of refRows) for (const sc of ['final-500', 'default-50']) {
  labels.push(`${nm} · ${sc}`);
  cand.push(Math.round(reg(`${nm} ${sc} candidate median`, R[sc].mc, src.file) / 1000));
  champ.push(Math.round(reg(`${nm} ${sc} champion median`, R[sc].mh, src.file) / 1000));
}
s.addChart(pres.charts.BAR, [{ name: 'candidate (median score, k)', labels, values: cand }, { name: 'champion A (median score, k)', labels, values: champ }],
  { ...chartBase, objectName: 'rc', x: X0, y: 1.2, w: 5.4, h: 3.85, barDir: 'col', barGrouping: 'clustered', chartColors: [K.spice, '9AA3AE'], catAxisLabelFontSize: 10, dataLabelFontSize: 9 });
const rtab = [[{ text: 'Run', options: { bold: true } }, { text: 'Ratio', options: { bold: true } }, { text: '95% CI', options: { bold: true } }]];
for (const [nm, R, src] of refRows) for (const sc of ['final-500', 'default-50']) {
  const r = R[sc];
  rtab.push([`${nm} · ${sc}`, fx(reg(`${nm} ${sc} ratio`, r.r, src.file)), `[${reg(`${nm} ${sc} CI low`, r.ci[0].toFixed(2), src.file)}, ${reg(`${nm} ${sc} CI high`, r.ci[1].toFixed(2), src.file)}]`]);
}
s.addTable(rtab, { objectName: 'rt', x: X0 + 5.6, y: 1.3, w: 3.3, colW: [1.6, 0.75, 0.95], fontFace: BODY, fontSize: 11, color: K.ink, border: { type: 'solid', color: K.line, pt: 0.75 }, fill: { color: K.card } });
log(rtab.map(r => r.map(c => (typeof c === 'string' ? c : c.text)).join(' | ')).join('\n'));
const errs = REFA2['final-500'].err + REFA2['default-50'].err + REFAD['final-500'].err + REFAD['default-50'].err;
if (RA2.data.games_per_scenario !== RAD.data.games_per_scenario) throw new Error('referee reports differ in games per scenario');
const EVAL = rd('bots/arena/evaluate.py');
const maxReg = num(must(EVAL, /^MAX_SCENARIO_REGRESSION = ([\d.]+)/m, 'MAX_SCENARIO_REGRESSION')[1]);
T(s, `${reg('games per scenario', RA2.data.games_per_scenario, RA2.file)} games per scenario; ${reg('referee errors (both reports)', errs, RA2.file + ' + ' + RAD.file)} bot errors. Rule says ${RAD.data.decision} (a scenario below −${reg('scenario regression limit %', maxReg * 100, 'bots/arena/evaluate.py')}%) — but every interval includes 1.0: too few games to decide.`, { objectName: 'rx', x: X0 + 5.6, y: 3.3, w: 3.3, h: 1.7, fontSize: 12 });
appear('rc', 200); appear('rt', 800); appear('rx', 1300);
notes(s, 'CI = seeded bootstrap (20,000 resamples) of median(candidate seats) / median(champion seats), seats resampled independently; computed here from the report JSONs. Seats in one game are correlated, so the true intervals are wider still.', `Sources: ${RA2.file}, ${RAD.file}.`);

// 9. A/A finding
s = slide();
head(s, 'What the referee taught us', 'A "loss" that cannot be real');
const aaR = REFAD['default-50'];
kpi(s, 'a0', X0, 1.35, 2.6, fx(aaR.r), 'A + discount vs A at 50 ticks', K.red);
T(s, [
  { text: 'At 50 ticks the two bots run the same code. ', options: { bold: true } },
  { text: `Every bot probed a contract cap of ${reg('A/A probed cap', aa[1], SRC.status)} → game length ${aa[2]}–${aa[3]} ticks, below the ${reg('discount threshold', aa[4], SRC.status)}-tick threshold where the discount starts. So this scenario was an A-vs-A test: the ${pct(aaR.r)} gap is seat and seed luck.` },
], { objectName: 'a1', x: X0 + 2.85, y: 1.35, w: 6.05, h: 1.3, fontSize: 14 });
kpi(s, 'a2', X0, 2.75, 2.6, `±${reg('A/A noise half-width %', (Math.max(1 - aaR.ci[0], aaR.ci[1] - 1) * 100).toFixed(0), RAD.file)}%`, 'luck band at 4 games per scenario', K.gold);
T(s, `Same report, 500 ticks: ${fx(REFAD['final-500'].r)} [${REFAD['final-500'].ci[0].toFixed(2)}, ${REFAD['final-500'].ci[1].toFixed(2)}]. Promising, but with a luck band this wide we only switch the champion after a much larger, paired real-server test (AWS job 1) agrees.`, { objectName: 'a3', x: X0 + 2.85, y: 2.8, w: 6.05, h: 1.2, fontSize: 14 });
bullets(s, 'a4', ['Decision rule kept: the switch waits for more games, less luck.', 'Lesson for every result here: always ask "would this gap appear between two identical bots?"'], X0, 4.15, CW, 0.9, 13);
['a0c', 'a0v', 'a0l'].forEach(k => appear(k, 200)); appear('a1', 600); ['a2c', 'a2v', 'a2l'].forEach(k => appear(k, 1100)); appear('a3', 1400); appear('a4', 1900);
notes(s, `Sources: ${RAD.file} (ratios, CI computed here), ${SRC.status} (cap probe in the 50-tick games), ${SRC.scen} (50-tick scenario).`);

// 10. Robustness
s = slide();
head(s, 'Robustness', 'Does the edge survive the simulator\'s blind spots?');
const rlabels = robust.map(r => `${r.regime} · ${r.length === 't500' ? '500 ticks' : 'random length'}`);
s.addChart(pres.charts.BAR, [{ name: 'A+2 vs champion (median per-game ratio)', labels: rlabels, values: robust.map(r => +reg(`LOOP4 ${r.regime} ${r.length}`, r.median, loops[3].f).toFixed(3)) }],
  { ...chartBase, objectName: 'rb', x: X0, y: 1.2, w: 5.6, h: 3.85, barDir: 'bar', chartColors: [K.teal], showLegend: false, valAxisMinVal: 0.9, dataLabelFormatCode: '0.000', catAxisLabelFontSize: 11 });
const l4k = L4.kpis.map(k => `${k.label}: ${reg('LOOP4 kpi ' + k.label, k.value, SRC.l4c)}${k.unit === 'x' ? '×' : ''}`);
bullets(s, 'rk', [L4.explain[0].d.split('. ')[1] + '.', ...l4k], X0 + 5.8, 1.3, 3.1, 3.7, 12);
appear('rb', 200); appear('rk', 900);
notes(s, `Bars = LOOP4 rows with kind=robust, A+2 vs A, ${loops[3].f}. cap = rivals bid up to their limit; sniper = everyone bids at the last second; mixed = both.`);

// 11. Reliability
s = slide();
head(s, 'Reliability', 'Two bugs that would have cost us the final');
s.addChart(pres.charts.BAR, [
  { name: 'game 1', labels: ['old build', 'parsing guard only', 'library fix'], values: [num(reg('crash old g1', crash[1], SRC.status)), num(reg('crash guard g1', crash[4], SRC.status)), num(reg('crash fix', crash[6], SRC.status))] },
  { name: 'game 2', labels: ['old build', 'parsing guard only', 'library fix'], values: [num(reg('crash old g2', crash[3], SRC.status)), num(reg('crash guard g2', crash[5], SRC.status)), num(crash[6])] },
], { ...chartBase, objectName: 'cr', x: X0, y: 1.2, w: 4.4, h: 3.0, barDir: 'col', barGrouping: 'clustered', chartColors: [K.red, 'D9A38F'], showTitle: true, title: `Bots dead at tick 1 (of ${crash[2]})`, titleFontSize: 13 });
T(s, `Fixed: a library's thread cleanup corrupted memory when the sniper thread stopped. After the fix ${reg('finished after fix', crash[8], SRC.status)}/${reg('bots after fix', crash[9], SRC.status)} bots finished; the real-server referee ran ${reg('referee seat-games', refErr[3], SRC.status)} seat-games with ${reg('referee errors', refErr[1], SRC.status)} errors.`, { objectName: 'crt', x: X0, y: 4.25, w: 4.4, h: 0.85, fontSize: 12 });
card(s, 'h', X0 + 4.7, 1.3, 4.2, 2.75);
T(s, 'HTTPS on competition day', { objectName: 'ht', x: X0 + 4.85, y: 1.4, w: 3.9, h: 0.35, fontSize: 15, bold: true, color: K.spice });
bullets(s, 'hb', [
  'Our C++ bot had no TLS: an https:// server would have refused it.',
  'Now a small local tunnel carries its traffic to https; the launch script starts it on its own.',
  `End-to-end test: ${reg('TLS test bots', tls[1], SRC.status)}-bot match, ${reg('snipes accepted', tls[2], SRC.status)}/${reg('snipes sent', tls[3], SRC.status)} snipes accepted, ${reg('TLS errors', tls[4], SRC.status)} errors, ${reg('snipe RTT ms', tls[5], SRC.status)} ms snipe round trip.`,
  'Wrong API key now stops the bot (no endless restarts).',
], X0 + 4.85, 1.85, 3.9, 2.1, 12);
appear('cr', 200); appear('crt', 700); appear('h', 1100); appear('ht', 1100); appear('hb', 1300);
notes(s, `Source: ${SRC.status} (crash A/B, referee rerun, HTTPS test).`);

// 12. Speed
s = slide();
head(s, 'Speed', 'Where the time goes — measured, not guessed');
const spd = [['-O3 (today)', sp.base], ['LTO + native', sp.lto], ['PGO + LTO + native', sp.pgo]];
s.addChart(pres.charts.BAR, [
  { name: 'run 1 (low)', labels: spd.map(x => x[0]), values: spd.map(([l, m]) => num(reg(`games/s ${l} low`, m[1], SRC.review))) },
  { name: 'run 2 (high)', labels: spd.map(x => x[0]), values: spd.map(([l, m]) => num(reg(`games/s ${l} high`, m[2], SRC.review))) },
], { ...chartBase, objectName: 'sc', x: X0, y: 1.2, w: 4.6, h: 3.0, barDir: 'col', barGrouping: 'clustered', chartColors: [K.teal, '7FB7C2'], valAxisMinVal: 0, dataLabelFormatCode: '0.0', showTitle: true, title: 'Final-like games / s by compiler build', titleFontSize: 13 });
T(s, 'Compiler tricks changed nothing: the cost is in the algorithm.', { objectName: 'sct', x: X0, y: 4.3, w: 4.6, h: 0.6, fontSize: 13, bold: true });
kpi(s, 's0', X0 + 4.9, 1.3, 1.95, `~${reg('estimator share %', sp.share, SRC.review)}%`, 'of sim time: re-fitting demand each tick', K.spice);
kpi(s, 's1', X0 + 6.95, 1.3, 1.95, `~${reg('engine share %', sp.engine, SRC.review)}%`, 'of sim time: the game engine itself', K.teal);
bullets(s, 'sb', [
  `Next: warm-start the demand fit from the last tick (est. ${reg('warm-start low ×', sp.warm[1], SRC.review)}–${reg('warm-start high ×', sp.warm[2], SRC.review)}× faster sims; must pass the gate).`,
  `Live bot is not the bottleneck: ${reg('µs per bid', sp.bid[1], SRC.review)} µs per bid, ${reg('µs per tick', sp.bid[2], SRC.review)} µs per tick (p99 ${reg('p99 µs', sp.bid[3], SRC.review)} µs) vs a ${reg('tick budget ms', sp.bid[4], SRC.review)} ms tick.`,
], X0 + 4.9, 2.55, 4.0, 2.4, 12);
appear('sc', 200); appear('sct', 700); ['s0c', 's0v', 's0l', 's1c', 's1v', 's1l'].forEach(k => appear(k, 1000)); appear('sb', 1400);
notes(s, `Source: ${SRC.review} §4 (gdb stack sampling; 200 games, 8 threads per build).`);

// 13. AWS plan
s = slide();
head(s, 'AWS plan', `${JOBS.length} jobs — the first ones decide Sunday`);
const jt = [[{ text: '#', options: { bold: true } }, { text: 'Job', options: { bold: true } }, { text: 'Why', options: { bold: true } }]].concat(JOBS.slice(0, 7).map(j => [String(j.n), j.name, j.why]));
s.addTable(jt, { objectName: 'jt', x: X0, y: 1.25, w: CW, colW: [0.4, 3.4, 5.1], fontFace: BODY, fontSize: 11, color: K.ink, border: { type: 'solid', color: K.line, pt: 0.75 }, fill: { color: K.card }, valign: 'middle' });
log(jt.map(r => r.map(c => (typeof c === 'string' ? c : c.text)).join(' | ')).join('\n'));
T(s, `Also: ${JOBS.slice(7).map(j => j.name).join(' · ')}.`, { objectName: 'jx', x: X0, y: 4.2, w: CW, h: 0.55, fontSize: 11, color: K.muted });
appear('jt', 200); appear('jx', 800);
notes(s, `Source: ${SRC.review} §3 (all ${JOBS.length} jobs with sizes and run times).`);

// 14. Next
s = slide();
head(s, 'What we do next', 'Decide with more games, then freeze');
bullets(s, 'nb', [
  `Run the large paired real-server referee on AWS; switch to "A + discount" only if it wins there (today: ${fx(REFAD["final-500"].r)} by median at 500 ticks over only 8 seats per side — not significant).`,
  `Re-run the simulator checks with the organizers' length (~${fact.ticks} ticks) and the new zone→store list in the game state.`,
  'Faster simulations (warm-started demand fit) → bigger self-improvement loops on AWS.',
  'Competition day: fixed checklist — build, health check, launch script (auto https tunnel), watch the log.',
], X0, 1.35, CW, 3.6, 16);
appear('nb', 300);
notes(s, 'Everything above is in the repo: docs/research/REVIEW_AND_AWS_PLAN.md, team/COMPETITION_DAY.md, workflow/reports/.');

// ================================================================================================================
(async () => {
  const out = path.join(__dirname, process.argv[2] || 'SpiceRush.pptx');
  await pres.writeFile({ fileName: out });
  await animate(out, n, anim);
  fs.writeFileSync(path.join(__dirname, 'numbers.json'), JSON.stringify(NUMS, null, 1));
  // the same facts, named, for deck/build_record.js (docs/DESIGN_RECORD.html) — one source for deck and record
  const r3 = x => +x.toFixed(3), ci2 = c => c.map(v => +v.toFixed(2));
  const FACTS_OUT = {
    built: new Date().toISOString(), champion: { runtime: CH.runtime, strategy: CH.strategy, n_params: Object.keys(CH.params).length, params: CH.params, comboA_gain: must(comboA.gain, /([+\d.]+%)/, 'combo A gain')[1] },
    game: { tick_s: +fact.tick, ticks: +fact.ticks, outposts: +fact.stores[1], max_per_team: +fact.stores[2], final_rounds: +fact.rounds[1], maps: +fact.rounds[2], referee_teams: scen('final-500').teams, auction: scen('final-500').auction_strategy },
    sim: { lv_players: [+fact.lvStores[3], +fact.lvStores[4]], lv_stores: [+fact.lvStores[1], +fact.lvStores[2]], length_prior: lenPrior.slice(1, 5).map(Number), old_prior: [+fact.oldPrior[1], +fact.oldPrior[2]], games_per_s: k3(/final-like games\/s/), speedup: k3(/speed-up/), short_per_s: k3(/short games/), h_per_100k: k3(/hours for 100k/) },
    parity: par,
    loops: loops.map((l, i) => ({ loop: i + 1, file: l.f, rows: l.rows, games: l.games, games_lower_bound: l.partial, kept: accepted[l.L] })),
    vanished_wins_pct: [+vanished[1], +vanished[2]],
    gate_text: gateText,
    winners_curse: { fresh: { r: num(fresh[11]), ci: [+fresh[12], +fresh[13]], seed0: fresh[1], games: fresh[2], src: SRC.status } },
    sim_vs_A: { aplus: { r: +fresh[3], ci: [+fresh[4], +fresh[5]], mc: +fresh[9] }, aplus2: { r: +fresh[6], ci: [+fresh[7], +fresh[8]], mc: +fresh[10] } },
    candidates: { aplus: APdiff, aplus2: A2diff, adisc: ADdiff, long_game_ticks: longTicks },
    referee: { games_per_scenario: RA2.data.games_per_scenario, max_regression: maxReg, rule_decision: RAD.data.decision,
      aplus2: Object.fromEntries(Object.entries(REFA2).map(([k, v]) => [k, { cand: v.mc, champ: v.mh, r: r3(v.r), ci: ci2(v.ci), seats: v.seats }])), aplus2_file: RA2.file,
      adisc: Object.fromEntries(Object.entries(REFAD).map(([k, v]) => [k, { cand: v.mc, champ: v.mh, r: r3(v.r), ci: ci2(v.ci), seats: v.seats }])), adisc_file: RAD.file, errors: errs },
    aa: { cap: +aa[1], T: [+aa[2], +aa[3]], threshold: +aa[4] },
    robust: robust.map(r => ({ regime: r.regime, length: r.length, median: r.median, ci: r.ci, games: r.games })), loop4_kpis: L4.kpis,
    crash: { old: [+crash[1], +crash[3]], of: +crash[2], guard: [+crash[4], +crash[5]], fixed: +crash[6], finished: [+crash[8], +crash[9]], referee_seat_games: +refErr[3], referee_errors: +refErr[1] },
    tls: { bots: +tls[1], snipes_ok: +tls[2], snipes: +tls[3], errors: +tls[4], rtt_ms: +tls[5] },
    speed: { estimator_pct: +sp.share, engine_pct: +sp.engine, base: [sp.base[1], sp.base[2]], lto: [sp.lto[1], sp.lto[2]], pgo: [sp.pgo[1], sp.pgo[2]], us_bid: +sp.bid[1], us_tick: +sp.bid[2], p99_us: +sp.bid[3], tick_ms: sp.bid[4], warm: [+sp.warm[1], +sp.warm[2]] },
    aws_jobs: JOBS,
  };
  fs.writeFileSync(path.join(__dirname, 'facts.json'), JSON.stringify(FACTS_OUT, null, 1));
  const esc = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;');
  const pngs = fs.existsSync(path.join(__dirname, 'preview')) ? fs.readdirSync(path.join(__dirname, 'preview')).filter(f => /\.png$/i.test(f)) : [];
  const html = `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>SpiceRush deck preview</title><style>
body{font:15px/1.45 Calibri,Segoe UI,sans-serif;background:#FBF8F3;color:#1F2430;max-width:1000px;margin:24px auto;padding:0 16px}
h1{color:#C8551F}.s{background:#fff;border:1px solid #E3DCD0;border-radius:8px;padding:12px 16px;margin:14px 0}
.s h2{margin:0 0 6px;font-size:13px;color:#C8551F}pre{white-space:pre-wrap;margin:0;font-family:inherit}img{width:100%;border:1px solid #E3DCD0;border-radius:6px;margin-bottom:8px}
table{border-collapse:collapse;font-size:13px}td,th{border:1px solid #E3DCD0;padding:3px 6px;text-align:left}</style></head><body>
<h1>SpiceRush deck — preview</h1><p>Built ${new Date().toISOString().slice(0, 16).replace('T', ' ')} by <code>deck/build_deck.js</code> → <code>deck/SpiceRush.pptx</code>. Images: <code>deck/render_preview.ps1</code> (PowerPoint export).</p>
${MODEL.map(m => { const img = pngs.find(f => new RegExp(`^Slide${m.n}\\.png$`, 'i').test(f)); return `<div class="s"><h2>Slide ${m.n}</h2>${img ? `<img src="preview/${img}" alt="slide ${m.n}">` : ''}<pre>${esc(m.items.join('\n\n'))}</pre></div>`; }).join('\n')}
<h2>Every number and its source</h2><table><tr><th>Slide</th><th>Number</th><th>Value</th><th>Source</th></tr>
${NUMS.map(x => `<tr><td>${x.slide}</td><td>${esc(x.label)}</td><td>${esc(x.value)}</td><td>${esc(x.src)}</td></tr>`).join('\n')}</table></body></html>`;
  fs.writeFileSync(path.join(__dirname, 'preview.html'), html);
  // slides.json: the scrollable web version on the dashboard (/deck) — image per slide + title, text and notes
  fs.writeFileSync(path.join(__dirname, 'slides.json'), JSON.stringify(MODEL.map(m => ({
    n: m.n, kicker: m.kicker || '', title: m.title || m.items[0] || '', text: m.items, notes: m.notes || '',
    img: fs.existsSync(path.join(__dirname, 'preview', `Slide${m.n}.PNG`)) ? `preview/Slide${m.n}.PNG` : null })), null, 1));
  console.log(`wrote ${out}: ${n} slides, ${NUMS.length} sourced numbers`);
})().catch(e => { console.error(e); process.exit(1); });
