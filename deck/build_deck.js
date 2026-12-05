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
// THE STORY — what our solution does, told in the order we built it. No agenda slide: each slide's kicker names
// its chapter, so the chapters show up as you go (and as section labels on the dashboard's /deck page).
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
const IMG = name => { const p = path.join(__dirname, 'assets', name); if (!fs.existsSync(p)) throw new Error(`build_deck: missing deck/assets/${name} (node deck/shots.mjs)`); return p; };
const live = `${CH.runtime === 'cpp' ? 'C++' : 'Python'} live bot`;

// 1. Title -------------------------------------------------------------------------------------------------------
let s = slide('TITLE');
Object.assign(MODEL[MODEL.length - 1], { kicker: 'SpiceRush', title: 'How we taught a bot to run spice outposts' });
T(s, 'SpiceRush', { objectName: 'logo', x: X0, y: 1.25, w: CW, h: 0.9, fontSize: 48, bold: true, color: 'FFFFFF' });
T(s, 'How we taught a bot to run spice outposts', { objectName: 'sub', x: X0, y: 2.15, w: CW, h: 0.5, fontSize: 22, color: 'F2D7C6' });
T(s, `Six steps, in the order we took them — from reading the rules to a ${reg('live runtime', live, SRC.champ)} that plays the final on its own.`,
  { objectName: 'champ', x: X0, y: 2.95, w: 7.6, h: 0.7, fontSize: 15, color: 'D9D4CC' });
['logo', 'sub', 'champ'].forEach((k, i) => appear(k, 150 + i * 350));
notes(s, 'Hi! This is SpiceRush. We will walk you through what we built, in the order we built it: understand the game, copy it exactly, practise on unseen worlds, let the bot improve itself, play live, and get ready for the final.');

// 2. The game -------------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[0], 'A trading game against ~20 other teams');
[[reg('tick length (s)', fact.tick, SRC.facts) + ' s', 'per tick: buy spice, set prices, sell'],
 ['≈ ' + reg('playing ticks', fact.ticks, SRC.facts), 'ticks in a match'],
 [reg('outposts', fact.stores[1], SRC.facts) + ' · max ' + reg('max per team', fact.stores[2], SRC.facts), 'outposts, won at auction one by one'],
 [reg('final rounds', fact.rounds[1], SRC.facts) + ' maps', `${fact.rounds[1]} final rounds, ${fact.rounds[2]} different maps`],
].forEach(([v, l], i) => { kpi(s, `k${i}`, X0 + i * 2.25, 1.35, 2.1, v, l); ['c', 'v', 'l'].forEach(q => appear(`k${i}${q}`, 200 + i * 150)); });
bullets(s, 'b', [
  'Your score is your cash plus what your stock and supplier contracts are worth.',
  'An outpost only earns if you win it at the auction — so every bid matters.',
  'Rivals\' prices are hidden. We see ratings and the leaderboard, and we learn demand from our own sales.',
  `So we set ourselves one goal: a bot that plays all ${fact.rounds[1]} rounds well on maps it has never seen.`,
], X0, 2.65, CW, 2.35, 15);
appear('b', 900);
notes(s, `First we read every rule and asked the organizers about the rest. Sources: ${SRC.facts}.`);

// 3. The twin -------------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[1], 'We rebuilt the game server in C++ — exactly');
T(s, 'To practise thousands of times, we needed the game on our laptops. We rewrote the organizers\' server rules in C++, then proved it: we recorded real games and replayed every action in our copy.',
  { objectName: 'i', x: X0, y: 1.3, w: CW, h: 0.8, fontSize: 15 });
