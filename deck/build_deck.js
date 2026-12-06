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
// POVESTEA (în română; termenii tehnici consacrați rămân în engleză): jocul, cum am împărțit problema, cum am testat,
// ce am găsit prin research, cum am combinat totul cu un genetic algorithm, ce a rezultat pe bucăți, finala.
// Champion-ul prezentat este VB-11 (workflow/candidates/value_bidder_dnq.json peste workflow/champion.json), modelul
// testat și verificat held-out; champion-ul din workflow/champion.json apare ca cel anterior, iar VB-12 ca următorul
// candidat. Fiecare număr de pe slide e citit dintr-un fișier din repo (sau din git) și ajunge în numbers.json.
const { execFileSync } = require('child_process');
const git = (...a) => execFileSync('git', a, { cwd: ROOT, encoding: 'utf8', maxBuffer: 1 << 26 });
const ro = v => String(v).replace(/(\d)\.(\d)/g, '$1,$2');          // zecimale cu virgulă
const nfr = x => Math.round(x).toLocaleString('ro-RO');                 // mii cu punct: 20.000
const de = (x, word) => { const v = Math.round(num(x)), k = v % 100; return `${nfr(v)}${(v !== 0 && k === 0) || k >= 20 ? ' de' : ''} ${word}`; };
const fxr = (r, d = 3) => `×${ro(r.toFixed(d))}`;

const CHAP = ['1 · Jocul', '2 · Cum am împărțit problema', '3 · Cum am testat', '4 · Ce am găsit prin research',
  '5 · Combinarea: genetic algorithm', '6 · Ce a rezultat, pe bucăți', '7 · Finala'];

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

// ---- surse noi -------------------------------------------------------------------------------------------------------
const SRCN = { cat: 'docs/results/bot-catalog/README.md', ctx: 'docs/results/context-strategies/README.md', cmp: 'docs/results/bot-comparison/README.md',
  xf: 'docs/results/X_FINDINGS.md', ho: 'docs/results/vb09-vs-champion/README.md', galog: 'docs/results/ga/ga_log.jsonl',
  vb11: 'workflow/candidates/value_bidder_dnq.json', vb12: 'workflow/candidates/value_bidder_split.json',
  prop: 'docs/proposals/vb12/IOAN_VB12_PROPOSAL_X.md', propSweep: 'git show 11c8e7c:docs/proposals/vb12/IOAN_VB12_PROPOSAL_X.md' };
const CAT = rd(SRCN.cat), CTX = rd(SRCN.ctx), CMP = rd(SRCN.cmp), XF = rd(SRCN.xf), HO = rd(SRCN.ho), PROP = rd(SRCN.prop);
const PROPF = git('show', '11c8e7c:docs/proposals/vb12/IOAN_VB12_PROPOSAL_X.md'); // tabelul final al sweep-ului (12 meciuri), pe main
const sect = (t, from, to) => { const a = t.indexOf(from); if (a < 0) throw new Error(`build_deck: section ${from}`); const b = to ? t.indexOf(to, a + from.length) : -1; return t.slice(a, b < 0 ? undefined : b); };

// git: cine, când (fără merge-uri; toate ramurile)
const who = a => /mirea/i.test(a) ? 'X' : /matei/i.test(a) ? 'Matei' : /ioan/i.test(a) ? 'Ioan' : 'alții';
const CL = git('log', '--all', '--no-merges', '--format=%an|%ad', '--date=short').trim().split('\n').map(l => { const [a, d] = l.split('|'); return { w: who(a), d }; });
const PEOPLE = ['X', 'Matei', 'Ioan'];
const DAYS = [...new Set(CL.filter(c => c.w !== 'alții').map(c => c.d))].sort();
const nWho = w => CL.filter(c => c.w === w).length;
const nTeam = PEOPLE.reduce((a, w) => a + nWho(w), 0);
const dayRo = d => `${+d.slice(8)} dec.`;

// champion: VB-11 = champion.json + value_bidder_dnq.json; VB-12 = value_bidder_split.json
const VB11F = js(SRCN.vb11), VB12F = js(SRCN.vb12);
if (VB11F.version !== 'VB-11' || VB11F.base !== 'champion') throw new Error('build_deck: value_bidder_dnq.json is not VB-11 on the champion');
const V = { ...CH.params, ...VB11F.params };
for (const k of ['first_pick_top', 'select_top_mult', 'cap_rel_gamma', 'snipe_jump_headroom', 'reserve_cash', 'second_store_reserve', 'stock_buffer_frac', 'rr_ceiling', 'prior_playing_ticks'])
  if (V[k] === undefined) throw new Error(`build_deck: VB-11 has no ${k}`);
const nCand = fs.readdirSync(path.join(ROOT, 'workflow/candidates')).filter(f => f.endsWith('.json')).length;
const nRes = fs.readdirSync(path.join(ROOT, 'docs/results')).length;
const nHyp = loops.reduce((a, l) => a + l.rows, 0);

