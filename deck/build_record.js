// SpiceRush design record, from the same facts as the deck (deck/facts.json, written by build_deck.js).
//   node deck/build_deck.js && node deck/build_record.js          → docs/DESIGN_RECORD.html
//   node deck/build_record.js --md                                 → the same text as Markdown on stdout
const fs = require('fs');
const path = require('path');
const ROOT = path.join(__dirname, '..');
const F = JSON.parse(fs.readFileSync(path.join(__dirname, 'facts.json'), 'utf8'));
const x = (r, d = 3) => `×${Number(r).toFixed(d)}`;
const ci = (c, d = 3) => `[${Number(c[0]).toFixed(d)}, ${Number(c[1]).toFixed(d)}]`;
const nf = v => Math.round(v).toLocaleString('en-US');
const R = F.referee;

const md = `# SpiceRush — design record

*Generated ${F.built.slice(0, 10)} by \`deck/build_record.js\` from \`deck/facts.json\` (every number read from the repo by \`deck/build_deck.js\`; see \`deck/numbers.json\` for the source file of each one).*

## 1. What we are building
A bot for the HackITall 2026 *Spice Rush* game: each tick (≈ ${F.game.tick_s} s) a team buys spice from suppliers, sets prices and sells in the outposts it won at auction. The final: ≈ ${F.game.ticks} ticks per match (organizers: "around, don't rely on it"), exactly ${F.game.outposts} outposts with at most ${F.game.max_per_team} per team, ${F.game.final_rounds} rounds on ${F.game.maps} different maps, rivals' prices hidden. Our test field mirrors it: ${F.game.referee_teams} teams, ${F.game.auction.toLowerCase()} auctions.

**Goal:** the highest score across the final rounds, with a bot that cannot crash and makes no decision we cannot explain.

## 2. Architecture
| Part | What it is | Why |
|---|---|---|
| C++ engine (\`engine/\`) | line-by-line copy of the organizers' Java server rules | practise millions of games offline |
| Batch runner (\`spicesim batch\`) | all cores, common random numbers, resumable shards | fair comparisons at volume |
| Generators | Las Vegas maps (${F.sim.lv_players[0]}–${F.sim.lv_players[1]} players → ${F.sim.lv_stores[0]}–${F.sim.lv_stores[1]} outposts); Monte Carlo hidden settings | no map memorising; robustness to what we cannot see |
| Strategy \`${F.champion.strategy}\` | auction valuation + supply/pricing with online demand learning | ${F.champion.n_params} tuned settings, all explainable |
| Live bot (\`${F.champion.runtime === 'cpp' ? 'spicebot_cpp' : 'spicebot'}\`) | REST + SSE + last-second auction sniper, supervisor, HTTPS tunnel | same policy code as the simulator |
| Loops + gate (\`bots/learn/\`) | one change at a time, paired statistics, fresh seeds | keep only real gains |
| Referee (\`bots/arena/evaluate.py\`) | candidates vs champion on the real Java server | final say before a switch |

## 3. Key decisions and evidence
### 3.1 The engine is an exact copy
Two real games recorded on the Java server, every action replayed in the engine: ${F.parity.teamOk}/${F.parity.teamN} team-ticks and ${F.parity.storeOk}/${F.parity.storeN} store-ticks identical, ${F.parity.aucOk}/${F.parity.aucN} auction rounds with the same winner, ${F.parity.actions} live actions, largest score gap ${F.parity.maxDiff}. Limit: this proves the code we have, on the default map; hidden constant changes on the organizers' build would not show.

### 3.2 Practise on unseen worlds
Throughput: ${F.sim.games_per_s} final-like games/s on the laptop (${x(F.sim.speedup, 1)} vs one thread), ${F.sim.h_per_100k} h per 100,000 games. Game length is now drawn from N(${F.sim.length_prior[0]}, ${F.sim.length_prior[1]}) in [${F.sim.length_prior[2]}, ${F.sim.length_prior[3]}]; loops 2–4 used a wider ${F.sim.old_prior[0]}–${F.sim.old_prior[1]} prior.

### 3.3 Keep only what survives a strict gate
${F.gate_text}

| Loop | Experiments logged | Games simulated | Kept |
|---|---|---|---|
${F.loops.map(l => `| ${l.loop} | ${l.rows} | ${l.games_lower_bound ? '≥ ' : ''}${nf(l.games)} | ${l.kept} |`).join('\n')}

Two early tuning "wins" (+${F.vanished_wins_pct[0]}%, +${F.vanished_wins_pct[1]}%) vanished on fresh games — that is the winner's curse, and why every keeper is re-checked on an independent block. Kept changes held up: A+2 vs A+ on an independent block (${F.winners_curse.fresh.seed0}+, ${F.winners_curse.fresh.games} paired games) ${x(F.winners_curse.fresh.r)} ${ci(F.winners_curse.fresh.ci)}, the same as the loop's like-for-like number (the loop's headline ×1.047 compared against an older A+ without hold_price_until_stock).

### 3.4 Champion and candidates
| Bot | Settings changed vs champion | Sim vs champion, 500 ticks | Random length |
|---|---|---|---|
| A (champion) | ${F.champion.strategy}, ${F.champion.n_params} settings (real-server referee ${F.champion.comboA_gain} vs the previous champion) | — | — |
| A+ | ${F.candidates.aplus.join(', ')} | ${x(F.sim_vs_A.aplus.r)} ${ci(F.sim_vs_A.aplus.ci)} | ${x(F.sim_vs_A.aplus.mc)} |
| A+2 | ${F.candidates.aplus2.join(', ')} | ${x(F.sim_vs_A.aplus2.r)} ${ci(F.sim_vs_A.aplus2.ci)} | ${x(F.sim_vs_A.aplus2.mc)} |
| A + discount only | ${F.candidates.adisc.join(', ')} | not measured separately | — |

The discount only switches on when the bot expects ≥ ${F.candidates.long_game_ticks} ticks.

### 3.5 Real-server referee: promising, not yet conclusive
| Run | Scenario | Candidate median | Champion median | Ratio | 95% CI (bootstrap over seats) |
|---|---|---|---|---|---|
${[['A+2', R.aplus2], ['A + discount', R.adisc]].flatMap(([n, o]) => Object.entries(o).map(([k, v]) => `| ${n} | ${k} | ${nf(v.cand)} | ${nf(v.champ)} | ${x(v.r)} | ${ci(v.ci, 2)} |`)).join('\n')}

${R.games_per_scenario} games per scenario, ${R.errors} bot errors. The fixed rule rejects any scenario below −${R.max_regression * 100}%, so both runs were rejected — yet every interval includes 1.0.
**A/A finding:** in the 50-tick games every bot probed a contract cap of ${F.aa.cap} (game length ${F.aa.T[0]}–${F.aa.T[1]}), below the ${F.aa.threshold}-tick discount threshold, so "A + discount" ran the champion's exact code: its ${x(R.adisc['default-50'].r)} there is pure luck. **Decision:** keep the champion until a much larger, paired real-server test (AWS job 1) agrees.

### 3.6 Robustness to the simulator's blind spots (A+2 vs champion)
| Auction regime | Length | Median ratio | 95% CI | Games |
|---|---|---|---|---|
${F.robust.map(r => `| ${r.regime} | ${r.length === 't500' ? '500 ticks' : 'random'} | ${x(r.median)} | ${ci(r.ci)} | ${nf(r.games)} |`).join('\n')}

### 3.7 Reliability
* Tick-1 crash: ${F.crash.old[0]}/${F.crash.of} and ${F.crash.old[1]}/${F.crash.of} bots died per game (a library's thread-local cleanup corrupted the heap when the sniper thread stopped); a parsing guard alone left ${F.crash.guard[0]} and ${F.crash.guard[1]}; the library fix left ${F.crash.fixed} (${F.crash.finished[0]}/${F.crash.finished[1]} finished). Real-server referee: ${F.crash.referee_seat_games} seat-games, ${F.crash.referee_errors} errors.
* HTTPS: the C++ bot has no TLS, so \`scripts/tls_tunnel.py\` carries it to https:// servers (started by \`scripts/run-champion.sh\`). Test: ${F.tls.bots}-bot match, ${F.tls.snipes_ok}/${F.tls.snipes} snipes accepted, ${F.tls.errors} errors, ${F.tls.rtt_ms} ms snipe round trip.

### 3.8 Speed
~${F.speed.estimator_pct}% of simulation time is the per-tick demand re-fit, ~${F.speed.engine_pct}% the game engine. Compiler builds change nothing (games/s: -O3 ${F.speed.base.join('–')}, LTO+native ${F.speed.lto.join('–')}, PGO+LTO+native ${F.speed.pgo.join('–')}). Next: warm-start the fit (est. ${F.speed.warm[0]}–${F.speed.warm[1]}× faster, must pass the gate). The live bot needs ${F.speed.us_bid} µs per bid and ${F.speed.us_tick} µs per tick (p99 ${F.speed.p99_us} µs) against a ${F.speed.tick_ms} ms tick.

## 4. Plan (AWS)
| # | Job | Why |
|---|---|---|
${F.aws_jobs.map(j => `| ${j.n} | ${j.name} | ${j.why.replace("see §4", "see §3.8 Speed")} |`).join('\n')}

## 5. Risks we accept
* The simulator's auction is a model of real bidding; LOOP4 tested cap, sniper and mixed regimes, but real teams may behave differently.
* Rivals in our tests are our own zoo; the real field may be stronger.
* Small real-server samples: decisions wait for the large AWS referee.

## 6. Rebuild
\`cd deck && npm install && node build_deck.js && node build_record.js\` · previews: \`powershell -File deck/render_preview.ps1\`, then \`node build_deck.js\` again to embed them in \`deck/preview.html\`.
`;

