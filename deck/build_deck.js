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
// THE STORY — a 10-minute pitch (+5 min Q&A): the game, how we learn without fooling ourselves, six things the data
// taught us (each one a human "aha": what we believed, what the data said, what we changed), the bot those lessons
// built, and the final. Each slide's kicker names its chapter (section labels on the dashboard's /deck page).
// Speaker notes start with a timing cue and credit who found it.
const CHAP = ['1 · The game', '2 · How we learn without fooling ourselves', '3 · What the data taught us',
  '4 · The bot those lessons built', '5 · The final'];
// insight sources (teammates' result write-ups) — every number below is matched out of these files
const SRCI = { bid: 'docs/results/bidding/README.md', play: 'docs/results/playing-research/README.md', disc: 'docs/results/discount-fields/README.md',
  rule: 'docs/results/referee-rule/README.md', algo: 'team/ALGO_DECISIONS.md' };
const BID = rd(SRCI.bid), PLAY = rd(SRCI.play), DISC = rd(SRCI.disc), RULE = rd(SRCI.rule), ALGO = rd(SRCI.algo);
const bidCheap = must(BID, /every store sold for \*\*(\d+)-(\d+) credits\*\*/, 'live auction clearing prices');
const bidSpread = must(BID, /realized store profit in one 20-seat sim game ranged ([\d.]+)M-([\d.]+)M/, 'store profit spread');
const bidDNQ = must(BID, /\| selection 1\.5 only \|.*\*\*\+(\d+) \/ \+(\d+)\*\* \|/, 'selection-only DNQs');
const bidV1 = must(BID, /\| \*\*selection 1\.5 \+ jump 2000 \+ select_min_owned 1\*\* \| \*\*([\d.]+) \/ ([\d.]+) \/ ([\d.]+)\*\*/, 'selection+jump+guard (T unknown)');
const cens = must(PLAY, /in ~(\d+)\s*% of games the demand estimate stayed at the prior/, 'stuck estimator share');
const censWorth = must(PLAY, /worth \+(\d+)\s*% on average in those games \(up to x([\d.]+)\)/, 'value of the true settings');
const censGap = must(PLAY, /gap to the oracle: ([\d.]+)\s*% -> ([\d.]+)\s*%/, 'oracle gap before/after');
const valBid = must(PLAY, /bidding\.json`[^|]*\| median ([\d.]+) \[[^\]]+\], better (\d+)\s*% \| \*\*([\d.]+) \[([\d.]+), ([\d.]+)\]\*\*, p10 ([\d.]+), better (\d+)\s*%/, 'value bid T unknown vs known');
const v1Known = must(PLAY, /sniper \*\*([\d.]+)\*\* \[[^\]]+\], mixed \*\*([\d.]+)\*\* \[[^\]]+\]; p10 ([\d.]+)/, 'bidding-v1 with T known');
const finalChk = must(PLAY, /sniper median ([\d.]+) \[[^\]]+\], mixed ([\d.]+) \[[^\]]+\], better in (\d+)-(\d+)\s*%/, 'committed champion vs previous');
const discZoo = must(DISC, /\| 8 teams, zoo \| ([\d.]+) \[[^\]]+\] harm \|[^|]*\| \*\*([\d.]+) \[/, 'discount on the 8-team zoo field');
const discClone = must(DISC, /\| 20 teams, 19xA \| ([\d.]+) PASS \|[^|]*\| \*\*([\d.]+) \[/, 'discount next to clones');
const discAuc = must(DISC, /auction outcome was identical in (\d+)\s*% of the pairs/, 'auction identical share');
const aaRow = must(RULE, /\| A\/A: [^|]*\| (REJECT) \| (INCONCLUSIVE) \|/, 'A/A verdicts');
const a2 = must(ALGO, /\| A2 \|[^|]*\|[^|]*\*\*([\d.]+) \/ ([\d.]+) vs tuned A1\*\*[^\n]*tie, ([\d\s]+)× slower/, 'A2 Monte Carlo vs A1');
const a3 = must(ALGO, /\| A3 \|[^|]*\|[^|]*\*\*([\d.]+) \/ ([\d.]+) vs tuned A1\*\*/, 'A3 learned vs A1');
const cfc = must(ALGO, /CfC \(liquid, ncps\)[^\n]*MAE \*\*([\d.]+)\*\*[^\n]*exact formula: MAE ([\d.]+)/, 'CfC vs exact formula');
const x19 = must(STATUS, /DONE X19 [^\n]*?(\d+)k paired games each\): A_disc vs A x([\d.]+) \[[^\]]+\] at 500 ticks, x([\d.]+)/, 'X19');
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
const ORG = 'docs/slides-competitors.html', ORGT = rd(ORG);
must(ORGT, /Between rounds: edit → test → reconnect/, 'organizers: between-rounds rule');
must(ORGT, /concurs 70% \+ pitch 30%/, 'organizers: final = 70% competition + 30% pitch');
const live = `${CH.runtime === 'cpp' ? 'C++' : 'Python'} live bot`;
const P = CH.params, pc = x => Math.round(x * 100);
for (const k of ['select_top_mult', 'select_min_owned', 'snipe_jump_min', 'snipe_jump_max', 'disc_max_rating', 'disc_min_rivals', 'price_discount_long', 'long_game_ticks', 'est_censored_lb'])
  if (P[k] === undefined) throw new Error(`build_deck: champion.json has no ${k} (the strategy slide describes it)`);
// deck/rounds.json: filled in after each scored round (null = not played yet); the slide says so until then
const RJ = 'deck/rounds.json', RND = js(RJ);
if (!Array.isArray(RND.rounds) || RND.rounds.length !== 3) throw new Error(`build_deck: ${RJ} must hold "rounds": [3 objects]`);
const played = RND.rounds.filter(r => r.net_worth != null);
const fresh500 = { A: num(fresh[3]), A2: num(fresh[6]) };

// one "aha" per slide: what we believed → what the data said → what we changed, then the numbers that prove it
const insight = (s, { believed, found, changed, kpis }) => {
  [['We believed', K.muted, believed], ['The data said', K.spice, found], ['So we changed', K.green, changed]].forEach(([h, col, body], i) => {
    const x = X0 + i * 3.0;
    card(s, `ic${i}`, x, 1.25, 2.85, 2.4);
    s.addShape(pres.shapes.RECTANGLE, { objectName: `ib${i}`, x, y: 1.25, w: 2.85, h: 0.07, fill: { color: col }, line: { color: col, width: 0 } });
    T(s, h, { objectName: `ih${i}`, x: x + 0.15, y: 1.4, w: 2.55, h: 0.32, fontSize: 14, bold: true, color: col });
    T(s, body, { objectName: `id${i}`, x: x + 0.15, y: 1.78, w: 2.58, h: 1.8, fontSize: 13 });
    [`ic${i}`, `ib${i}`, `ih${i}`, `id${i}`].forEach(k => appear(k, 200 + i * 500));
  });
  kpis.forEach(([v, l, col], i) => { kpi(s, `kk${i}`, X0 + i * 3.0, 3.85, 2.85, v, l, col || K.teal); ['c', 'v', 'l'].forEach(q => appear(`kk${i}${q}`, 1800 + i * 200)); });
};

// 1. Title (0:20) ------------------------------------------------------------------------------------------------
let s = slide('TITLE');
Object.assign(MODEL[MODEL.length - 1], { kicker: 'SpiceRush', title: 'What the data taught us about running spice outposts' });
T(s, 'SpiceRush', { objectName: 'logo', x: X0, y: 1.25, w: CW, h: 0.9, fontSize: 48, bold: true, color: 'FFFFFF' });
T(s, 'What the data taught us about running spice outposts', { objectName: 'sub', x: X0, y: 2.15, w: CW, h: 0.5, fontSize: 22, color: 'F2D7C6' });
T(s, `Six lessons — most of them surprises — and the ${reg('live runtime', live, SRC.champ)} they built.`,
  { objectName: 'champ', x: X0, y: 2.95, w: 7.6, h: 0.7, fontSize: 15, color: 'D9D4CC' });
['logo', 'sub', 'champ'].forEach((k, i) => appear(k, 150 + i * 350));
notes(s, `[0:00–0:20] Hi! We are SpiceRush. This is not a list of features — it is six times the data told us we were wrong, and what we did about it. (Pitch rules: ${ORG}.)`);

// 2. The game (0:40) -----------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[0], 'A trading game against ~20 other teams');
[[reg('tick length (s)', fact.tick, SRC.facts) + ' s', 'per tick: buy spice, set prices, sell'],
 ['≈ ' + reg('playing ticks', fact.ticks, SRC.facts), 'ticks in a match'],
 [reg('outposts', fact.stores[1], SRC.facts) + ' · max ' + reg('max per team', fact.stores[2], SRC.facts), 'outposts, won at auction one by one'],
 [reg('final rounds', fact.rounds[1], SRC.facts) + ' maps', `${fact.rounds[1]} scored rounds, ${fact.rounds[2]} different maps`],
].forEach(([v, l], i) => { kpi(s, `k${i}`, X0 + i * 2.25, 1.35, 2.1, v, l); ['c', 'v', 'l'].forEach(q => appear(`k${i}${q}`, 200 + i * 150)); });
bullets(s, 'b', [
  'Your score is your cash plus what your stock and supplier contracts are worth.',
  'An outpost only earns if you win it at the auction.',
  'Rivals\' prices are hidden: we learn demand only from our own sales.',
  'The map is new every round — so the bot has to understand, not memorise.',
], X0, 2.65, CW, 2.35, 15);
appear('b', 900);
notes(s, `[0:20–1:00] Keep it short: the four facts on top, then the one consequence — every map is new. Sources: ${SRC.facts}.`);

// 3. How we learn safely (1:00) ------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[1], 'Three habits that kept us honest');
[['An exact copy of the game', K.green, `We rebuilt the server's rules in C++ and replayed real games: ${reg('parity store-ticks identical', par.storeOk, SRC.x5a + ' + ' + SRC.x5b)}/${reg('parity store-ticks', par.storeN, SRC.x5a + ' + ' + SRC.x5b)} outpost-ticks identical. Then made it fast: ${reg('final-like games/s', k3(/final-like games\/s/), SRC.x3)} final-size games per second on a laptop.`],
 ['Worlds nobody has seen', K.teal, `Every practice game gets a freshly generated map (${reg('LV stores min', fact.lvStores[1], SRC.facts)}–${reg('LV stores max', fact.lvStores[2], SRC.facts)} outposts) and freshly drawn hidden rules, game length ${reg('length prior min', lenPrior[3], SRC.mapgen)}–${reg('length prior max', lenPrior[4], SRC.mapgen)} ticks.`],
 ['A strict judge', K.spice, 'Change one thing, play the same games with and without it, and keep it only if it wins game by game — then again on games it has never seen.'],
].forEach(([t, col, d], i) => {
  const x = X0 + i * 3.0;
  card(s, `h${i}`, x, 1.3, 2.85, 3.0);
  s.addShape(pres.shapes.RECTANGLE, { objectName: `hb${i}`, x, y: 1.3, w: 2.85, h: 0.07, fill: { color: col }, line: { color: col, width: 0 } });
  T(s, t, { objectName: `ht${i}`, x: x + 0.15, y: 1.45, w: 2.55, h: 0.35, fontSize: 16, bold: true, color: col });
  T(s, d, { objectName: `hd${i}`, x: x + 0.15, y: 1.9, w: 2.58, h: 2.3, fontSize: 13 });
  [`h${i}`, `hb${i}`, `ht${i}`, `hd${i}`].forEach(k => appear(k, 200 + i * 450));
});
T(s, 'Everything that follows was found this way — and most of it surprised us.', { objectName: 'o', x: X0, y: 4.5, w: CW, h: 0.45, fontSize: 15, bold: true });
appear('o', 1700);
notes(s, `[1:00–2:00] The method in one breath. Exact copy (X): ${SRC.x5a}, ${SRC.x5b}; speed ${SRC.x3}; generator ${SRC.mapgen} (priors by IOAN_REGELE). Same games with and without = common random numbers; judged per game, not on averages.`);