// bot-comparison: liga + perechea value bidder vs champion
const leagueRow = name => { const l = sect(CMP, '## 1. League', '## 2.').split('\n').find(x => x.startsWith(`| ${name} |`) || x.startsWith(`| **${name}** |`)); if (!l) throw new Error(`league row ${name}`); return l.split('|').slice(1, -1).map(c => c.replace(/\*/g, '').trim()); };
const lgVB = leagueRow('Value bidder'), lgCH = leagueRow('Champion');
const effR = must(CMP, /\((\d[\d ]*\d)-(\d[\d ]*\d) per unit of potential/, 'score per potential range');
const vbPair = must(CMP, /\| \*\*Value bidder\*\* \| \*\*([\d.]+) \[([\d.]+), ([\d.]+)\]\*\* \| \*\*([\d.]+)\*\* \| \*\*(\d+) %\*\*/, 'value bidder vs champion paired');
const vbPairN = must(CMP, /## 2\. Paired:.*?, (\d+) games, fresh seeds/, 'paired games')[1];

// X_FINDINGS: lungimea jocului (X24) și cursa de rating (X25)
const x24 = must(XF, /paired referee, (\d+) games each: 500 ticks ACCEPT x([\d.]+) \[[^\]]+\]; 600 ticks ACCEPT x([\d.]+)/, 'X24 live referee');
const x25 = must(XF, /\*\*([\d,]+) paired sims per field.*?team x([\d.]+), mix x([\d.]+), zoo x([\d.]+), clone18 x([\d.]+)\*\*/, 'X25 sims');
const x25r = must(XF, /ratings start at ([\d.]+) and reached ([\d.]+) only ~tick (\d+)/, 'rating race');
const x25lo = Math.min(...[2, 3, 4, 5].map(i => +x25[i])), x25hi = Math.max(...[2, 3, 4, 5].map(i => +x25[i]));

// held-out VB-09 / VB-11
const hoIn = must(HO, /\| 20\/40, 500 ticks \| (\d+) \| x([\d.]+) \[/, 'VB-09 in-sample');
const hoN = must(HO, /## 2\. HELD-OUT[^\n]*— ([\d,]+) games/, 'held-out games')[1];
const ho9 = must(HO, /\*\*x([\d.]+)-([\d.]+) held out\*\*/, 'VB-09 held-out');
const hoArmsAll = [...sect(HO, '## 2.', '## Verdict').matchAll(/\*\*(\d+) of (\d+) \((\d+) %\)\*\*/g)];
if (hoArmsAll.length < 2) throw new Error('build_deck: VB-09 arms-race rows');
const hoArms = hoArmsAll[0], hoArms2 = hoArmsAll[1];
const HO11 = sect(HO, '## 3.');
const ho11 = must(HO11, /every held-out field \(x([\d.]+)-([\d.]+)\)/, 'VB-11 held-out');
const ho11z = [...HO11.matchAll(/\*\*(\d+) of (\d+) \(([\d.]+) %\)\*\*/g)];
if (ho11z.length < 2) throw new Error('build_deck: VB-11 zero-store rows');

// linia VB (catalog + context-strategies, în română)
const vb07 = must(CAT, /\| \*\*Value bidder \+\+\*\* \| \*\*×([\d,]+)\*\* \[[^\]]+\] \| \*\*×([\d,]+)\*\*/, 'VB-07 vs VB+');
const vb08 = must(sect(CTX, '## Confirmare'), /\*\*×([\d,]+)\*\* \[/, 'VB-08 vs VB-07');
const vb09 = must(sect(CTX, '### Remediul: o rezervă mai mică'), /\*\*×([\d,]+)\*\* \[/, 'VB-09 vs VB-07');
const vb10 = must(CTX, /\| \*\*15k \(VB-10\)\*\* \| \*\*×([\d,]+)\*\*/, 'VB-10 vs VB-09');
const vb11z = must(CTX, /\| 16 copii \/ sniper \| 0 \| (\d+) \| (\d+) \| \*\*(\d+)\*\*/, 'VB-11 zero-store (16 copies, sniper)');
const vb11zN = must(CTX, /câte locuri din ([\d ]+) termină fără magazin/, 'seats per field')[1].replace(/\s/g, '');
const vb12g = must(CTX, /\| \*\*3% din capacitate\*\* \| \*\*×([\d,]+)\*\*/, 'VB-12 supplier split');
const vb12s = must(CTX, /după \*\*(\d+)–(\d+) ms, în tick-ul 0\*\*[^\n]*\n?[^\n]*\(înainte, ([\d,]+)–([\d,]+) s/, 'VB-12 startup latency');
const practice = must(CTX, /VB-10 \([^)]*\) a ieșit pe locul (\d+) din (\d+)/, 'practice game rank');
const jump = must(CAT, /Rezultat: \*\*×([\d,]+)\*\* \[[^\]]+\]; jump-ul a câștigat (\d+) meciuri din (\d+)/, 'live jump A/B');

// GA
const gaGenes = must(CAT, /\((\d+) gene, ~(\d+) de milioane/, 'GA genome');
const gaPop = must(CAT, /\*\*Evoluția\*\*: (\d+) de candidați pe generație\. Primii (\d+)/, 'GA population');
const gaGames = must(CAT, /se joacă \*\*(\d+) de meciuri noi\*\*/, 'GA games per generation')[1];
const gaRun = must(CAT, /Am rulat (\d+) generații din (\d+)/, 'GA generations');
const gaBest = must(CAT, /cu ×([\d,]+) pe ([\d ]+) de meciuri/, 'GA best');
const gaVal = must(CAT, /pe ([\d ]+) de meciuri noi, la exact 500 de tick-uri, G1 a ieșit \*\*×([\d,]+)\*\*/, 'GA validation');
const gaLen = must(CAT, /\| \*\*lungime robustă\*\* \| \*\*0,0% \/ \+([\d,]+)%\*\*/, 'GA ablation: robust length');
const gaFirst = must(CAT, /\| primul magazin după clienți \(top 8\) \| [^|]+\| \*\*\+([\d,]+)%/, 'GA ablation: first pick');
must(CAT, /Trei gene nu fac nimic/, 'GA ablation: three idle genes');
const GALOG = rd(SRCN.galog).split('\n').filter(Boolean).map(l => JSON.parse(l));
const gaSeeds = Object.keys(GALOG[0].seeds).length;
const gaGenome = Object.keys(GALOG[0].best.genome);
if (gaGenome.length !== +gaGenes[1]) throw new Error('build_deck: genome size differs from the catalog');

// VB-12: timing (sweep-ul final de pe main, 11c8e7c) + testul la 80 ms (arbore curent)
const SW = sect(PROPF, '### 10.4', '## 11.');
const swGames = must(SW, /final \((\d+) games/, 'sweep games')[1];
const swRows = [...SW.matchAll(/^\| (?:\*\*)?([^|*]+?)(?:\*\*)? \| (\d+) \| (\d+) \(([\d.]+) %\)/gm)].map(m => ({ v: m[1], shots: +m[2], late: +m[3], p: +m[4] }));
if (swRows.length < 6) throw new Error('build_deck: sweep rows');
const swLo = Math.min(...swRows.map(r => r.p)), swHi = Math.max(...swRows.map(r => r.p));
const swAudit = must(SW, /(\d+)\/(\d+) final shots matched/, 'sweep audit')[1];
const swUnsent = must(SW, /\*\*VB-11 timing left (\d+) wanted shots unsent\*\*/, 'VB-11 unsent shots')[1];
const swLost = must(SW, /\*\*z 2\.33 \(VB-12 lead\)\*\*[^\n]*\| \*\*(\d+)\*\* \|/, 'stores lost to timing')[1];
const swProbes = must(SW, /0 accepted probes in (\d+)/, 'probes')[1];

// ---- ajutoare de layout -----------------------------------------------------------------------------------------------
const insight = (s, { believed, found, changed, kpis }) => {
  [['Credeam', K.muted, believed], ['Datele au arătat', K.spice, found], ['Așa că am schimbat', K.green, changed]].forEach(([h, col, body], i) => {
    const x = X0 + i * 3.0;
    card(s, `ic${i}`, x, 1.25, 2.85, 2.4);
    s.addShape(pres.shapes.RECTANGLE, { objectName: `ib${i}`, x, y: 1.25, w: 2.85, h: 0.07, fill: { color: col }, line: { color: col, width: 0 } });
    T(s, h, { objectName: `ih${i}`, x: x + 0.15, y: 1.4, w: 2.55, h: 0.32, fontSize: 14, bold: true, color: col });
    T(s, body, { objectName: `id${i}`, x: x + 0.15, y: 1.78, w: 2.58, h: 1.8, fontSize: 13 });
    [`ic${i}`, `ib${i}`, `ih${i}`, `id${i}`].forEach(k => appear(k, 200 + i * 500));
  });
  kpis.forEach(([v, l, col], i) => { kpi(s, `kk${i}`, X0 + i * 3.0, 3.85, 2.85, v, l, col || K.teal); ['c', 'v', 'l'].forEach(q => appear(`kk${i}${q}`, 1800 + i * 200)); });
};
const columns = (s, cols, y = 1.3, h = 3.0, fsT = 16, fsD = 13) => cols.forEach(([t, col, d], i) => {
  const w = (CW - 0.15 * (cols.length - 1)) / cols.length, x = X0 + i * (w + 0.15);
  card(s, `h${i}`, x, y, w, h);
  s.addShape(pres.shapes.RECTANGLE, { objectName: `hb${i}`, x, y, w, h: 0.07, fill: { color: col }, line: { color: col, width: 0 } });
  T(s, t, { objectName: `ht${i}`, x: x + 0.15, y: y + 0.15, w: w - 0.3, h: 0.35, fontSize: fsT, bold: true, color: col });
  if (Array.isArray(d)) bullets(s, `hd${i}`, d, x + 0.1, y + 0.6, w - 0.22, h - 0.7, fsD);
  else T(s, d, { objectName: `hd${i}`, x: x + 0.15, y: y + 0.6, w: w - 0.3, h: h - 0.7, fontSize: fsD });
  [`h${i}`, `hb${i}`, `ht${i}`, `hd${i}`].forEach(k => appear(k, 200 + i * 400));
});
const band = (s, name, runs, y = 4.5, h = 0.5, fill = K.soft) => { card(s, name, X0, y, CW, h, fill); T(s, runs, { objectName: name + 't', x: X0 + 0.2, y: y + 0.1, w: CW - 0.4, h: h - 0.18, fontSize: 13, valign: 'middle' }); appear(name, 1700); appear(name + 't', 1700); };

// 1. Titlu ---------------------------------------------------------------------------------------------------------
let s = slide('TITLE');
Object.assign(MODEL[MODEL.length - 1], { kicker: 'SpiceRush', title: 'Cum am construit, testat și combinat un bot de trading' });
T(s, 'SpiceRush', { objectName: 'logo', x: X0, y: 1.25, w: CW, h: 0.9, fontSize: 48, bold: true, color: 'FFFFFF' });
T(s, 'Cum am construit, testat și combinat un bot de trading', { objectName: 'sub', x: X0, y: 2.15, w: CW, h: 0.5, fontSize: 22, color: 'F2D7C6' });
T(s, `${de(reg('commit-uri ale echipei', nTeam, 'git log --all --no-merges'), 'commit-uri')} în ${reg('zile de lucru', DAYS.length, 'git log --all --no-merges')} zile, trei oameni și un champion verificat: VB-11.`,
  { objectName: 'champ', x: X0, y: 2.95, w: 7.6, h: 0.7, fontSize: 15, color: 'D9D4CC' });
['logo', 'sub', 'champ'].forEach((k, i) => appear(k, 150 + i * 350));
notes(s, `Salut! Suntem echipa SpiceRush. În câteva minute vă arătăm cum am împărțit jocul în bucăți, ce am aflat din date, cum am combinat soluțiile cu un genetic algorithm și ce a ieșit din fiecare bucată.`,
  `Commit-urile sunt numărate din git (toate ramurile, fără merge-uri). Regulile pitch-ului: ${ORG}.`);

// 2. Jocul ---------------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[0], 'Un joc de trading contra a ~20 de echipe');
[[reg('tick length (s)', fact.tick, SRC.facts) + ' s', 'pe tick: cumperi marfă, pui prețuri, vinzi'],
 ['≈ ' + reg('playing ticks', fact.ticks, SRC.facts), 'tick-uri într-un meci'],
 [reg('outposts', fact.stores[1], SRC.facts) + ' · max ' + reg('max per team', fact.stores[2], SRC.facts), 'magazine, licitate unul câte unul'],
 [reg('final rounds', fact.rounds[1], SRC.facts) + ' hărți', `${fact.rounds[1]} runde punctate, pe hărți diferite`],
].forEach(([v, l], i) => { kpi(s, `k${i}`, X0 + i * 2.25, 1.35, 2.1, v, l); ['c', 'v', 'l'].forEach(q => appear(`k${i}${q}`, 200 + i * 150)); });
bullets(s, 'b', [
  'Scorul înseamnă cash plus valoarea stocului și a contractelor cu furnizorii.',
  'Un magazin aduce bani doar dacă îl câștigi la licitație.',
  'Prețurile rivalilor sunt ascunse: cererea o afli doar din propriile vânzări.',
  'Harta se schimbă în fiecare rundă, așa că botul trebuie să înțeleagă jocul, nu să-l învețe pe de rost.',
], X0, 2.65, CW, 2.35, 15);
appear('b', 900);
notes(s, `Pe scurt: cele patru cifre de sus, apoi consecința importantă: fiecare hartă e nouă. Sursa: ${SRC.facts}.`);

// 3. Subproblemele -------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[1], 'Trei subprobleme, fiecare cu omul ei');
columns(s, [
  ['Licitația', K.spice, ['Cât valorează un magazin?', 'Îl vreau sau aștept unul mai bun?', 'Până unde urc?', 'Când trimit ultima ofertă?']],
  ['După licitație', K.teal, ['Ce preț pun?', 'Câtă marfă comand și de la cine?', 'Cât cumpără clienții, dacă nu-i vedem?', 'Cum închei jocul?']],
  ['Infrastructura', K.green, ['Un engine C++ identic cu serverul', 'Botul live (REST, SSE, sniping)', 'Arena și referee-ul', 'Simulation Dashboard']],
], 1.3, 2.75, 16, 13);
band(s, 'bnd', [{ text: 'Interfața comună: ', options: { bold: true, color: K.spice } },
  { text: `orice idee devine un parametru, oprit implicit. Așa am ajuns la ${de(reg('boți candidați', nCand, 'workflow/candidates/*.json'), 'boți candidați')}, fiecare = champion + un fișier de parametri, comparabili între ei.` }], 4.2, 0.75);
notes(s, `Cine a ținut fiecare parte. Licitația: Matei (modelele A1–A3, M1–M4, bidding-v1), apoi Ioan (value bidder și linia VB). Jocul: Ioan (estimarea cererii, cursa de stoc), Matei (auditul economic, guard-ul de rating), X (X25, cursa de rating). Infrastructura: X (X1 engine C++, X2 botul live, X3 batch runner, X5 paritatea cu serverul), Ioan (arena, referee-ul, Simulation Dashboard).`,
  `Regula „un parametru, oprit implicit” ne-a lăsat să lucrăm în paralel fără să stricăm champion-ul: fiecare candidat din workflow/candidates/ e champion-ul plus câteva setări.`);

// 4. Ritmul echipei --------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[1], `${de(nTeam, 'commit-uri')} în ${DAYS.length} zile`);
const PCOL = { X: K.spice, Matei: K.teal, Ioan: K.gold };
s.addChart(pres.charts.BAR, PEOPLE.map(w => ({ name: w, labels: DAYS.map(dayRo), values: DAYS.map(d => CL.filter(c => c.w === w && c.d === d).length) })),
  { ...chartBase, objectName: 'ch', x: X0, y: 1.25, w: 5.6, h: 3.3, barDir: 'col', barGrouping: 'stacked', chartColors: PEOPLE.map(w => PCOL[w]), dataLabelPosition: 'ctr', dataLabelColor: 'FFFFFF', dataLabelFormatCode: '0;;;', valAxisHidden: true, valGridLine: { style: 'none' } });
log(PEOPLE.map(w => `${w}: ${DAYS.map(d => CL.filter(c => c.w === w && c.d === d).length).join(' / ')}`).join('\n'));
appear('ch', 200);
PEOPLE.forEach((w, i) => {
  const what = { X: 'engine, botul live, testele mari', Matei: 'modele de licitație, audit economic', Ioan: 'arena, GA, linia VB' }[w];
  kpi(s, `p${i}`, X0 + 5.8, 1.25 + i * 1.13, 3.1, String(reg(`commit-uri ${w}`, nWho(w), 'git log --all --no-merges')), `${w}: ${what}`, PCOL[w]);
  ['c', 'v', 'l'].forEach(q => appear(`p${i}${q}`, 600 + i * 250));
});
T(s, `${dayRo(DAYS[0])}: fundațiile · ${dayRo(DAYS[1])}: licitația, jocul, primul GA · ${dayRo(DAYS[2])}: linia VB, held-out, timing`,
  { objectName: 'ph', x: X0, y: 4.65, w: CW, h: 0.35, fontSize: 13, color: K.muted });
appear('ph', 1400);
notes(s, `Ziua 1 (4 dec.): engine-ul C++ și botul live (X), brațele de research pe licitație și preț (Matei, M1–M9), bucla planner/engineer/evaluator și arena (Ioan). Ziua 2: auditul licitației, discount guard, value bidder, X24 și X25, primul genetic algorithm (16 generații). Ziua 3: VB-08…VB-12, testul held-out de 20.000 de meciuri, timing-ul ofertei finale.`,
  `Cifrele vin din git log --all --no-merges; commit-urile organizatorilor și ale altor colegi (${CL.filter(c => c.w === 'alții').length}) nu sunt în grafic.`);

// 5. Trei obiceiuri ---------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[2], 'Trei obiceiuri care ne-au ținut cu picioarele pe pământ');
columns(s, [
  ['O copie exactă a jocului', K.green, `Am rescris regulile serverului în C++ și am rejucat meciuri reale: ${nfr(reg('parity store-ticks identical', par.storeOk, SRC.x5a + ' + ' + SRC.x5b))} din ${nfr(reg('parity store-ticks', par.storeN, SRC.x5a + ' + ' + SRC.x5b))} de stări magazin-tick identice. Apoi l-am făcut rapid: ${ro(reg('final-like games/s', k3(/final-like games\/s/), SRC.x3))} meciuri de mărimea finalei pe secundă, pe un laptop.`],
  ['Lumi noi la fiecare meci', K.teal, `Fiecare meci de antrenament are o hartă generată atunci (${reg('LV stores min', fact.lvStores[1], SRC.facts)}–${reg('LV stores max', fact.lvStores[2], SRC.facts)} de magazine) și reguli ascunse trase din nou; jocul durează ${reg('length prior min', lenPrior[3], SRC.mapgen)}–${reg('length prior max', lenPrior[4], SRC.mapgen)} de tick-uri.`],
  ['Un arbitru strict', K.spice, 'Schimbăm un singur lucru, jucăm aceleași meciuri cu și fără el și îl păstrăm doar dacă e mai bun meci cu meci. Apoi îl verificăm din nou, pe meciuri noi.'],
], 1.3, 3.0, 16, 13);
T(s, 'Tot ce urmează am aflat așa, iar multe lucruri ne-au surprins.', { objectName: 'o', x: X0, y: 4.5, w: CW, h: 0.45, fontSize: 15, bold: true });
appear('o', 1700);
notes(s, `Metoda într-o frază. Copia exactă (X): ${SRC.x5a}, ${SRC.x5b}; viteza: ${SRC.x3}; generatorul de hărți: ${SRC.mapgen} (priorii de la Ioan). „Aceleași meciuri cu și fără” înseamnă paired CRN (common random numbers): aceeași hartă, aceleași setări ascunse, același seed. Judecăm meci cu meci, nu pe medii.`);

// 6. Scara de teste ---------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[2], 'Cinci trepte de test, de la ieftin la real');
const LAD = [
  ['Paritate', `${nfr(par.storeOk)}/${nfr(par.storeN)}`, 'stări magazin-tick identice cu serverul real'],
  ['Simulator, paired CRN', nfr(num(reg('meciuri pereche pe câmp (X25)', x25[1], SRCN.xf))), 'meciuri pereche pe câmp, pentru o idee de joc'],
  ['Held-out', nfr(num(reg('meciuri held-out', hoN, SRCN.ho))), 'meciuri cu rivali și seed-uri nefolosite la tuning'],
  ['Referee pe server', `${reg('meciuri referee X24', x24[1], SRCN.xf)} + ${x24[1]}`, 'meciuri pereche pe serverul organizatorilor'],
  ['Rețea aleatoare', nfr(num(reg('oferte finale auditate', swAudit, SRCN.propSweep))), `oferte finale verificate prin proxy, în ${swGames} meciuri`],
];
LAD.forEach(([t, v, l], i) => {
  const w = 1.66, x = X0 + i * (w + 0.15), y = 1.3 + (4 - i) * 0.12, hl = 3.0 - (4 - i) * 0.12;
  const col = [K.muted, K.teal, K.teal, K.spice, K.spice][i];
  card(s, `l${i}`, x, y, w, hl);
  s.addShape(pres.shapes.RECTANGLE, { objectName: `lb${i}`, x, y, w, h: 0.07, fill: { color: col }, line: { color: col, width: 0 } });
  T(s, `${i + 1}. ${t}`, { objectName: `lt${i}`, x: x + 0.1, y: y + 0.15, w: w - 0.2, h: 0.5, fontSize: 13, bold: true, color: col });
  T(s, v, { objectName: `lv${i}`, x: x + 0.1, y: y + 0.7, w: w - 0.2, h: 0.5, fontSize: 22, bold: true, color: K.ink });
  T(s, l, { objectName: `ll${i}`, x: x + 0.1, y: y + 1.25, w: w - 0.2, h: 1.2, fontSize: 12, color: K.muted });
  [`l${i}`, `lb${i}`, `lt${i}`, `lv${i}`, `ll${i}`].forEach(k => appear(k, 200 + i * 300));
});
band(s, 'bnd', [{ text: 'De ce toate cinci: ', options: { bold: true, color: K.spice } },
  { text: `în simulare, VB-09 făcea ${fxr(+reg('VB-09 in-sample', hoIn[2], SRCN.ho))} față de champion; pe held-out a rămas la ×${ro(ho9[1])}–${ro(ho9[2])}.` }], 4.5, 0.5);
notes(s, `Fiecare treaptă e mai scumpă și mai aproape de ziua finalei. 1) Paritate: meciuri reale rejucate în engine (${SRC.x5a}). 2) Simulator: idei de joc pe ${nfr(num(x25[1]))} de meciuri pereche pe câmp (${SRCN.xf}, X25). 3) Held-out: ${nfr(num(hoN))} de meciuri cu rivali, seed-uri și setări nefolosite la tuning (${SRCN.ho}). 4) Referee-ul pe serverul real, meciuri pereche (X24: câte ${x24[1]} la 500 și la 600 de tick-uri). 5) Pentru timing: un proxy care dă fiecărui meci o rețea aleatoare și notează ora reală la care ajunge fiecare ofertă (${SRCN.prop}, secțiunea 10.4 din commit-ul 11c8e7c).`,
  `Exemplul din bandă e pe slide-ul cu VB-09: cifra mare era in-sample, adică tocmai pe rivalii pe care a fost reglat.`);

// 7. Lecția 1 — câștiguri norocoase -------------------------------------------------------------------------------
s = slide();
head(s, CHAP[2], 'Lecția 1 · Primele noastre „câștiguri” au fost noroc');
insight(s, {
  believed: `Primul tuning a găsit +${ro(reg('vanished win 1 %', vanished[1], SRC.loop1))}% și +${ro(reg('vanished win 2 %', vanished[2], SRC.loop1))}%. Credeam că am îmbunătățit botul.`,
  found: `Pe meciuri noi, ambele câștiguri au dispărut. Iar pe serverul real, vechiul nostru arbitru a respins champion-ul când a jucat… contra lui însuși (verdict: ${reg('A/A old verdict', aaRow[1], SRCI.rule)}).`,
  changed: 'Orice idee păstrată e retestată pe meciuri noi, iar candidatul și champion-ul joacă în același meci, ca norocul de hartă și de rivali să se anuleze.',
  kpis: [[`${reg('X19 games per test (k)', x19[1], SRC.status)}k × 2`, 'meciuri pereche pentru o singură întrebare', K.teal],
    [fxr(reg('fresh keeper ratio', num(fresh[11]), SRC.status)), `o idee bună a rezistat pe ${nfr(num(reg('fresh paired games', fresh[2], SRC.status)))} de meciuri noi`, K.green],
    ['INCONCLUSIVE', 'champion vs el însuși, cu arbitrul meci cu meci: nicio alarmă falsă', K.spice]],
});
notes(s, `Winner's curse: dacă alegi cel mai bun dintre multe încercări zgomotoase, alegi de cele mai multe ori noroc. Găsit de X în prima buclă (${SRC.loop1}); regula de referee meci cu meci e a lui Matei (${SRCI.rule}); testul cu 2 × 100.000 de meciuri e X19 (${SRC.status}). Verdictul nou al arbitrului: ${aaRow[2]}.`);

// 8. Research: ce am încercat ----------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'Research: multe idei, puține păstrate');
columns(s, [
  ['Ce am încercat', K.teal, ['Valoare analitică a magazinului (A1), Monte Carlo (A2), GBDT (A3)', 'Rețele neuronale: CfC, GRU, MLP, SNN, ESN', 'Tuning cu Optuna și CMA-ES', 'Patru modele de licitație (M1–M4) și value bidder-ul']],
  ['Cum am lucrat', K.spice, ['O ipoteză, un parametru, un test pereche', 'Fiecare rezultat scris în docs/results, cu scriptul care îl reproduce', 'Ce a picat a rămas notat, ca să nu-l mai încercăm o dată']],
], 1.25, 2.45, 16, 13);
[[String(reg('ipoteze în bucle', nHyp, loops.map(l => l.f).join(' + '))), 'ipoteze notate în cele 4 bucle de tuning'],
 [String(reg('experimente documentate', nRes, 'docs/results/')), 'experimente documentate, cu date și scripturi'],
 [String(nCand), 'boți candidați, toți comparabili cu champion-ul'],
].forEach(([v, l], i) => { kpi(s, `kk${i}`, X0 + i * 3.0, 3.85, 2.85, v, l, K.teal); ['c', 'v', 'l'].forEach(q => appear(`kk${i}${q}`, 1500 + i * 200)); });
notes(s, `Brațele de research ale lui Matei (M3a–M8, ${SRCI.algo}, docs/research/ALGOS_REPORT.md); buclele de tuning ale lui X (LOOP–LOOP4, docs/results/LOOP*/hypotheses.jsonl); value bidder-ul și modelele de licitație: ${SRCN.cmp}. Următoarele slide-uri sunt descoperirile care au contat.`);

// 9. Lecția 2 — simplu și măsurat ----------------------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'Lecția 2 · Simplu și bine măsurat a bătut sofisticatul');
insight(s, {
  believed: 'Monte Carlo, modelele gradient-boosted și rețelele neuronale vor evalua magazinele și vor prezice vânzările mai bine decât o formulă.',
  found: `Față de formula simplă, bine reglată, au ieșit la egalitate: Monte Carlo ${ro(reg('A2 vs A1 field 1', a2[1], SRCI.algo))} / ${ro(reg('A2 vs A1 field 2', a2[2], SRCI.algo))}, de ${reg('A2 slowdown', a2[3].trim().replace(/\s/g, '.'), SRCI.algo)} de ori mai lent; modelul învățat ${ro(reg('A3 vs A1 field 1', a3[1], SRCI.algo))} / ${ro(reg('A3 vs A1 field 2', a3[2], SRCI.algo))}.`,
  changed: 'Am păstrat formula simplă și ne-am folosit timpul ca s-o măsurăm și s-o reglăm, apoi pe părțile jocului la care nu se uitase nimeni.',
  kpis: [[`${ro(a2[1])} / ${ro(a2[2])}`, 'Monte Carlo vs formula simplă (1,00 = egal)', K.muted], [`${ro(a3[1])} / ${ro(a3[2])}`, 'modelul învățat vs formula simplă', K.muted],
    [`${ro(reg('CfC MAE', cfc[1], SRCI.algo))} vs ${ro(reg('exact formula MAE', cfc[2], SRCI.algo))}`, 'eroarea la vânzări: cea mai bună rețea vs formula exactă', K.green]],
});
notes(s, `Matei a construit și a testat toate aceste modele (${SRCI.algo}, docs/research/ALGOS_REPORT.md). Nu a fost timp pierdut: știind că ies la egalitate, am știut unde să nu mai căutăm.`);

// 10. Lecția 3 — stocul epuizat ascunde cererea ---------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'Lecția 3 · Un magazin care vinde tot nu învață nimic');
insight(s, {
  believed: 'Botul reînvață cererea din propriile vânzări la fiecare tick, deci după câteva tick-uri își cunoaște clienții.',
  found: `În ~${reg('stuck estimator %', cens[1], SRCI.play)}% din meciuri n-a învățat nimic: magazinul vindea tot în fiecare tick, așa că fiecare vânzare spunea doar „cel puțin atât”. Adevărul ar fi valorat +${reg('worth of true settings %', censWorth[1], SRCI.play)}% în acele meciuri.`,
  changed: 'Când vinde tot, botul tratează vânzările ca limită de jos și își crește estimarea până când rămâne marfă pe raft.',
  kpis: [[`${ro(reg('oracle gap before %', censGap[1], SRCI.play))}% → ${ro(reg('oracle gap after %', censGap[2], SRCI.play))}%`, 'distanța față de un bot care știe regulile ascunse', K.green],
    [`până la ×${ro(reg('best game gain', censWorth[2], SRCI.play))}`, 'cât ar fi valorat adevărul într-un meci blocat', K.spice],
    [`~${cens[1]}%`, 'din meciuri afectate; în medii nu se vede', K.muted]],
});
notes(s, `Găsit de Ioan cu un diagnostic care compară estimarea noastră cu valoarea reală (${SRCI.play}, §1). E un caz de date cenzurate: un raft gol ascunde câți clienți ar mai fi vrut să cumpere.`);

// 11. Lecția 4 — discountul depinde de vecini ----------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'Lecția 4 · Discountul merge doar lângă magazine asemănătoare');
insight(s, {
  believed: `Dacă scădem prețul cu ${reg('discount credits', P.price_discount_long, SRC.champ)} credite în meciurile lungi, câștigăm clienți. În meciurile noastre de antrenament câștiga mult.`,
  found: `Depindea de vecini: clienții urmează ratingul, iar ratingul răsplătește prețul sub media zonei. Lângă magazine cu prețuri ca ale noastre a câștigat (×${ro(reg('discount next to clones', discClone[1], SRCI.disc))}); lângă prețuri extreme a dat bani degeaba (×${ro(reg('discount on zoo field', discZoo[1], SRCI.disc))}).`,
  changed: `Un guard: discount doar când zona are cel puțin ${reg('discount min rivals', P.disc_min_rivals, SRC.champ)} magazine rivale și ratingul nostru e sub ${ro(reg('discount max rating', P.disc_max_rating, SRC.champ))}.`,
  kpis: [[`×${ro(discZoo[1])} → ×${ro(reg('guarded discount on zoo field', discZoo[2], SRCI.disc))}`, 'unde pierdea: acum nu mai pierde', K.green],
    [`×${ro(reg('guarded discount next to clones', discClone[2], SRCI.disc))}`, 'unde merge, câștigă și mai mult', K.teal],
    [`×${ro(reg('X19 discount 500 ticks', x19[2], SRC.status))}`, `doar discountul vs vechiul bot, ${x19[1]}k meciuri pereche`, K.teal]],
});
notes(s, `Găsit de Matei (${SRCI.disc}): licitația a ieșit identic în ${reg('auction identical %', discAuc[1], SRCI.disc)}% din perechi, deci diferența vine numai din preț. X19 (X, discountul fără guard vs vechiul champion, pe un câmp de mărimea finalei): ${SRC.status}.`);

// 12. Lecția 5 — contează ce magazine câștigi ----------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'Lecția 5 · Contează ce magazine câștigi, nu cât plătești');
insight(s, {
  believed: 'Magazinele sunt scumpe, iar banii se fac din prețurile bune puse după aceea.',
  found: `Pe serverul real, fiecare magazin s-a vândut cu ${reg('live clearing min', bidCheap[1], SRCI.bid)}–${de(reg('live clearing max', bidCheap[2], SRCI.bid), 'credite')}, dar într-un meci un magazin a adus ${ro(reg('store profit min M', bidSpread[1], SRCI.bid))} mil., iar altul ${ro(reg('store profit max M', bidSpread[2], SRCI.bid))} mil. Noi le luam pe primele două câștigate, nu pe cele mai bune două.`,
  changed: 'Ordonăm toate magazinele și le vrem doar pe cele mai bune, dar îl luăm mereu pe primul, ca să nu rămânem cu mâna goală.',
  kpis: [[`${bidCheap[1]}–${de(bidCheap[2], 'credite')}`, 'cât au costat de fapt magazinele, live', K.spice],
    [`+${reg('selection-only extra DNQ', bidDNQ[1], SRCI.bid)}`, 'locuri fără niciun magazin, dacă eram pretențioși fără guard', K.red],
    [`×${ro(reg('selection+jump zoo', bidV1[1], SRCI.bid))}–${ro(reg('selection+jump self', bidV1[2], SRCI.bid))}`, 'selecție + jump + guard (lungimea necunoscută)', K.green]],
});
notes(s, `Găsit de Matei dintr-un meci live cu 20 de boți (${SRCI.bid}). „Niciodată cu mâna goală”: primul magazin îl luăm ca înainte; pretențiile încep de la al doilea.`);

// 13. Lecția 6 — ce știi schimbă răspunsul -------------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'Lecția 6 · Oferta corectă depinde de ce știi');
insight(s, {
  believed: `Să oferim exact cât valorează magazinul părea cea mai bună idee: ×${ro(reg('value bid T unknown', valBid[1], SRCI.play))}, mai bun în ${reg('value bid better % T unknown', valBid[2], SRCI.play)}% din meciuri.`,
  found: `Organizatorii anunță însă lungimea jocului. Când o știe, și champion-ul evaluează corect magazinele, iar oferta egală cu valoarea pierde (×${ro(reg('value bid T known', valBid[3], SRCI.play))}).`,
  changed: 'Testăm doar cu informația pe care o vom avea în ziua finalei. Cu aceeași regulă, value bidder-ul lui Ioan, cu o limită relativă la cel mai bun magazin rămas, a câștigat apoi clar.',
  kpis: [[`×${ro(valBid[1])} → ×${ro(valBid[3])}`, 'aceeași idee, plus un singur fapt cunoscut', K.red],
    [`×${ro(reg('bidding-v1 sniper', v1Known[1], SRCI.play))} / ×${ro(reg('bidding-v1 mixed', v1Known[2], SRCI.play))}`, 'ce a rezistat atunci (două stiluri de licitație)', K.green],
    [`p10 ${ro(reg('bidding-v1 p10', v1Known[3], SRCI.play))}`, 'riscul acceptat: zecimea cea mai proastă de meciuri', K.muted]],
});
notes(s, `Găsit de Ioan, care a retestat ofertele lui Matei cu lungimea jocului cunoscută (${SRCI.play}, §2b). Value bidder-ul (limită = cash × (V / V_cel_mai_bun_rămas)^γ) a fost testat de la început cu lungimea cunoscută: ${SRCN.cmp}. Lecția din spatele tuturor: testează în condițiile în care vei juca.`);

// 14. Licitația decide clasamentul --------------------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'Lecția 7 · Licitația decide clasamentul');
insight(s, {
  believed: 'Câștigă cine își joacă cel mai bine magazinele, după licitație.',
  found: `Toți boții noștri își joacă magazinele la fel de bine (${reg('scor pe potențial min', effR[1].replace(/\s/g, '.'), SRCN.cmp)}–${reg('scor pe potențial max', effR[2].replace(/\s/g, '.'), SRCN.cmp)} pe unitatea de potențial). Diferența vine din ce magazine câștigă.`,
  changed: 'Am mutat efortul pe licitație: value bidder-ul urcă mult doar pentru cel mai bun magazin rămas și plătește puțin pentru rest.',
  kpis: [[`${reg('potențial VB', lgVB[9], SRCN.cmp)} vs ${reg('potențial champion', lgCH[9], SRCN.cmp)}`, 'potențialul magazinelor câștigate: value bidder vs champion', K.green],
    [`${nfr(num(reg('plătit VB', lgVB[8].replace(/\s/g, ''), SRCN.cmp)))} vs ${nfr(num(reg('plătit champion', lgCH[8].replace(/\s/g, ''), SRCN.cmp)))}`, 'credite plătite pe magazine, în medie', K.teal],
    [`×${ro(reg('VB vs champion pereche', vbPair[1], SRCN.cmp))}`, `value bidder vs champion, ${vbPairN} de meciuri pereche`, K.green]],
});
notes(s, `Liga cu 4.000 de meciuri și perechea value bidder vs champion: ${SRCN.cmp} (Ioan). Potențialul = clienții pe tick ai magazinelor câștigate. Value bidder-ul a fost mai bun în ${vbPair[5]}% din meciuri, cu p10 ${ro(vbPair[4])}.`);

// 15. Încă două descoperiri ---------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[3], 'Încă două descoperiri care au contat');
columns(s, [
  ['Nu fixa lungimea jocului', K.teal, `Evaluăm magazinele pe un prior de ${V.prior_playing_ticks} de tick-uri și citim lungimea reală din joc, din limita contractelor.`],
  ['Banii de după licitație: cursa de rating', K.spice, `Ratingul pornește de la ${ro(reg('rating start', x25r[1], SRCN.xf))} și ajunge la ${ro(reg('rating max', x25r[2], SRCN.xf))} abia pe la tick-ul ${reg('tick rating max', x25r[3], SRCN.xf)}, iar clienții se împart după rating. Puțin mai ieftin în zonele comune + un buffer de stoc de 2%.`],
], 1.25, 2.2, 16, 15);
kpi(s, 'a0', X0, 3.65, 2.15, fxr(+reg('X24 live 500', x24[2], SRCN.xf)), 'live, 500 de tick-uri', K.green);
kpi(s, 'a1', X0 + 2.28, 3.65, 2.15, fxr(+reg('X24 live 600', x24[3], SRCN.xf)), 'live, 600 de tick-uri', K.green);
kpi(s, 'a2', X0 + 4.6, 3.65, 4.3, `×${ro(x25lo.toFixed(3))}–${ro(x25hi.toFixed(3))}`, `pe 4 câmpuri, câte ${nfr(num(x25[1]))} de meciuri pereche fiecare`, K.teal);
['a0', 'a1', 'a2'].forEach((p, i) => ['c', 'v', 'l'].forEach(q => appear(p + q, 1500 + i * 200)));
notes(s, `X24 (X): length-robust, acceptat pe serverul real de referee, ${x24[1]} meciuri pereche la fiecare lungime (${SRCN.xf}, workflow/reports/x24-live-*). X25 (X): rr_lambda 1 + stock_buffer_frac 0,02, simulări pereche cu seed-uri noi; referee-ul live pe 8 meciuri a ieșit INCONCLUSIVE (×1,332 [0,813; 1,650]), deci cifra solidă e cea din simulator, unde faza de joc e identică cu serverul.`);

// 16. GA: designul ---------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[4], 'Genetic algorithm: combinăm ce aveam deja');
card(s, 'gcard', X0, 1.25, 5.35, 3.2);
T(s, `Genome-ul: ${gaGenome.length} gene, câte o soluție pentru fiecare feature`, { objectName: 'gt', x: X0 + 0.15, y: 1.35, w: 5.05, h: 0.32, fontSize: 13, bold: true, color: K.spice });
gaGenome.forEach((g, i) => {
  const c = i % 3, r = Math.floor(i / 3), x = X0 + 0.15 + c * 1.7, y = 1.76 + r * 0.42;
  s.addShape(pres.ShapeType.roundRect, { objectName: `g${i}`, x, y, w: 1.6, h: 0.36, rectRadius: 0.06, fill: { color: K.soft }, line: { color: K.line, width: 0.5 } });
  T(s, g.replace(/_/g, ' '), { objectName: `gl${i}`, x: x + 0.06, y: y + 0.07, w: 1.48, h: 0.24, fontSize: 10, color: K.ink, align: 'center' });
  appear(`g${i}`, 200 + i * 40); appear(`gl${i}`, 200 + i * 40);
});
log(gaGenome.join(', '));
[[`~${reg('combinații (mil.)', gaGenes[2], SRCN.cat)} mil.`, 'de combinații posibile'],
 [`${reg('populație', gaPop[1], SRCN.cat)} / gen.`, `candidați; primii ${gaPop[2]} trec neschimbați`],
 [`${reg('meciuri / generație', gaGames, SRCN.cat)} noi`, 'meciuri pereche la fiecare generație'],
].forEach(([v, l], i) => { kpi(s, `kg${i}`, X0 + 5.55, 1.25 + i * 1.075, 3.35, v, l, K.teal); ['c', 'v', 'l'].forEach(q => appear(`kg${i}${q}`, 1100 + i * 200)); });
band(s, 'bnd', [{ text: 'Fitness: ', options: { bold: true, color: K.spice } },
  { text: `media ln(scor candidat / scor value bidder) pe aceleași meciuri. La start: cei ${reg('boți de start', gaSeeds, SRCN.galog)} boți ai noștri, codați exact.` }], 4.58, 0.5);
notes(s, `Ioan: ${SRCN.cat} §5, scriptul docs/results/ga/ga.py. Fiecare genă are ca opțiuni exact soluțiile pe care le aveam deja (valoare, selecție, cap, never-DNQ, preț, aprovizionare…). Am verificat că fiecare bot de start, codat ca genome, reproduce exact scorurile originalului în același meci. Crossover genă cu genă, mutație ~1,5 gene, selecție prin turneu din 3. Lungimea jocului variază 450–600, ca să nu câștige cine presupune fix 500. Partea care se vede doar live (ultima ofertă) rămâne ca la champion: simulatorul nu o poate măsura.`);

// 17. GA: rezultat ---------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[4], 'Ce a găsit GA-ul și cât a rămas pe meciuri noi');
s.addChart(pres.charts.LINE, [{ name: '× value bidder (cel mai bun din generație)', labels: GALOG.map(g => String(g.gen)), values: GALOG.map(g => g.best.x_value_bidder) }],
  { ...chartBase, objectName: 'gch', x: X0, y: 1.25, w: 5.4, h: 3.2, chartColors: [K.spice], lineSize: 2, lineDataSymbolSize: 5, showValue: false, showLegend: false,
    valAxisMinVal: 1.0, valAxisLabelFormatCode: '0.00', catAxisTitle: 'generația', showCatAxisTitle: true, catAxisTitleFontSize: 11, catAxisTitleColor: K.muted });
log(GALOG.map(g => `${g.gen}: ${g.best.x_value_bidder}`).join(', '));
appear('gch', 200);
[[`×${ro(reg('GA best', gaBest[1], SRCN.cat))}`, `în GA, pe ${nfr(num(gaBest[2].replace(/\s/g, '')))} de meciuri`, K.muted],
 [`×${ro(reg('GA validare', gaVal[2], SRCN.cat))}`, `pe ${nfr(num(gaVal[1].replace(/\s/g, '')))} de meciuri noi: winner's curse`, K.green],
 [`+${ro(reg('ablație lungime robustă', gaLen[1], SRCN.cat))}%`, 'lungimea robustă, gratis când lungimea variază', K.teal],
].forEach(([v, l, col], i) => { kpi(s, `kr${i}`, X0 + 5.6, 1.25 + i * 1.13, 3.3, v, l, col); ['c', 'v', 'l'].forEach(q => appear(`kr${i}${q}`, 900 + i * 250)); });
T(s, `Ablația: trei gene nu făceau nimic și le-am scos; primul magazin ales după clienți aduce +${ro(reg('ablație first pick', gaFirst[1], SRCN.cat))}% și singur.`, { objectName: 'ab', x: X0, y: 4.6, w: CW, h: 0.4, fontSize: 13, color: K.ink });
appear('ab', 1700);
notes(s, `Ioan: ${reg('generații rulate', gaRun[1], SRCN.cat)} generații din ${gaRun[2]}, oprit când a ajuns la convergență; din generația 11 a rămas același lider (G1). Pe meciuri noi, G1 a ieșit cam jumătate din cât arăta în GA: cel mai bun dintre multe scoruri zgomotoase e umflat (winner's curse), iar lungimile variate din GA avantajează boții care nu presupun 500. Ablația (${SRCN.cat} §6.2): unele gene (cap γ 1,5, S2, fără cash rescue) ajută doar împreună. Din G1 a ieșit varianta „lean” L4, baza pentru VB-07.`);

// 18. Linia VB ---------------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[4], 'Linia VB: un pas, un test');
const VBL = [
  ['VB-07', `×${ro(reg('VB-07 vs VB+', vb07[1], SRCN.cat))}`, 'vs VB+', 'L4 din GA + cursa de rating + buffer 2%', K.teal],
  ['VB-08', `×${ro(reg('VB-08 vs VB-07', vb08[1], SRCN.ctx))}`, 'vs VB-07', 'pornire: rezervă și contracte scurte', K.teal],
  ['VB-09', `×${ro(reg('VB-09 vs VB-07', vb09[1], SRCN.ctx))}`, 'vs VB-07', 'rezervă de 20k: plătește destul', K.teal],
  ['VB-10', `×${ro(reg('VB-10 vs VB-09', vb10[1], SRCN.ctx))}`, 'vs VB-09', 'bani păstrați pentru al doilea magazin', K.teal],
  ['VB-11', `${reg('VB-09 locuri fără magazin', vb11z[1], SRCN.ctx)} → ${reg('VB-11 locuri fără magazin', vb11z[3], SRCN.ctx)}`, `locuri fără magazin din ${nfr(num(vb11zN))}`, 'primul magazin din top 12: champion', K.green],
  ['VB-12', `×${ro(reg('VB-12 vs VB-11', vb12g[1], SRCN.ctx))}`, 'vs VB-11', 'aprovizionare împărțită + timing: în test', K.gold],
];
VBL.forEach(([t, v, vs, what, col], i) => {
  const w = 1.4, x = X0 + i * (w + 0.1), champ = t === 'VB-11';
  card(s, `v${i}`, x, 1.3, w, 2.75, champ ? 'EEF5EF' : K.card);
  s.addShape(pres.shapes.RECTANGLE, { objectName: `vb${i}`, x, y: 1.3, w, h: champ ? 0.12 : 0.07, fill: { color: col }, line: { color: col, width: 0 } });
  T(s, t, { objectName: `vt${i}`, x: x + 0.1, y: 1.48, w: w - 0.2, h: 0.32, fontSize: 15, bold: true, color: col });
  T(s, v, { objectName: `vv${i}`, x: x + 0.1, y: 1.85, w: w - 0.2, h: 0.45, fontSize: champ ? 17 : 20, bold: true, color: K.ink });
  T(s, vs, { objectName: `vs${i}`, x: x + 0.1, y: 2.32, w: w - 0.2, h: 0.4, fontSize: 11, color: K.muted });
  T(s, what, { objectName: `vw${i}`, x: x + 0.1, y: 2.92, w: w - 0.2, h: 1.3, fontSize: 12, color: K.ink });
  [`v${i}`, `vb${i}`, `vt${i}`, `vv${i}`, `vs${i}`, `vw${i}`].forEach(k => appear(k, 200 + i * 300));
});
band(s, 'bnd', [{ text: 'Testat și live: ', options: { bold: true, color: K.spice } },
  { text: `jump-ul proporțional din VB-07 a jucat ${jump[3]} meciuri reale contra VB fără jump: ${fxr(+reg('jump live', num(jump[1].replace(',', '.')), SRCN.cat))}, câștigând ${reg('jump meciuri câștigate', jump[2], SRCN.cat)}.` }], 4.3, 0.55);
notes(s, `Ioan a construit linia VB din rezultatele GA-ului și ale tuturor (${SRCN.cat} §6.8, ${SRCN.ctx}). Fiecare pas e comparat cu cel dinainte, pe seed-uri noi, deci câștigurile nu se înmulțesc între ele: sunt pași măsurați fiecare față de baza lui. VB-11 rezolvă riscul de descalificare găsit de X în testul held-out (${vb11z[1]} → ${vb11z[3]} locuri fără magazin din ${nfr(num(vb11zN))}, câmpul cu 16 copii, modelul sniper). VB-12 (Ioan: aprovizionare împărțită la 3% din capacitatea furnizorului, ${SRCN.vb12}; X: timing-ul ofertei finale) e următorul candidat.`);

// 19. Ce a rezultat, pe bucăți -----------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[5], 'Ce a adus fiecare bucată');
const hdr = ['Bucata', 'Ce face acum', 'Cât aduce', 'Cum știm'].map(t => ({ text: t, options: { bold: true, color: 'FFFFFF', fill: { color: K.ink } } }));
const RES = [
  ['Licitația', 'urcă mult doar pentru cel mai bun magazin rămas', `×${ro(vbPair[1])}`, `${vbPairN} de meciuri pereche, simulator`],
  ['Lungimea jocului', `prior de ${V.prior_playing_ticks} de tick-uri, lungimea reală citită din joc`, `${fxr(+x24[2])} / ${fxr(+x24[3])}`, `referee pe server, ${x24[1]} + ${x24[1]} meciuri`],
  ['Preț și rating', 'cursa de rating + buffer de stoc 2%', `×${ro(x25lo.toFixed(3))}–${ro(x25hi.toFixed(3))}`, `${nfr(num(x25[1]))} de meciuri pereche pe câmp`],
  ['Bani și pornire', 'rezervă de 20k, bani pentru al doilea magazin', `×${ro(vb09[1])} · ×${ro(vb10[1])}`, 'meciuri noi, față de pasul anterior'],
  ['Siguranța (DNQ)', 'primul magazin din top 12', `${nfr(+hoArms[1])} → ${nfr(+ho11z[0][1])}`, `locuri fără magazin din ${nfr(+hoArms[2])}, held-out`],
  ['Pornirea live', 'primele contracte chiar în tick-ul 0', `${ro(vb12s[3])}–${ro(vb12s[4])} s → ${vb12s[1]}–${vb12s[2]} ms`, 'server local, 8 echipe'],
];
reg('VB-09 arms race fără magazin', hoArms[1], SRCN.ho); reg('VB-11 arms race fără magazin', ho11z[0][1], SRCN.ho);
reg('pornire VB-12 (ms)', `${vb12s[1]}–${vb12s[2]}`, SRCN.ctx); reg('pornire înainte (s)', `${vb12s[3]}–${vb12s[4]}`, SRCN.ctx);
const rrowsR = [hdr].concat(RES.map(r => [{ text: r[0], options: { bold: true } }, r[1], { text: r[2], options: { bold: true, color: K.green } }, { text: r[3], options: { color: K.muted } }]));
s.addTable(rrowsR, { objectName: 'rt', x: X0, y: 1.25, w: CW, colW: [1.55, 3.3, 1.75, 2.3], fontFace: BODY, fontSize: 12, color: K.ink, border: { type: 'solid', color: K.line, pt: 0.75 }, fill: { color: K.card }, rowH: 0.42, valign: 'middle' });
log(RES.map(r => r.join(' | ')).join('\n'));
appear('rt', 200);
T(s, 'Fiecare cifră e măsurată față de baza ei, deci nu se înmulțesc între ele.', { objectName: 'fn', x: X0, y: 4.65, w: CW, h: 0.35, fontSize: 12, color: K.muted });
appear('fn', 900);
notes(s, `Licitația: value bidder vs vechiul champion (${SRCN.cmp}, §2). Lungimea: X24, referee pe serverul real (${SRCN.xf}). Preț și rating: X25, câmpurile team / mix / zoo / clone18 (${SRCN.xf}). Bani și pornire: VB-09 vs VB-07 și VB-10 vs VB-09 (${SRCN.ctx}). Siguranța: arms race cu 16 copii VB-09, held-out (${SRCN.ho}). Pornirea live: fix-ul de runtime al lui Ioan, măsurat cu startup_latency.py (${SRCN.ctx}); se aplică tuturor boților.`);

// 20. In-sample vs held-out --------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[5], 'Cifra mare din simulare nu era cea reală');
insight(s, {
  believed: `În simulare, VB-09 făcea ${fxr(+hoIn[2])} față de champion, pe ${nfr(num(reg('VB-09 in-sample meciuri', hoIn[1], SRCN.ho)))} de meciuri.`,
  found: `Pe rivali și seed-uri nefolosite la tuning a rămas ×${ro(reg('VB-09 held-out min', ho9[1], SRCN.ho))}–${ro(reg('VB-09 held-out max', ho9[2], SRCN.ho))}. Iar când toți licitau mare, ieșea fără niciun magazin în ${reg('VB-09 DNQ %', hoArms[3], SRCN.ho)}% din locuri, adică descalificat.`,
  changed: 'Ioan a lărgit alegerea primului magazin la top 12 (VB-11). Câștigul a rămas, iar locurile fără magazin au scăzut de ~35 de ori.',
  kpis: [[`${fxr(+hoIn[2])} → ×${ro(ho9[1])}`, 'in-sample → held-out', K.red],
    [`${nfr(+hoArms[1])} → ${nfr(+ho11z[0][1])}`, `locuri fără magazin din ${nfr(+hoArms[2])} (arms race)`, K.green],
    [`×${ro(reg('VB-11 held-out min', ho11[1], SRCN.ho))}–${ro(reg('VB-11 held-out max', ho11[2], SRCN.ho))}`, 'VB-11 vs vechiul champion, held-out', K.green]],
});
notes(s, `X a rulat 20.000 de meciuri pereche (${SRCN.ho}): 10.000 in-sample (rivalii pe care a fost reglat VB-09, deci optimist) și ${nfr(num(hoN))} held-out (câmpuri, seed-uri și setări ascunse noi, două modele de licitație). În al doilea arms race (rivali care plătesc mult) locurile fără magazin au scăzut de la ${reg('VB-09 high payers fără magazin', hoArms2[1], SRCN.ho)} la ${ho11z[1][1]}. Vechiul champion avea 0, dar câștiga mult mai puțin; riscul rămas pentru VB-11 e de ${ro(ho11z[1][3])}–${ro(ho11z[0][3])}% din locuri.`);

// 21. Champion-ul: VB-11 ------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[5], 'Champion-ul nostru: VB-11, de la licitație la ultimul tick');
const steps = [
  ['Licitația', K.spice, [
    `Primul magazin: unul din top ${reg('first pick top', V.first_pick_top, SRCN.vb11)} după clienți.`,
    `Apoi doar cele mai bune: top ×${ro(reg('selection multiplier', V.select_top_mult, SRCN.vb11))} din sloturile libere.`,
    `Limita urcă abrupt doar pentru cel mai bun magazin rămas (γ ${ro(reg('cap gamma', V.cap_rel_gamma, SRCN.vb11))}).`]],
  ['Bani și marfă', K.teal, [
    `Păstrează ${nfr(reg('rezervă cash', V.reserve_cash, SRCN.vb11))} de credite pentru marfă și ${nfr(reg('rezervă magazin 2', V.second_store_reserve, SRCN.vb11))} pentru al doilea magazin.`,
    `Comandă vânzările așteptate + ${reg('stock buffer %', pc(V.stock_buffer_frac), SRCN.vb11)}%.`]],
  ['Prețul', K.gold, [
    'Învață cererea la fiecare tick, chiar și când vinde tot.',
    `Cursa de rating: puțin mai ieftin în zonele comune, până la ratingul ${ro(reg('rating țintă', V.rr_ceiling, SRCN.vb11))}.`]],
  ['Finalul', K.green, [
    `Nu fixează lungimea: pornește de la ${reg('prior lungime', V.prior_playing_ticks, SRCN.vb11)} de tick-uri și o citește din joc.`,
    `Ultima ofertă: high + ${reg('jump headroom %', pc(V.snipe_jump_headroom), SRCN.vb11)}% din distanța până la limită.`]],
];
steps.forEach(([t, col, lines], i) => {
  const x = X0 + i * 2.25;
  card(s, `st${i}`, x, 1.25, 2.1, 2.7);
  s.addShape(pres.shapes.RECTANGLE, { objectName: `sb${i}`, x, y: 1.25, w: 2.1, h: 0.07, fill: { color: col }, line: { color: col, width: 0 } });
  T(s, `${i + 1}. ${t}`, { objectName: `stt${i}`, x: x + 0.12, y: 1.38, w: 1.9, h: 0.35, fontSize: 15, bold: true, color: col });
  bullets(s, `std${i}`, lines, x + 0.06, 1.78, 1.98, 2.12, 12);
  [`st${i}`, `sb${i}`, `stt${i}`, `std${i}`].forEach(k => appear(k, 200 + i * 400));
});
kpi(s, 'r0', X0, 4.08, 2.85, `×${ro(ho11[1])}–${ro(ho11[2])}`, `vs champion-ul anterior, ${nfr(num(hoN))} de meciuri held-out`, K.green);
kpi(s, 'r1', X0 + 3.0, 4.08, 2.85, `${ro(ho11z[1][3])}–${ro(ho11z[0][3])}%`, 'locuri fără magazin, chiar când toți plătesc mult', K.teal);
kpi(s, 'r2', X0 + 6.0, 4.08, 2.85, `locul ${reg('loc meci practică', practice[1], SRCN.ctx)} din ${practice[2]}`, 'VB-10, predecesorul, în meciul de practică', K.teal);
['r0', 'r1', 'r2'].forEach((p, i) => ['c', 'v', 'l'].forEach(q => appear(p + q, 1900 + i * 200)));
notes(s, `VB-11 = ${SRCN.vb11} peste ${SRC.champ} (${de(Object.keys(V).length, 'setări')} în total). E modelul testat și verificat: held-out ×${ro(ho11[1])}–${ro(ho11[2])} față de champion-ul anterior, în toate câmpurile, și riscul de descalificare redus de ~35 de ori (${SRCN.ho}, §3).`,
  `Champion-ul anterior e cel din ${SRC.champ}: bidding-v1 al lui Matei (valoarea A1, selecție ×${ro(P.select_top_mult)}, jump ${nfr(P.snipe_jump_min)}–${nfr(P.snipe_jump_max)}), cu fix-urile din 5 dec. Același cod C++ de decizie rulează în arenă și live; launcher-ul repornește botul automat (de cel mult ${de(reg('launcher restarts', maxRestarts, 'scripts/run-champion.sh'), 'ori')}), iar botul își planifică un tick în ${ro(reg('µs per tick', sp.bid[2], SRC.review))} µs.`);

// 22. Următorul candidat: VB-12 -----------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[5], 'Următorul candidat: VB-12, în test');
columns(s, [
  ['Ioan: pornire și aprovizionare', K.teal, ['Primul contract pleacă în tick-ul 0, nu după 1–2 secunde.', 'O comandă ia cel mult 3% din capacitatea unui furnizor; restul merge la următorul.']],
  ['X: timing-ul ultimei oferte', K.spice, ['Probe bids măsoară latency-ul real până la server.', 'Ultima ofertă pleacă cât mai târziu, dar la timp.', 'Asigurare: oferta întreagă cu ~1 s înainte; ultima doar dacă am fost depășiți.']],
], 1.25, 2.2, 15, 14);
[[`${vb12s[1]}–${vb12s[2]} ms`, `primul contract (înainte: ${ro(vb12s[3])}–${ro(vb12s[4])} s)`, K.green],
 [`${ro(reg('late min %', swLo, SRCN.propSweep))}–${ro(reg('late max %', swHi.toFixed(1), SRCN.propSweep))}%`, 'oferte finale întârziate, la orice regulă de timing', K.red],
 [`0 din ${nfr(num(reg('probe trimise', swProbes, SRCN.propSweep)))}`, 'probe acceptate de server: sunt sigure', K.teal],
].forEach(([v, l, col], i) => { kpi(s, `kk${i}`, X0 + i * 3.0, 3.85, 2.85, v, l, col); ['c', 'v', 'l'].forEach(q => appear(`kk${i}${q}`, 1500 + i * 200)); });
notes(s, `Partea lui Ioan (${SRCN.vb12}): fix-ul de runtime (botul aștepta evenimentul de la tick-ul 1) și aprovizionarea împărțită, ×${ro(vb12g[1])} față de VB-11 în simulator (${SRCN.ctx}).`,
  `Partea lui X (${SRCN.prop}, sweep-ul final din commit-ul 11c8e7c): ${swGames} meciuri pe serverul real, fiecare cu altă rețea aleatoare, ${nfr(num(swAudit))} de oferte finale verificate după ora reală de sosire. Nicio regulă de timing nu ajunge la 0 întârzieri, pentru că vârfurile de 1–3 s bat orice marjă. Vechiul timing (VB-11) a lăsat ${reg('oferte netrimise VB-11', swUnsent, SRCN.propSweep)} oferte netrimise; varianta z 2,33 a pierdut ${reg('magazine pierdute din timing', swLost, SRCN.propSweep)} magazine din cauza timing-ului. De aici asigurarea, care e acum în test pe aceleași rețele. Champion-ul rămâne VB-11 până trece testul.`);

// 23. Finala: cele trei runde --------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[6], 'Cum am jucat cele trei runde');
const dash = v => (v == null || v === '' ? '—' : typeof v === 'number' ? nfr(v) : String(v));
const rrows = [[{ text: 'Runda', options: { bold: true } }, { text: 'Net worth', options: { bold: true } }, { text: 'Locul', options: { bold: true } }, { text: 'Magazine', options: { bold: true } }, { text: 'Ce am schimbat după', options: { bold: true } }]]
  .concat(RND.rounds.map(r => [String(r.round), dash(reg(`round ${r.round} net worth`, r.net_worth ?? '—', RJ)), dash(reg(`round ${r.round} rank`, r.rank ?? '—', RJ)) + (r.rank != null && r.teams ? ` / ${r.teams}` : ''), dash(r.outposts_won), dash(r.adapted_after)]));
s.addTable(rrows, { objectName: 'rt', x: X0, y: 1.25, w: CW, colW: [0.8, 1.6, 0.9, 1.4, 4.2], fontFace: BODY, fontSize: 13, color: K.ink, border: { type: 'solid', color: K.line, pt: 0.75 }, fill: { color: K.card }, rowH: 0.4 });
log(rrows.map(r => r.map(c => (typeof c === 'string' ? c : c.text)).join(' | ')).join('\n'));
const st = RND.standing || {};
T(s, played.length
  ? `După ${played.length === 1 ? 'o rundă' : played.length + ' runde'}: ${dash(st.total_net_worth)} net worth în total, locul ${dash(st.rank)}.${st.takeaway ? ' ' + st.takeaway : ''}`
  : 'Completăm după runde.',
  { objectName: 'rs', x: X0, y: 3.0, w: CW, h: 0.6, fontSize: played.length ? 15 : 18, bold: true, color: played.length ? K.ink : K.spice });
card(s, 'bl', X0, 3.75, CW, 1.2, K.soft);
T(s, [{ text: 'Între runde: ', options: { bold: true, color: K.spice } },
  { text: `ce a văzut botul → aceeași lume în simulator → mii de meciuri în câteva minute (${ro(reg('final-like games/s again', k3(/final-like games\/s/), SRC.x3))} pe secundă) → reconectare. Lecția 1 e valabilă și aici: nimic netestat nu ajunge live.` }],
  { objectName: 'blt', x: X0 + 0.2, y: 3.88, w: CW - 0.4, h: 0.95, fontSize: 13 });
appear('rt', 200); appear('rs', 700); appear('bl', 1100); appear('blt', 1100);
notes(s, `${played.length ? 'Luați fiecare rundă pe rând: scorul, locul și de ce; apoi ce am schimbat și dacă a meritat.' : '(Completați deck/rounds.json după runde, apoi: cd deck && node build_deck.js.)'} Clasamentul = suma net worth-ului din cele trei runde; între runde regulile permit editare → test → reconectare (${ORG}). Sursa: ${RJ}.`);

// 24. Încheiere ---------------------------------------------------------------------------------------------------------
s = slide();
head(s, CHAP[6], 'Pe scurt');
bullets(s, 'b', [
  'Am împărțit jocul în licitație, ce vine după ea și infrastructură, fiecare cu omul ei.',
  'Am testat fiecare idee pe meciuri pereche, apoi pe lumi nevăzute, apoi pe serverul real.',
  'Genetic algorithm-ul a combinat ce aveam; linia VB a reparat, pas cu pas, ce nu mergea.',
  `Champion-ul, VB-11, e verificat held-out: ×${ro(ho11[1])}–${ro(ho11[2])} față de cel anterior, aproape fără risc de descalificare.`,
], X0, 1.3, CW, 2.7, 17);
T(s, 'Mulțumim! Întrebări?', { objectName: 'ty', x: X0, y: 4.2, w: CW, h: 0.6, fontSize: 26, bold: true, color: K.spice });
appear('b', 200); appear('ty', 1100);
notes(s, `Închidem cu cele patru idei, apoi întrebările (5 minute). Credite: engine-ul, arena de practică, testele mari și timing-ul: X; licitația, discount guard-ul, arbitrul meci cu meci și brațele de modele: Matei; estimarea cererii, testele cu lungimea cunoscută, GA-ul, linia VB și Simulation Dashboard: Ioan. Cifre de rezervă: deck/numbers.json; documentul complet: docs/DESIGN_RECORD.html.`);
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