if (process.argv.includes('--md')) { process.stdout.write(md); process.exit(0); }

// tiny Markdown → HTML (headings, tables, bullets, paragraphs, **bold**, *em*, `code`)
const esc = t => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const inline = t => esc(t).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/(^|[\s(])\*(?!\s)(.+?)\*(?=[\s).,:;]|$)/g, '$1<em>$2</em>');
const out = [];
const lines = md.split('\n');
for (let i = 0; i < lines.length; i++) {
  const l = lines[i];
  if (/^#{1,3} /.test(l)) { const k = l.match(/^#+/)[0].length; out.push(`<h${k}>${inline(l.slice(k + 1))}</h${k}>`); }
  else if (l.startsWith('|')) {
    const rows = [];
    while (i < lines.length && lines[i].startsWith('|')) rows.push(lines[i++]);
    i--;
    const cells = r => r.slice(1, -1).split(' | ').map(c => c.trim());
    out.push('<table><thead><tr>' + cells(rows[0]).map(c => `<th>${inline(c)}</th>`).join('') + '</tr></thead><tbody>' +
      rows.slice(2).map(r => '<tr>' + cells(r).map(c => `<td>${inline(c)}</td>`).join('') + '</tr>').join('') + '</tbody></table>');
  } else if (l.startsWith('* ')) {
    const items = [];
    while (i < lines.length && lines[i].startsWith('* ')) items.push(lines[i++].slice(2));
    i--;
    out.push('<ul>' + items.map(t => `<li>${inline(t)}</li>`).join('') + '</ul>');
  } else if (l.trim()) out.push(`<p>${inline(l)}</p>`);
}
const html = `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SpiceRush — design record</title><style>
body{font:16px/1.55 Calibri,"Segoe UI",sans-serif;background:#FBF8F3;color:#1F2430;max-width:960px;margin:0 auto;padding:28px 20px 60px}
h1{color:#C8551F;font-size:32px;margin-bottom:4px}h2{border-bottom:2px solid #E3DCD0;padding-bottom:4px;margin-top:34px}h3{color:#1F7A8C;margin-top:24px}
table{border-collapse:collapse;width:100%;background:#fff;margin:10px 0;font-size:14px}th,td{border:1px solid #E3DCD0;padding:6px 8px;text-align:left;vertical-align:top}th{background:#F3ECE2}
code{background:#F3ECE2;padding:1px 4px;border-radius:3px;font-size:13px}p em{color:#5B6270}a{color:#C8551F}
</style></head><body>${out.join('\n')}<p><a href="../SHOWROOM.html">← Showroom</a></p></body></html>`;
fs.writeFileSync(path.join(ROOT, 'docs', 'DESIGN_RECORD.html'), html);
console.log('wrote docs/DESIGN_RECORD.html');
