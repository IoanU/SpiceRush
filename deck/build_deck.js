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
    { text: { text: 'SpiceRush · HackITall 2026', options: { x: X0, y: 5.2, w: 7.5, h: 0.28, fontFace: BODY, fontSize: 10, color: K.muted, margin: 0 } } },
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
// THE STORY — a 10-minute pitch (+5 min Q&A) for the organizers' jury: what our solution does, told in the order we
// built it, with the strategy at the centre. No agenda slide: each slide's kicker names its chapter, so the chapters
// show up as you go (and as section labels on the dashboard's /deck page). Speaker notes start with a timing cue.
const CHAP = ['1 · Understanding the game', '2 · A perfect copy of the game', '3 · Practising on worlds nobody has seen',
  '4 · Teaching the bot to improve itself', '5 · The bot that plays live', '6 · Ready for the final'];
// derived facts shared with facts.json / build_record.js
const gateText = L4.explain.find(e => /gate/i.test(e.t)).d;
const A2diff = paramDiff(CH.params, APLUS2.params);
const APdiff = paramDiff(CH.params, { ...CH.params, price_discount_long: APLUS.params.price_discount_long, max_supplier_premium: APLUS.params.max_supplier_premium });
const ADdiff = paramDiff(chParams, adParams);
const errs = REFA2['final-500'].err + REFA2['default-50'].err + REFAD['final-500'].err + REFAD['default-50'].err;
const EVAL = rd('bots/arena/evaluate.py');
const maxReg = num(must(EVAL, /^MAX_SCENARIO_REGRESSION = ([\d.]+)/m, 'MAX_SCENARIO_REGRESSION')[1]);
const probe = must(REV, /probe hits "limit of (\d+) ticks" → T ∈ \[(\d+), (\d+)\]/, 'live game-length probe');
const LAUNCH = rd('scripts/run-champion.sh');
const maxRestarts = must(LAUNCH, /if \[ "\$n" -gt (\d+) \]/, 'launcher restart limit')[1];
const RUNSH = rd('deploy/aws/run.sh');
const niceLvl = must(RUNSH, /nice -n (\d+)/, 'AWS nice level')[1];
const jobFiles = fs.readdirSync(path.join(ROOT, 'deploy/aws/jobs')).filter(f => f.endsWith('.json'));
if (!jobFiles.length) throw new Error('build_deck: no deploy/aws/jobs/*.json (python deploy/aws/make_jobs.py)');
const jobGames = jobFiles.reduce((t, f) => t + js(`deploy/aws/jobs/${f}`).games, 0);
const ORG = 'docs/slides-competitors.html', ORGT = rd(ORG);
must(ORGT, /Between rounds: edit → test → reconnect/, 'organizers: between-rounds rule');
must(ORGT, /concurs 70% \+ pitch 30%/, 'organizers: final = 70% competition + 30% pitch');
const IMG = name => { const p = path.join(__dirname, 'assets', name); if (!fs.existsSync(p)) throw new Error(`build_deck: missing deck/assets/${name} (node deck/shots.mjs)`); return p; };
const live = `${CH.runtime === 'cpp' ? 'C++' : 'Python'} live bot`;
const P = CH.params, pc = x => Math.round(x * 100);
// deck/rounds.json: filled in after each scored round (null = not played yet); the slide says so until then
const RJ = 'deck/rounds.json', RND = js(RJ);
if (!Array.isArray(RND.rounds) || RND.rounds.length !== 3) throw new Error(`build_deck: ${RJ} must hold "rounds": [3 objects]`);
const played = RND.rounds.filter(r => r.net_worth != null);
const fresh500 = { A: reg('A+ vs A sim 500', num(fresh[3]), SRC.status), A2: reg('A+2 vs A sim 500', num(fresh[6]), SRC.status) };
const freshMC = { A: reg('A+ vs A MC length', num(fresh[9]), SRC.status), A2: reg('A+2 vs A MC length', num(fresh[10]), SRC.status) };