// 4. Lesson 1 — lucky wins (0:50) ------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[2], 'Lesson 1 · Our first "wins" were luck');
insight(s, {
  believed: `Early tuning found +${reg('vanished win 1 %', vanished[1], SRC.loop1)}% and +${reg('vanished win 2 %', vanished[2], SRC.loop1)}% — we thought we had improved the bot.`,
  found: `On fresh games both gains disappeared. And on the real server our old judge rejected the champion when it played… itself (verdict: ${reg('A/A old verdict', aaRow[1], SRCI.rule)}).`,
  changed: 'Every keeper is re-tested on brand-new games, and candidate and champion are compared inside the same game, so map and rival luck cancel out.',
  kpis: [[`${reg('X19 games per test (k)', x19[1], SRC.status)}k × 2`, 'paired games to settle one single question', K.teal],
    [fx(reg('fresh keeper ratio', num(fresh[11]), SRC.status)), `a real keeper held up on ${reg('fresh paired games', fresh[2], SRC.status)} new games`, K.green],
    [aaRow[2].toLowerCase(), 'champion vs itself under the per-game judge: no false alarm', K.spice]],
});
notes(s, `[2:00–2:50] The winner's curse: pick the best of many noisy tries and you mostly pick luck. Found by X in loop 1 (${SRC.loop1}); per-game referee rule by MATEI (${SRCI.rule}); the 2 × 100,000-game test is X19 (${SRC.status}).`);