kpi(s, 'p0', X0, 2.35, 2.1, `${reg('parity team-ticks identical', par.teamOk, SRC.x5a + ' + ' + SRC.x5b)}/${reg('parity team-ticks', par.teamN, SRC.x5a + ' + ' + SRC.x5b)}`, 'team-ticks identical (cash, score)', K.green);
kpi(s, 'p1', X0 + 2.25, 2.35, 2.1, `${reg('parity store-ticks identical', par.storeOk, SRC.x5a + ' + ' + SRC.x5b)}/${reg('parity store-ticks', par.storeN, SRC.x5a + ' + ' + SRC.x5b)}`, 'outpost-ticks identical (rating, stock)', K.green);
kpi(s, 'p2', X0 + 4.5, 2.35, 2.1, `${reg('auction rounds matching', par.aucOk, SRC.x5a + ' + ' + SRC.x5b)}/${reg('auction rounds', par.aucN, SRC.x5a + ' + ' + SRC.x5b)}`, 'auction rounds, same winner', K.green);
kpi(s, 'p3', X0 + 6.75, 2.35, 2.1, `${reg('max score diff', par.maxDiff, SRC.x5a)}`, `score difference after ${reg('live actions replayed', par.actions, SRC.x5c)} live actions`, K.teal);
T(s, 'Every number matched. From here on, a game on our laptop is a game on their server.', { objectName: 'o', x: X0, y: 3.75, w: CW, h: 0.5, fontSize: 15, bold: true, color: K.spice });
appear('i', 150); ['p0', 'p1', 'p2', 'p3'].forEach((p, i) => ['c', 'v', 'l'].forEach(q => appear(p + q, 600 + i * 200))); appear('o', 1600);
notes(s, `Two recorded games on the organizers' Java server, replayed action by action. Sources: ${SRC.x5a}, ${SRC.x5b}, ${SRC.x5c}.`);

// 4. Practice arena ---------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[1], 'A practice arena that plays games by the thousand');
kpi(s, 'x0', X0, 1.35, 2.1, `${reg('final-like games/s', k3(/final-like games\/s/), SRC.x3)}`, 'final-size games per second on one laptop', K.teal);
kpi(s, 'x1', X0 + 2.25, 1.35, 2.1, `×${reg('thread speed-up', k3(/speed-up/), SRC.x3)}`, 'faster by using every core', K.teal);
kpi(s, 'x2', X0 + 4.5, 1.35, 2.1, `${reg('short games/s', k3(/short games/), SRC.x3)}`, 'short games per second', K.teal);
kpi(s, 'x3', X0 + 6.75, 1.35, 2.1, `${reg('hours per 100k', k3(/hours for 100k/), SRC.x3)} h`, 'for 100,000 final-size games', K.teal);
bullets(s, 'b', [
  'Fair by design: in game number N every strategy meets the same map, the same hidden settings and the same dice — so a difference in score comes from the strategy, not from luck.',
  'Strategies rotate through the seats, so nobody keeps the "good chair".',
  'Results are saved in small pieces: a long run can stop and pick up exactly where it left off.',
], X0, 2.7, CW, 2.3, 15);
['x0', 'x1', 'x2', 'x3'].forEach((p, i) => ['c', 'v', 'l'].forEach(q => appear(p + q, 200 + i * 150))); appear('b', 1000);
notes(s, `Batch runner: spicesim batch (common random numbers, rotated seats, resumable shards). Source: ${SRC.x3}.`);

// 5. Unseen worlds ---------------------------------------------------------------------------------------------------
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
notes(s, `Sources: ${SRC.facts} (map sizes of the final), ${SRC.mapgen} (generator and priors).`);

// 6. Self-improvement loops --------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'The bot tries ideas on itself — and keeps only the good ones');
s.addChart(pres.charts.BAR, [{ name: 'ideas and checks', labels: loops.map((l, i) => `Round ${i + 1}`), values: loops.map(l => reg(`${l.L} rows`, l.rows, l.f)) }],
  { ...chartBase, objectName: 'ch', x: X0, y: 1.25, w: 4.3, h: 3.75, barDir: 'col', chartColors: [K.teal], showLegend: false, showTitle: true, title: 'Ideas and checks per round', titleFontSize: 13, titleColor: K.ink });
const lrows = [[{ text: 'Round', options: { bold: true } }, { text: 'Games played', options: { bold: true } }, { text: 'Kept', options: { bold: true } }]]
  .concat(loops.map((l, i) => [`Round ${i + 1}`, (l.partial ? '≥ ' : '') + nf(reg(`${l.L} games`, l.games, l.f)), String(reg(`${l.L} accepted`, accepted[l.L], i === 1 ? SRC.l2c : i === 3 ? SRC.l4c : l.f))]));