// 1. Title (0:30) ------------------------------------------------------------------------------------------------
let s = slide('TITLE');
Object.assign(MODEL[MODEL.length - 1], { kicker: 'SpiceRush', title: 'How we taught a bot to run spice outposts' });
T(s, 'SpiceRush', { objectName: 'logo', x: X0, y: 1.25, w: CW, h: 0.9, fontSize: 48, bold: true, color: 'FFFFFF' });
T(s, 'How we taught a bot to run spice outposts', { objectName: 'sub', x: X0, y: 2.15, w: CW, h: 0.5, fontSize: 22, color: 'F2D7C6' });
T(s, `Six steps, in the order we took them — from reading the rules to a ${reg('live runtime', live, SRC.champ)} that plays the final on its own.`,
  { objectName: 'champ', x: X0, y: 2.95, w: 7.6, h: 0.7, fontSize: 15, color: 'D9D4CC' });
['logo', 'sub', 'champ'].forEach((k, i) => appear(k, 150 + i * 350));
notes(s, `[0:00–0:30] Hi! We are SpiceRush. In ten minutes: how our bot thinks, how we made sure it thinks well, and how it played the three rounds. The story goes in the order we built it — six short chapters. (Pitch rules: ${ORG}.)`);

// 2. The game (0:45) -----------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[0], 'A trading game against ~20 other teams');
[[reg('tick length (s)', fact.tick, SRC.facts) + ' s', 'per tick: buy spice, set prices, sell'],
 ['≈ ' + reg('playing ticks', fact.ticks, SRC.facts), 'ticks in a match'],
 [reg('outposts', fact.stores[1], SRC.facts) + ' · max ' + reg('max per team', fact.stores[2], SRC.facts), 'outposts, won at auction one by one'],
 [reg('final rounds', fact.rounds[1], SRC.facts) + ' maps', `${fact.rounds[1]} scored rounds, ${fact.rounds[2]} different maps`],
].forEach(([v, l], i) => { kpi(s, `k${i}`, X0 + i * 2.25, 1.35, 2.1, v, l); ['c', 'v', 'l'].forEach(q => appear(`k${i}${q}`, 200 + i * 150)); });
bullets(s, 'b', [
  'Your score is your cash plus what your stock and supplier contracts are worth.',
  'An outpost only earns if you win it at the auction — so every bid matters.',
  'Rivals\' prices are hidden. We see ratings and the leaderboard, and we learn demand from our own sales.',
  `So we set ourselves one goal: a bot that plays all ${fact.rounds[1]} rounds well on maps it has never seen.`,
], X0, 2.65, CW, 2.35, 15);
appear('b', 900);
notes(s, `[0:30–1:15] First we read every rule and asked the organizers about the rest. The point to land: the map is new each round, so memorising is useless — the bot has to understand. Sources: ${SRC.facts}.`);