// 5. Lesson 2 — simple + measured (0:50) -------------------------------------------------------------------------------
s = slide();
head(s, CHAP[2], 'Lesson 2 · Clever did not beat simple-and-measured');
insight(s, {
  believed: 'Monte Carlo look-ahead, gradient-boosted models and neural networks would value outposts and predict sales better than a formula.',
  found: `Against our tuned simple valuation they tied: Monte Carlo ${reg('A2 vs A1 field 1', a2[1], SRCI.algo)} / ${reg('A2 vs A1 field 2', a2[2], SRCI.algo)} at ${reg('A2 slowdown', a2[3].trim().replace(/\s/g, ','), SRCI.algo)}× the cost; the learned model ${reg('A3 vs A1 field 1', a3[1], SRCI.algo)} / ${reg('A3 vs A1 field 2', a3[2], SRCI.algo)}.`,
  changed: 'We kept the simple valuation and spent our time measuring and tuning it — and on the parts of the game nobody had looked at.',
  kpis: [[`${a2[1]} / ${a2[2]}`, 'Monte Carlo vs simple (1.00 = tie)', K.muted], [`${a3[1]} / ${a3[2]}`, 'learned model vs simple', K.muted],
    [`${reg('CfC MAE', cfc[1], SRCI.algo)} vs ${reg('exact formula MAE', cfc[2], SRCI.algo)}`, 'sales error: best neural net vs the exact formula', K.green]],
});
notes(s, `[2:50–3:40] MATEI built and tested all of these (${SRCI.algo}, docs/research/ALGOS_REPORT.md). Not wasted: knowing they tie told us where NOT to look.`);