s.addTable(lrows, { objectName: 'tb', x: X0 + 4.6, y: 1.3, w: 4.3, colW: [1.2, 1.9, 1.2], fontFace: BODY, fontSize: 13, color: K.ink, border: { type: 'solid', color: K.line, pt: 0.75 }, fill: { color: K.card }, rowH: 0.36 });
log(lrows.map(r => r.map(c => (typeof c === 'string' ? c : c.text)).join(' | ')).join('\n'));
T(s, 'Each round: take today\'s best bot, change one thing, play the same games with and without it. Most ideas lose — and that is the point: only what clearly helps survives.',
  { objectName: 'tx', x: X0 + 4.6, y: 3.3, w: 4.3, h: 1.7, fontSize: 13 });
appear('ch', 200); appear('tb', 700); appear('tx', 1200);
notes(s, `Rounds = docs/results/LOOP*/hypotheses.jsonl. Round 1 logs no per-row game count (200 per tuning run, 300 per validation length, from ${SRC.loop1}), hence ≥.`);

// 7. The gate ---------------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'A strict judge decides what stays');
card(s, 'g', X0, 1.3, 4.2, 2.3);
T(s, 'A change is kept only if', { objectName: 'gt', x: X0 + 0.15, y: 1.4, w: 3.9, h: 0.35, fontSize: 15, bold: true, color: K.spice });
T(s, gateText, { objectName: 'gd', x: X0 + 0.15, y: 1.8, w: 3.9, h: 1.7, fontSize: 13 });
const fA = reg('A+ vs A sim 500', num(fresh[3]), SRC.status), fA2 = reg('A+2 vs A sim 500', num(fresh[6]), SRC.status);
const mA = reg('A+ vs A MC length', num(fresh[9]), SRC.status), mA2 = reg('A+2 vs A MC length', num(fresh[10]), SRC.status);
s.addChart(pres.charts.BAR, [{ name: '500 ticks', labels: ['Improvement 1', 'Improvement 2'], values: [+((fA - 1) * 100).toFixed(1), +((fA2 - 1) * 100).toFixed(1)] },
  { name: 'random length', labels: ['Improvement 1', 'Improvement 2'], values: [+((mA - 1) * 100).toFixed(1), +((mA2 - 1) * 100).toFixed(1)] }],
  { ...chartBase, objectName: 'wc', x: X0 + 4.5, y: 1.25, w: 4.4, h: 2.6, barDir: 'col', chartColors: [K.gold, K.spice], showLegend: true, legendPos: 'b', valAxisTitle: 'score gain %', showValAxisTitle: true, valAxisTitleFontSize: 10, dataLabelFormatCode: '+0.0"%"', valAxisMinVal: 0, showTitle: true, title: 'Re-tested on games it had never seen', titleFontSize: 13 });
T(s, `Then a second, independent exam: ${reg('fresh paired games', fresh[2], SRC.status)} brand-new games (seeds from ${reg('fresh seed start', fresh[1], SRC.status)}). The two improvements that passed held up: ${pct(fA)} and ${pct(fA2)} in final-length games.`,
  { objectName: 'wct', x: X0, y: 3.95, w: CW, h: 0.9, fontSize: 13 });
appear('g', 200); appear('gt', 200); appear('gd', 200); appear('wc', 800); appear('wct', 1300);
notes(s, `Improvement 1 = long-game discount 4 + supplier-price cap 6 (A+); improvement 2 = stronger discount from 250 ticks + cap (A+2), both on top of the champion. Sources: ${SRC.l4c} (gate wording), ${SRC.status} (independent fresh-seed check).`);

// 8. Robustness -------------------------------------------------------------------------------------------------------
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
notes(s, `Bars = round-4 robustness runs (kind=robust), ${loops[3].f}; ${robust[0].games} games per bar.`);