// 3. Exact copy + practice arena (1:00) ------------------------------------------------------------------------------
s = slide();
head(s, CHAP[1], 'We rebuilt the game in C++ — exactly — and made it fast');
T(s, 'We rewrote the server\'s rules in C++, recorded real games, and replayed every action in our copy:', { objectName: 'i', x: X0, y: 1.25, w: CW, h: 0.4, fontSize: 14 });
kpi(s, 'p0', X0, 1.7, 2.1, `${reg('parity team-ticks identical', par.teamOk, SRC.x5a + ' + ' + SRC.x5b)}/${reg('parity team-ticks', par.teamN, SRC.x5a + ' + ' + SRC.x5b)}`, 'team-ticks identical (cash, score)', K.green);
kpi(s, 'p1', X0 + 2.25, 1.7, 2.1, `${reg('parity store-ticks identical', par.storeOk, SRC.x5a + ' + ' + SRC.x5b)}/${reg('parity store-ticks', par.storeN, SRC.x5a + ' + ' + SRC.x5b)}`, 'outpost-ticks identical', K.green);
kpi(s, 'p2', X0 + 4.5, 1.7, 2.1, `${reg('auction rounds matching', par.aucOk, SRC.x5a + ' + ' + SRC.x5b)}/${reg('auction rounds', par.aucN, SRC.x5a + ' + ' + SRC.x5b)}`, 'auction rounds, same winner', K.green);
kpi(s, 'p3', X0 + 6.75, 1.7, 2.1, `${reg('max score diff', par.maxDiff, SRC.x5a)}`, `score gap after ${reg('live actions replayed', par.actions, SRC.x5c)} live actions`, K.green);
T(s, 'Then we made it fast enough to practise for real:', { objectName: 'j', x: X0, y: 3.15, w: CW, h: 0.4, fontSize: 14 });
kpi(s, 'x0', X0, 3.6, 2.1, `${reg('final-like games/s', k3(/final-like games\/s/), SRC.x3)}`, 'final-size games per second, one laptop', K.teal);
kpi(s, 'x1', X0 + 2.25, 3.6, 2.1, `×${reg('thread speed-up', k3(/speed-up/), SRC.x3)}`, 'faster by using every core', K.teal);
kpi(s, 'x2', X0 + 4.5, 3.6, 2.1, `${reg('hours per 100k', k3(/hours for 100k/), SRC.x3)} h`, 'for 100,000 final-size games', K.teal);
kpi(s, 'x3', X0 + 6.75, 3.6, 2.1, 'same dice', 'every strategy gets the same map and luck', K.teal);
appear('i', 100); ['p0', 'p1', 'p2', 'p3'].forEach((p, i) => ['c', 'v', 'l'].forEach(q => appear(p + q, 300 + i * 150)));
appear('j', 1000); ['x0', 'x1', 'x2', 'x3'].forEach((p, i) => ['c', 'v', 'l'].forEach(q => appear(p + q, 1200 + i * 150)));
notes(s, `[1:15–2:15] Everything else rests on this: a game on our laptop is a game on their server — every number matched. Then speed: common random numbers (same map, settings and dice per game number), rotated seats, resumable shards. Sources: ${SRC.x5a}, ${SRC.x5b}, ${SRC.x5c}, ${SRC.x3}.`);

// 4. Unseen worlds (0:45) ---------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[2], 'New maps and new hidden rules, every single game');
card(s, 'lv', X0, 1.3, 4.3, 2.2);
T(s, 'Las Vegas maps', { objectName: 'lvt', x: X0 + 0.15, y: 1.4, w: 4, h: 0.35, fontSize: 17, bold: true, color: K.spice });
T(s, `A generator draws a fresh, valid map for every game: ${reg('LV players min', fact.lvStores[3], SRC.facts)}–${reg('LV players max', fact.lvStores[4], SRC.facts)} players and ${reg('LV stores min', fact.lvStores[1], SRC.facts)}–${reg('LV stores max', fact.lvStores[2], SRC.facts)} outposts, just like the final. The bot can't memorise a map — it has to understand maps.`,
  { objectName: 'lvd', x: X0 + 0.15, y: 1.85, w: 4, h: 1.55, fontSize: 14 });
card(s, 'mc', X0 + 4.6, 1.3, 4.3, 2.2);
T(s, 'Monte Carlo hidden rules', { objectName: 'mct', x: X0 + 4.75, y: 1.4, w: 4, h: 0.35, fontSize: 17, bold: true, color: K.teal });
T(s, `What we can't see — how much customers buy, how price-sensitive they are, penalties, even the game length (${reg('length prior min', lenPrior[3], SRC.mapgen)}–${reg('length prior max', lenPrior[4], SRC.mapgen)} ticks around ${reg('length prior mean', lenPrior[1], SRC.mapgen)}) — is drawn at random each game.`,
  { objectName: 'mcd', x: X0 + 4.75, y: 1.85, w: 4, h: 1.55, fontSize: 14 });
T(s, 'A strategy only counts as good if it wins across all of these worlds — not on one lucky map.', { objectName: 'o', x: X0, y: 3.85, w: CW, h: 0.6, fontSize: 16, bold: true, color: K.ink });
['lv', 'lvt', 'lvd'].forEach(k => appear(k, 200)); ['mc', 'mct', 'mcd'].forEach(k => appear(k, 600)); appear('o', 1100);
notes(s, `[2:15–3:00] This is why our ranking should hold on any map: we never trained on one map. Sources: ${SRC.facts} (final map sizes), ${SRC.mapgen} (generator and priors).`);