// 6. Lesson 3 — sold out hides demand (0:50) ---------------------------------------------------------------------------
s = slide();
head(s, CHAP[2], 'Lesson 3 · A shop that always sells out learns nothing');
insight(s, {
  believed: 'The bot re-learns demand from its own sales every tick, so after a few ticks it knows its customers.',
  found: `In ~${reg('stuck estimator %', cens[1], SRCI.play)}% of games it never learned: the outpost sold out every tick, so every sale only said "at least this much". Knowing the truth was worth +${reg('worth of true settings %', censWorth[1], SRCI.play)}% in those games.`,
  changed: 'When we sell out, the bot now treats sales as a lower bound and raises its estimate until a tick leaves stock on the shelf.',
  kpis: [[`${reg('oracle gap before %', censGap[1], SRCI.play)}% → ${reg('oracle gap after %', censGap[2], SRCI.play)}%`, 'gap to a bot that knows the hidden rules', K.green],
    [`up to ×${reg('best game gain', censWorth[2], SRCI.play)}`, 'what knowing was worth in a stuck game', K.spice],
    [`~${cens[1]}%`, 'of games affected — invisible in averages', K.muted]],
});
notes(s, `[3:40–4:30] Found by IOAN_REGELE with a diagnostic that compares our estimate with the truth (${SRCI.play}, §1). Censored data: a sold-out shelf hides how many more customers wanted to buy.`);