// 9. Anatomy of the champion -------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[4], 'Inside the bot that plays for us');
const feats = [
  ['Values every outpost', `Before each auction it estimates what an outpost will earn, then bids with a ${reg('valuation safety margin %', Math.round(CH.params.a1_haircut * 100), SRC.champ)}% safety margin.`],
  ['Keeps cash to trade', `It holds back ${nf(reg('cash kept after auction', CH.params.reserve_cash, SRC.champ))} credits after the auctions, so it can always buy spice.`],
  ['Learns demand live', 'Rivals\' prices are hidden, so it re-learns how much customers buy — and how price-sensitive they are — from its own sales, every tick.'],
  ['Knows the game length', `One quick test of the contract limit tells it how long the game is (a ${reg('probe limit ticks', probe[1], SRC.review)}-tick limit → ${reg('probe T low', probe[2], SRC.review)}–${reg('probe T high', probe[3], SRC.review)} ticks) and it plans for that.`],
  ['Bids at the last second', `A separate "sniper" thread places the final bid just before the auction closes (${reg('snipe round trip ms', tls[5], SRC.status)} ms round trip).`],
  ['Tuned, not guessed', `${reg('champion tuned settings', Object.keys(CH.params).length, SRC.champ)} settings, each chosen by the practice loops on unseen worlds.`],
];
feats.forEach(([t, d], i) => {
  const x = X0 + (i % 3) * 2.98, y = 1.3 + Math.floor(i / 3) * 1.85;
  card(s, `f${i}`, x, y, 2.8, 1.7, i === 5 ? K.soft : K.card);
  T(s, t, { objectName: `ft${i}`, x: x + 0.13, y: y + 0.1, w: 2.55, h: 0.35, fontSize: 14, bold: true, color: K.spice });
  T(s, d, { objectName: `fd${i}`, x: x + 0.13, y: y + 0.5, w: 2.55, h: 1.15, fontSize: 12 });
  [`f${i}`, `ft${i}`, `fd${i}`].forEach(k => appear(k, 200 + i * 200));
});
notes(s, `Settings from ${SRC.champ}; game-length probe from ${SRC.review}; snipe round trip from ${SRC.status}.`);

// 10. Fast where it matters --------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[4], 'It thinks in microseconds');
kpi(s, 'q0', X0, 1.35, 2.1, `${reg('µs per bid', sp.bid[1], SRC.review)} µs`, 'to decide a bid', K.teal);
kpi(s, 'q1', X0 + 2.25, 1.35, 2.1, `${reg('µs per tick', sp.bid[2], SRC.review)} µs`, 'to plan a whole tick', K.teal);
kpi(s, 'q2', X0 + 4.5, 1.35, 2.1, `${reg('p99 µs', sp.bid[3], SRC.review)} µs`, 'even in the slowest 1% of ticks', K.teal);
kpi(s, 'q3', X0 + 6.75, 1.35, 2.1, `${nf(num(reg('tick budget ms', sp.bid[4], SRC.review)))} ms`, 'time available per tick', K.spice);
bullets(s, 'b', [
  'The decision code is plain, compiled C++ — the very same code that runs in our practice arena, so what we test is exactly what plays.',
  'Three connections stay open all game (orders, live events, last-second bids), so nothing waits on a handshake.',
  `Its thinking takes about ${(num(sp.bid[2]) / (num(sp.bid[4]) * 1000) * 100).toFixed(4)}% of each tick. The rest of the time it simply waits for the market.`,
], X0, 2.7, CW, 2.3, 15);
['q0', 'q1', 'q2', 'q3'].forEach((p, i) => ['c', 'v', 'l'].forEach(q => appear(p + q, 200 + i * 150))); appear('b', 1000);
notes(s, `Source: ${SRC.review} (measured decision times).`);

// 11. Ready for anything on the day -------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[4], 'Built to keep playing, whatever happens');
const rel = [
  ['Self-healing launcher', `One command starts the bot; if anything stops it, it restarts and picks the game back up (up to ${reg('launcher restarts', maxRestarts, 'scripts/run-champion.sh')} times). A wrong key stops it cleanly instead.`],
  ['https-ready', 'If the final server uses https, the launcher opens a small secure tunnel by itself — nothing to set up on the day.'],
  ['Proven on the real server', `${reg('real-server seat-games', refErr[3], SRC.status)} bot-games on the organizers' own server software, ${reg('real-server errors', refErr[1], SRC.status)} errors.`],
  ['A checklist for the day', 'Build, health check, launch, watch — written down step by step so the day is calm.'],
];
rel.forEach(([t, d], i) => {
  const x = X0 + (i % 2) * 4.5, y = 1.3 + Math.floor(i / 2) * 1.85;
  card(s, `r${i}`, x, y, 4.35, 1.7);
  T(s, t, { objectName: `rt${i}`, x: x + 0.15, y: y + 0.1, w: 4.05, h: 0.35, fontSize: 15, bold: true, color: i === 2 ? K.green : K.spice });
  T(s, d, { objectName: `rd${i}`, x: x + 0.15, y: y + 0.5, w: 4.05, h: 1.15, fontSize: 13 });
  [`r${i}`, `rt${i}`, `rd${i}`].forEach(k => appear(k, 200 + i * 250));
});
notes(s, `Sources: scripts/run-champion.sh (supervisor, tunnel), ${SRC.status} (real-server runs), team/COMPETITION_DAY.md.`);