// 5. Self-improvement (1:15) ------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'The bot tries ideas on itself — a strict judge keeps the good ones');
const lrows = [[{ text: 'Round', options: { bold: true } }, { text: 'Ideas tried', options: { bold: true } }, { text: 'Games', options: { bold: true } }, { text: 'Kept', options: { bold: true } }]]
  .concat(loops.map((l, i) => [`${i + 1}`, String(reg(`${l.L} rows`, l.rows, l.f)), (l.partial ? '≥ ' : '') + nf(reg(`${l.L} games`, l.games, l.f)), String(reg(`${l.L} accepted`, accepted[l.L], i === 1 ? SRC.l2c : i === 3 ? SRC.l4c : l.f))]));
s.addTable(lrows, { objectName: 'tb', x: X0, y: 1.3, w: 4.3, colW: [0.8, 1.2, 1.4, 0.9], fontFace: BODY, fontSize: 12, color: K.ink, border: { type: 'solid', color: K.line, pt: 0.75 }, fill: { color: K.card }, rowH: 0.32 });
log(lrows.map(r => r.map(c => (typeof c === 'string' ? c : c.text)).join(' | ')).join('\n'));
T(s, [{ text: 'Kept only if: ', options: { bold: true, color: K.spice } }, { text: gateText }], { objectName: 'gd', x: X0, y: 3.1, w: 4.3, h: 1.9, fontSize: 12 });
s.addChart(pres.charts.BAR, [{ name: '500 ticks', labels: ['Improvement 1', 'Improvement 2'], values: [+((fresh500.A - 1) * 100).toFixed(1), +((fresh500.A2 - 1) * 100).toFixed(1)] },
  { name: 'random length', labels: ['Improvement 1', 'Improvement 2'], values: [+((freshMC.A - 1) * 100).toFixed(1), +((freshMC.A2 - 1) * 100).toFixed(1)] }],
  { ...chartBase, objectName: 'wc', x: X0 + 4.55, y: 1.25, w: 4.35, h: 3.0, barDir: 'col', chartColors: [K.gold, K.spice], showLegend: true, legendPos: 'b', valAxisTitle: 'score gain %', showValAxisTitle: true, valAxisTitleFontSize: 10, dataLabelFormatCode: '+0.0"%"', valAxisMinVal: 0, showTitle: true, title: 'Re-tested on games it had never seen', titleFontSize: 13 });
T(s, `Second exam: ${reg('fresh paired games', fresh[2], SRC.status)} brand-new games (seeds from ${reg('fresh seed start', fresh[1], SRC.status)}).`, { objectName: 'wct', x: X0 + 4.55, y: 4.35, w: 4.35, h: 0.6, fontSize: 12 });
appear('tb', 200); appear('gd', 700); appear('wc', 1200); appear('wct', 1500);
notes(s, `[3:00–4:15] Each round: take today's best bot, change one thing, play the same games with and without it. Most ideas lose — that is the point. Whatever passes must pass again on fresh games. Improvement 1 = long-game discount + supplier-price cap (A+); 2 = stronger discount from 250 ticks + cap (A+2). Round 1 logs no per-row game count, hence ≥. Sources: docs/results/LOOP*/hypotheses.jsonl, ${SRC.l4c} (gate), ${SRC.status} (fresh seeds).`);

// 6. Robustness (0:45) -------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'It keeps winning when the rivals change their style');
const rlabels = robust.map(r => `${r.regime} · ${r.length === 't500' ? '500 ticks' : 'random length'}`);
s.addChart(pres.charts.BAR, [{ name: 'best improvement vs today\'s bot (median per-game score ratio)', labels: rlabels, values: robust.map(r => +reg(`LOOP4 ${r.regime} ${r.length}`, r.median, loops[3].f).toFixed(3)) }],
  { ...chartBase, objectName: 'rb', x: X0, y: 1.2, w: 5.6, h: 3.85, barDir: 'bar', chartColors: [K.teal], showLegend: false, valAxisMinVal: 0.9, dataLabelFormatCode: '0.000', catAxisLabelFontSize: 11 });