// 7. Lesson 4 — discounts depend on neighbours (0:50) ------------------------------------------------------------------
s = slide();
head(s, CHAP[2], 'Lesson 4 · A discount only works next to similar shops');
insight(s, {
  believed: `Cutting our price by ${reg('discount credits', P.price_discount_long, SRC.champ)} credits in long games wins customers — it won big in our practice games.`,
  found: `It depended on the neighbours: customers follow ratings, and ratings reward being cheaper than the zone average. Next to shops priced like us it paid (×${reg('discount next to clones', discClone[1], SRCI.disc)}); next to extreme pricers it gave money away (×${reg('discount on zoo field', discZoo[1], SRCI.disc)}).`,
  changed: `A guard: discount only when ≥ ${reg('discount min rivals', P.disc_min_rivals, SRC.champ)} rival outposts share our zone and our rating is below ${reg('discount max rating', P.disc_max_rating, SRC.champ)}.`,
  kpis: [[`×${discZoo[1]} → ×${reg('guarded discount on zoo field', discZoo[2], SRCI.disc)}`, 'where it used to lose: now never worse', K.green],
    [`×${reg('guarded discount next to clones', discClone[2], SRCI.disc)}`, 'where it pays, it pays more', K.teal],
    [`×${reg('X19 discount 500 ticks', x19[2], SRC.status)}`, `discount alone vs our old bot, ${x19[1]}k paired games`, K.teal]],
});
notes(s, `[4:30–5:20] Found by MATEI (${SRCI.disc}): the auction was identical in ${reg('auction identical %', discAuc[1], SRCI.disc)}% of the pairs, so this is pure pricing. X19 (X, unguarded discount vs the old champion on our final-size field): ${SRC.status}.`);

// 8. Lesson 5 — the auction is almost free (0:50) ----------------------------------------------------------------------
s = slide();
head(s, CHAP[2], 'Lesson 5 · Which outposts you win beats any price');
insight(s, {
  believed: 'Outposts are expensive, and the money is made by pricing well once you have them.',
  found: `On the real server every outpost sold for ${reg('live clearing min', bidCheap[1], SRCI.bid)}–${reg('live clearing max', bidCheap[2], SRCI.bid)} credits, yet in one game an outpost earned ${reg('store profit min M', bidSpread[1], SRCI.bid)}M and another ${reg('store profit max M', bidSpread[2], SRCI.bid)}M. We took the first two we won, not the best two.`,
  changed: 'Rank every outpost, want only the best — but always take the first one, so we never end up empty-handed — and win them with one surprise jump bid.',
  kpis: [[`${bidCheap[1]}–${bidCheap[2]} credits`, 'what outposts really cost live', K.spice],
    [`+${reg('selection-only extra DNQ', bidDNQ[1], SRCI.bid)}`, 'empty-handed seats in our tests if picky without the guard', K.red],
    [`×${reg('selection+jump zoo', bidV1[1], SRCI.bid)}–${reg('selection+jump self', bidV1[2], SRCI.bid)}`, 'selection + jump + guard (length unknown)', K.green]],
});
notes(s, `[5:20–6:10] Found by MATEI from a live 20-bot match (${SRCI.bid}). "Never empty-handed": the first outpost is taken as before; pickiness starts from the second.`);

// 9. Lesson 6 — what you know changes the answer (0:50) -----------------------------------------------------------------
s = slide();
head(s, CHAP[2], 'Lesson 6 · The right bid depends on what you know');
insight(s, {
  believed: `Bidding an outpost's exact value was our best idea yet: ×${reg('value bid T unknown', valBid[1], SRCI.play)}, better in ${reg('value bid better % T unknown', valBid[2], SRCI.play)}% of games.`,
  found: `But the organizers announce the game length. Once our champion knows it, it values outposts properly too — and the exact value bid loses (×${reg('value bid T known', valBid[3], SRCI.play)}).`,
  changed: `No value bid. We kept what still wins with the length known — selection + jump — and now test with exactly the information we will have on the day.`,
  kpis: [[`×${valBid[1]} → ×${valBid[3]}`, 'same idea, one more fact known', K.red],
    [`×${reg('bidding-v1 sniper', v1Known[1], SRCI.play)} / ×${reg('bidding-v1 mixed', v1Known[2], SRCI.play)}`, 'what survived (two auction styles)', K.green],
    [`p10 ${reg('bidding-v1 p10', v1Known[3], SRCI.play)}`, 'the risk we accepted: a bad tenth of games', K.muted]],
});
notes(s, `[6:10–7:00] Found by IOAN_REGELE re-testing MATEI's bids with the game length known (${SRCI.play}, §2b). The lesson behind all six: test under the conditions you will actually play in.`);