// 12. Watching it think ------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[5], 'We can watch every game it plays');
s.addImage({ objectName: 'im0', path: IMG('game.png'), x: X0, y: 1.25, w: 5.35, h: 3.01 });
s.addImage({ objectName: 'im1', path: IMG('tree.png'), x: X0 + 5.55, y: 1.25, w: 3.35, h: 1.88 });
log('[screenshots: strategy map "watch a game", team dashboard]');
bullets(s, 'b', [
  'Strategy map: replay any game on the real map — zones, outposts, owners, score over time.',
  'Team dashboard: who is doing what, live.',
  'This presentation is also on the dashboard, built from the same data.',
], X0 + 5.55, 3.25, 3.35, 1.8, 12);
appear('im0', 200); appear('im1', 600); appear('b', 1000);
notes(s, 'Screenshots taken from our own dashboard (team/dashboard.py) by deck/shots.mjs.');

// 13. Scale out ---------------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[5], 'More games than a laptop can play: the cloud');
kpi(s, 'w0', X0, 1.35, 2.85, nf(reg('AWS games queued', jobGames, 'deploy/aws/jobs/*.json')), 'games ready to run in the cloud', K.teal);
kpi(s, 'w1', X0 + 3.0, 1.35, 2.85, `${reg('AWS job files', jobFiles.length, 'deploy/aws/jobs/')}`, 'experiments, each made from our current champion', K.teal);
kpi(s, 'w2', X0 + 6.0, 1.35, 2.85, `${reg('AWS job ideas', JOBS.length, SRC.review)}`, 'cloud experiments planned in total', K.teal);
bullets(s, 'b', [
  'One command ships the engine, builds it on the server and starts a run that survives a dropped connection.',
  `It runs at the lowest priority (nice ${reg('AWS nice level', niceLvl, 'deploy/aws/run.sh')}), next to the server's other work, and resumes where it stopped.`,
  `First up: ${JOBS.slice(0, 3).map(j => j.name.toLowerCase()).join('; ')}.`,
], X0, 2.7, CW, 2.3, 14);
['w0', 'w1', 'w2'].forEach((p, i) => ['c', 'v', 'l'].forEach(q => appear(p + q, 200 + i * 150))); appear('b', 900);
notes(s, `Job configs: deploy/aws/jobs/*.json (python deploy/aws/make_jobs.py). Plan: ${SRC.review} §3.`);

// 14. Ready ---------------------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[5], 'Ready for the final');
kpi(s, 'z0', X0, 1.35, 2.85, reg('live runtime short', CH.runtime === 'cpp' ? 'C++' : 'Python', SRC.champ), `our champion, the ${CH.strategy} bot`, K.spice);
kpi(s, 'z1', X0 + 3.0, 1.35, 2.85, `${pct(fA2)}`, 'next improvement in practice games, being confirmed at scale', K.green);
kpi(s, 'z2', X0 + 6.0, 1.35, 2.85, `${reg('final rounds again', fact.rounds[1], SRC.facts)} maps`, 'unseen maps — exactly what it trained for', K.teal);
bullets(s, 'b', [
  'It plays an exact copy of the game, learned on thousands of worlds it had never seen.',
  'Every change it carries had to win twice: once in practice, once on fresh games.',
  'On the day, one command starts it — and it keeps itself running.',
], X0, 2.7, CW, 2.0, 16);
T(s, 'Thank you!', { objectName: 'ty', x: X0, y: 4.55, w: CW, h: 0.5, fontSize: 22, bold: true, color: K.spice });
['z0', 'z1', 'z2'].forEach((p, i) => ['c', 'v', 'l'].forEach(q => appear(p + q, 200 + i * 150))); appear('b', 900); appear('ty', 1500);
notes(s, `Next improvement = A+2 vs champion on fresh seeds (${SRC.status}); it becomes the champion only if the large cloud test agrees.`);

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