bullets(s, 'rk', [
  'cap — rivals bid up to their limit.',
  'sniper — everyone bids at the last second.',
  'mixed — a bit of both.',
  'In every style, long or random-length games, the improved bot scores above 1.0 = better than today\'s bot.',
], X0 + 5.8, 1.3, 3.1, 3.7, 13);
appear('rb', 200); appear('rk', 900);
notes(s, `[4:15–5:00] Our answer to "what if the other teams play differently": we simulated three rival styles. Bars = round-4 robustness runs (kind=robust), ${loops[3].f}; ${robust[0].games} games per bar.`);

// 7. The strategy (1:45) — the heart of the pitch ------------------------------------------------------------------------
s = slide();
head(s, CHAP[4], 'Our strategy: one match, start to finish');
const steps = [
  ['Auction', K.spice, [
    `Values every outpost from its zones' demand, then bids with a ${reg('valuation safety margin %', pc(P.a1_haircut), SRC.champ)}% safety margin.`,
    `No outpost yet with ≤ ${reg('must-win auctions left', P.must_win_rounds_left, SRC.champ)} auctions left? It raises its cap to ${reg('must-win cash share %', pc(P.must_win_cap_frac), SRC.champ)}% of spendable cash.`,
    `Bids at the last second (${reg('snipe round trip ms', tls[5], SRC.status)} ms round trip), so rivals can't react.`]],
  ['Supply', K.teal, [
    `Keeps ${nf(reg('cash kept after auction', P.reserve_cash, SRC.champ))} credits back, so it can always buy spice.`,
    `Orders expected sales + ${reg('stock buffer %', pc(P.stock_buffer_frac), SRC.champ)}% buffer: few stock-outs, little waste.`,
    'Stays out of the market until its first spice arrives.']],
  ['Pricing', K.gold, [
    'Rivals\' prices are hidden, so it re-learns from its own sales, every tick, how much customers buy and how price-sensitive they are.',
    'Then sets the price that earns the most.']],
  ['Endgame', K.green, [
    `Finds out how long the game is with one quick test of the contract limit (a ${reg('probe limit ticks', probe[1], SRC.review)}-tick limit → ${reg('probe T low', probe[2], SRC.review)}–${reg('probe T high', probe[3], SRC.review)} ticks).`,
    'Plans stock and contracts to land on the last tick with little left over.']],
];
steps.forEach(([t, col, lines], i) => {
  const x = X0 + i * 2.25;
  card(s, `st${i}`, x, 1.3, 2.1, 3.75);
  s.addShape(pres.shapes.RECTANGLE, { objectName: `sb${i}`, x, y: 1.3, w: 2.1, h: 0.07, fill: { color: col }, line: { color: col, width: 0 } });
  T(s, `${i + 1}. ${t}`, { objectName: `stt${i}`, x: x + 0.12, y: 1.45, w: 1.9, h: 0.35, fontSize: 15, bold: true, color: col });
  bullets(s, `std${i}`, lines, x + 0.06, 1.85, 1.98, 3.15, 12);
  [`st${i}`, `sb${i}`, `stt${i}`, `std${i}`].forEach(k => appear(k, 200 + i * 400));
});
notes(s, `[5:00–6:45] This is the slide to take your time on — what all that practice produced. Walk left to right through a match: auction → supply → pricing → endgame. Every number here is one of the ${reg('champion tuned settings', Object.keys(P).length, SRC.champ)} settings the practice loops chose (${SRC.champ}); the game-length probe is from ${SRC.review}; the snipe round trip from ${SRC.status}.`);