// 10. The bot (1:20) ---------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'One match, start to finish');
const steps = [
  ['Auction', K.spice, [
    `Ranks every outpost; wants one only if it is in the top ×${reg('selection multiplier', P.select_top_mult, SRC.champ)} of its free slots.`,
    `Picky only once it owns ${reg('never-empty guard', P.select_min_owned, SRC.champ)} outpost: never empty-handed.`,
    `One last-second jump: high + ${nf(reg('jump min', P.snipe_jump_min, SRC.champ))}–${nf(reg('jump max', P.snipe_jump_max, SRC.champ))} credits.`]],
  ['Supply', K.teal, [
    `Keeps ${nf(reg('cash kept after auction', P.reserve_cash, SRC.champ))} credits back to always afford spice.`,
    `Orders expected sales + ${reg('stock buffer %', pc(P.stock_buffer_frac), SRC.champ)}% buffer.`]],
  ['Pricing', K.gold, [
    `Re-learns demand every tick${P.est_censored_lb ? ', even when it sells out' : ''}.`,
    'Discounts in long games only next to similar shops.']],
  ['Endgame', K.green, [
    `Probes the game length (a ${reg('probe limit ticks', probe[1], SRC.review)}-tick contract limit → ${reg('probe T low', probe[2], SRC.review)}–${reg('probe T high', probe[3], SRC.review)} ticks).`,
    'Lands stock and contracts on the last tick.']],
];
steps.forEach(([t, col, lines], i) => {
  const x = X0 + i * 2.25;
  card(s, `st${i}`, x, 1.25, 2.1, 2.7);
  s.addShape(pres.shapes.RECTANGLE, { objectName: `sb${i}`, x, y: 1.25, w: 2.1, h: 0.07, fill: { color: col }, line: { color: col, width: 0 } });
  T(s, `${i + 1}. ${t}`, { objectName: `stt${i}`, x: x + 0.12, y: 1.38, w: 1.9, h: 0.35, fontSize: 15, bold: true, color: col });
  bullets(s, `std${i}`, lines, x + 0.06, 1.78, 1.98, 2.12, 12);
  [`st${i}`, `sb${i}`, `stt${i}`, `std${i}`].forEach(k => appear(k, 200 + i * 400));
});
kpi(s, 'r0', X0, 4.08, 2.85, `×${reg('new champion vs previous, sniper', finalChk[1], SRCI.play)} / ×${reg('new champion vs previous, mixed', finalChk[2], SRCI.play)}`, 'vs our previous best bot, two auction styles', K.green);
kpi(s, 'r1', X0 + 3.0, 4.08, 2.85, `${reg('real-server errors', refErr[1], SRC.status)} errors`, `in ${reg('real-server seat-games', refErr[3], SRC.status)} bot-games on the organizers' server`, K.teal);
kpi(s, 'r2', X0 + 6.0, 4.08, 2.85, `${reg('µs per tick', sp.bid[2], SRC.review)} µs`, `to plan a tick (of ${nf(num(reg('tick budget ms', sp.bid[4], SRC.review)))} ms); restarts itself`, K.teal);
['r0', 'r1', 'r2'].forEach((p, i) => ['c', 'v', 'l'].forEach(q => appear(p + q, 1900 + i * 200)));
notes(s, `[7:00–8:20] Take your time here — every line is one of the lessons. Settings from ${SRC.champ} (${reg('champion tuned settings', Object.keys(P).length, SRC.champ)} in total); the comparison with our previous best is from ${SRCI.play} (seeds 500,000+). Live: same C++ decision code as the practice arena; self-healing launcher (up to ${reg('launcher restarts', maxRestarts, 'scripts/run-champion.sh')} restarts, scripts/run-champion.sh); decision times ${SRC.review}.`);

// 11. The final: how we played + between rounds (1:10) -----------------------------------------------------------------------
s = slide();
head(s, CHAP[4], 'How we played the three rounds');
const dash = v => (v == null || v === '' ? '—' : typeof v === 'number' ? nf(v) : String(v));
const rrows = [[{ text: 'Round', options: { bold: true } }, { text: 'Net worth', options: { bold: true } }, { text: 'Rank', options: { bold: true } }, { text: 'Outposts won', options: { bold: true } }, { text: 'What we adapted afterwards', options: { bold: true } }]]
  .concat(RND.rounds.map(r => [String(r.round), dash(reg(`round ${r.round} net worth`, r.net_worth ?? '—', RJ)), dash(reg(`round ${r.round} rank`, r.rank ?? '—', RJ)) + (r.rank != null && r.teams ? ` / ${r.teams}` : ''), dash(r.outposts_won), dash(r.adapted_after)]));
s.addTable(rrows, { objectName: 'rt', x: X0, y: 1.25, w: CW, colW: [0.8, 1.6, 0.9, 1.4, 4.2], fontFace: BODY, fontSize: 13, color: K.ink, border: { type: 'solid', color: K.line, pt: 0.75 }, fill: { color: K.card }, rowH: 0.4 });
log(rrows.map(r => r.map(c => (typeof c === 'string' ? c : c.text)).join(' | ')).join('\n'));
const st = RND.standing || {};
T(s, played.length
  ? `Standing after ${played.length} round${played.length > 1 ? 's' : ''}: ${dash(st.total_net_worth)} total net worth, rank ${dash(st.rank)}.${st.takeaway ? ' ' + st.takeaway : ''}`
  : 'To be filled after the rounds.',
  { objectName: 'rs', x: X0, y: 3.0, w: CW, h: 0.6, fontSize: played.length ? 15 : 18, bold: true, color: played.length ? K.ink : K.spice });
card(s, 'bl', X0, 3.75, CW, 1.2, K.soft);
T(s, [{ text: 'Between rounds: ', options: { bold: true, color: K.spice } },
  { text: `record what the bot saw → load that world into our simulator → re-check our settings with thousands of games in minutes (${reg('final-like games/s again', k3(/final-like games\/s/), SRC.x3)} per second) → reconnect. Lesson 1 applies here too: no untested change goes live.` }],
  { objectName: 'blt', x: X0 + 0.2, y: 3.88, w: CW - 0.4, h: 0.95, fontSize: 13 });
appear('rt', 200); appear('rs', 700); appear('bl', 1100); appear('blt', 1100);
notes(s, `[8:20–9:30] ${played.length ? 'Walk through each round: score, rank, and why — then what we changed and whether it paid off.' : '(Fill deck/rounds.json after the rounds, then: cd deck && node build_deck.js.)'} Standings = sum of net worth over the three rounds; between rounds the rules allow edit → test → reconnect (${ORG}). Source: ${RJ}.`);

// 12. Close (0:30) ---------------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[4], 'Why it ranks where it ranks');
bullets(s, 'b', [
  'It is built from lessons, not guesses: six times the data proved us wrong, and the bot changed each time.',
  'It picks the outposts that earn, and wins them cheaply.',
  'It learns its customers live — even when it sells out — and prices for its neighbours.',
  'Everything it does was tested on worlds it had never seen, with the information it will really have.',
], X0, 1.3, CW, 2.7, 17);
T(s, 'Thank you! Questions?', { objectName: 'ty', x: X0, y: 4.2, w: CW, h: 0.6, fontSize: 26, bold: true, color: K.spice });
appear('b', 200); appear('ty', 1100);
notes(s, `[9:30–10:00] Close on the four reasons, then open Q&A (5 minutes). Credits: engine, practice arena and the big tests — X; bidding, discount guard, the per-game judge and the model arms — MATEI; the demand fix, game-length testing and the simulator dashboard — IOAN_REGELE. Backup numbers: deck/numbers.json; full record: docs/DESIGN_RECORD.html.`);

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