// 8. Live: fast + reliable (0:45) ---------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[4], 'Live: it thinks in microseconds and keeps itself running');
kpi(s, 'q0', X0, 1.35, 2.1, `${reg('µs per bid', sp.bid[1], SRC.review)} µs`, 'to decide a bid', K.teal);
kpi(s, 'q1', X0 + 2.25, 1.35, 2.1, `${reg('µs per tick', sp.bid[2], SRC.review)} µs`, 'to plan a whole tick', K.teal);
kpi(s, 'q2', X0 + 4.5, 1.35, 2.1, `${reg('p99 µs', sp.bid[3], SRC.review)} µs`, `slowest 1% of ticks, out of ${nf(num(reg('tick budget ms', sp.bid[4], SRC.review)))} ms`, K.teal);
kpi(s, 'q3', X0 + 6.75, 1.35, 2.1, `${reg('real-server errors', refErr[1], SRC.status)} errors`, `in ${reg('real-server seat-games', refErr[3], SRC.status)} bot-games on the organizers' server`, K.green);
bullets(s, 'b', [
  'Same compiled C++ decision code as our practice arena — what we test is exactly what plays.',
  `Self-healing launcher: if anything stops the bot it restarts and rejoins the game (up to ${reg('launcher restarts', maxRestarts, 'scripts/run-champion.sh')} times); https-ready through a built-in secure tunnel.`,
  'Reads the phase (lobby, auction, playing, finished) after every reconnect instead of trusting a timer.',
], X0, 2.7, CW, 2.3, 14);
['q0', 'q1', 'q2', 'q3'].forEach((p, i) => ['c', 'v', 'l'].forEach(q => appear(p + q, 200 + i * 150))); appear('b', 1000);
notes(s, `[6:45–7:30] Speed is not the strategy, but it frees all the time for the market. Sources: ${SRC.review} (decision times), ${SRC.status} (real-server runs), scripts/run-champion.sh (supervisor, tunnel).`);

// 9. Between rounds (0:45) ----------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[5], 'Between rounds, we adapt in minutes');
const loopSteps = [['Record', 'Every action and every price we saw is saved as a flight record of the round.'],
  ['Replay', 'We load the round\'s observed map and settings into our fast copy of the game.'],
  ['Re-tune', `Thousands of games in minutes (${reg('final-like games/s again', k3(/final-like games\/s/), SRC.x3)} per second) re-check our settings for that world.`],
  ['Reconnect', 'Only a change that wins in the simulator and passes our tests goes in — then the bot rejoins the next lobby.']];
loopSteps.forEach(([t, d], i) => {
  const x = X0 + i * 2.25;
  card(s, `bs${i}`, x, 1.4, 2.1, 2.3);
  T(s, `${i + 1}. ${t}`, { objectName: `bst${i}`, x: x + 0.12, y: 1.5, w: 1.9, h: 0.35, fontSize: 15, bold: true, color: K.spice });
  T(s, d, { objectName: `bsd${i}`, x: x + 0.12, y: 1.9, w: 1.88, h: 1.75, fontSize: 12 });
  [`bs${i}`, `bst${i}`, `bsd${i}`].forEach(k => appear(k, 200 + i * 300));
});
T(s, 'The rules allow it — edit → test → reconnect between rounds — and our fast simulator makes it safe to do in a short break.', { objectName: 'o', x: X0, y: 3.95, w: CW, h: 0.6, fontSize: 15, bold: true, color: K.ink });
appear('o', 1500);
notes(s, `[7:30–8:15] The rule is from the organizers' kick-off deck (${ORG}). Our discipline: the break is short, so no untested change ever goes live — if nothing clearly helps, we keep the bot as it is (team/COMPETITION_DAY.md).`);

// 10. How we played the three rounds (1:00) ------------------------------------------------------------------------------
s = slide();
head(s, CHAP[5], 'How we played the three rounds');
const dash = v => (v == null || v === '' ? '—' : typeof v === 'number' ? nf(v) : String(v));
const rrows = [[{ text: 'Round', options: { bold: true } }, { text: 'Net worth', options: { bold: true } }, { text: 'Rank', options: { bold: true } }, { text: 'Outposts won', options: { bold: true } }, { text: 'What we adapted afterwards', options: { bold: true } }]]
  .concat(RND.rounds.map(r => [String(r.round), dash(reg(`round ${r.round} net worth`, r.net_worth ?? '—', RJ)), dash(reg(`round ${r.round} rank`, r.rank ?? '—', RJ)) + (r.rank != null && r.teams ? ` / ${r.teams}` : ''), dash(r.outposts_won), dash(r.adapted_after)]));
s.addTable(rrows, { objectName: 'rt', x: X0, y: 1.3, w: CW, colW: [0.8, 1.6, 0.9, 1.4, 4.2], fontFace: BODY, fontSize: 13, color: K.ink, border: { type: 'solid', color: K.line, pt: 0.75 }, fill: { color: K.card }, rowH: 0.45 });
log(rrows.map(r => r.map(c => (typeof c === 'string' ? c : c.text)).join(' | ')).join('\n'));
const st = RND.standing || {};
T(s, played.length
  ? `Standing after ${played.length} round${played.length > 1 ? 's' : ''}: ${dash(st.total_net_worth)} total net worth, rank ${dash(st.rank)}.${st.takeaway ? ' ' + st.takeaway : ''}`
  : 'To be filled after the rounds.',
  { objectName: 'rs', x: X0, y: 3.45, w: CW, h: 0.9, fontSize: played.length ? 15 : 18, bold: true, color: played.length ? K.ink : K.spice });
appear('rt', 200); appear('rs', 800);
notes(s, `[8:15–9:15] ${played.length ? 'Walk through each round: score, rank, and why — then what we changed and whether it paid off.' : '(Fill deck/rounds.json after the rounds, then: cd deck && node build_deck.js.)'} Standings = sum of net worth over the three rounds (${ORG}). Source: ${RJ}.`);

// 11. Watch + scale (0:30) -------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[5], 'We can watch every game — and play more in the cloud');
s.addImage({ objectName: 'im0', path: IMG('game.png'), x: X0, y: 1.25, w: 5.35, h: 3.01 });
log('[screenshot: strategy map "watch a game"]');
kpi(s, 'w0', X0 + 5.55, 1.25, 3.35, nf(reg('AWS games queued', jobGames, 'deploy/aws/jobs/*.json')), `games ready in ${reg('AWS job files', jobFiles.length, 'deploy/aws/jobs/')} cloud experiments`, K.teal);
bullets(s, 'b', [
  'Strategy map: replay any game on the real map — zones, outposts, owners, score over time.',
  `Cloud runs at the lowest priority (nice ${reg('AWS nice level', niceLvl, 'deploy/aws/run.sh')}) and resume where they stopped.`,
], X0 + 5.55, 2.65, 3.35, 2.4, 12);
appear('im0', 200); ['w0c', 'w0v', 'w0l'].forEach(k => appear(k, 600)); appear('b', 1000);
notes(s, `[9:15–9:45] Optional if time is short. Screenshot taken from our own dashboard (team/dashboard.py) by deck/shots.mjs. Cloud jobs: deploy/aws/jobs/*.json; plan of ${reg('AWS job ideas', JOBS.length, SRC.review)} experiments in ${SRC.review} §3.`);

// 12. Close (0:15) ---------------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[5], 'Why it ranks where it ranks');
bullets(s, 'b', [
  'It plays an exact copy of the game, practised on thousands of worlds it had never seen.',
  'Every setting it carries had to win twice: once in practice, once on fresh games.',
  'It values each outpost, buys just enough, learns prices live, and knows when the game ends.',
  'Between rounds we adapt fast — and never with an untested change.',
], X0, 1.35, CW, 2.6, 17);
T(s, 'Thank you! Questions?', { objectName: 'ty', x: X0, y: 4.2, w: CW, h: 0.6, fontSize: 26, bold: true, color: K.spice });
appear('b', 200); appear('ty', 1100);
notes(s, `[9:45–10:00] Close on the four reasons, then open Q&A (5 minutes). Backup numbers for questions: deck/numbers.json; the full record is docs/DESIGN_RECORD.html. Next improvement in the pipeline: ${pct(fresh500.A2)} in practice games (A+2, ${SRC.status}).`);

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
