# Workflow decisions — ticked by the team on 2026-12-04 (all accepted, with the changes marked ✎)

Review this with the team. Tick `[x]` what you agree with. **(R)** = Claude's recommendation.
Add a comment after a line (`← …`) to change it. Nobody starts the task files until this is
ticked and pushed. Decisions already taken are in `team/ADR.md` (ADR-1…6) and are only repeated
here when they shape the workflow.

## 1. People and sessions
- [x] 1.1 Two Claude sessions now: **X** (this laptop) and **MATEI** (MATEI's laptop), each on its own account. **(R)**
- [x] 1.2 Each session is started by pasting its whole task file (`team/X_TASKS_1.md`, `team/MATEI_TASKS_1.md`) as the first prompt. **(R)**
- [x] 1.3 Each session may run forks/sub-agents in parallel, only on files it owns. ✎ **Max 2 forks at a time per session** (token budget).
- [x] 1.4 Third account **IOAN_REGELE** joins later from `IOAN_REGELE.md` + `team/IOAN_REGELE_TASKS_1.md` (written by X at wrap-up). **(R)**
- [x] 1.5 Next task files are numbered `<NAME>_TASKS_2.md`, `_3` … and written by the same session when its queue empties (copying the format). **(R)**

## 2. Who owns what (PLAN §4)
- [x] 2.1 **X:** C++ engine (simulator, auction, contracts), batch runner + C ABI, Las Vegas map generator, Monte Carlo priors, the C++ live bot runtime (HTTP/SSE/sniper), viz, deck, integration, dependencies, handoff. **(R)**
- [x] 2.2 **MATEI:** C++ policies (baseline port = live strategy, rival zoo, auction A1–A3, pricing P1–P3 incl. RST/Kalman, supply S1–S2), LightGBM/XGBoost surrogates + stacking, Optuna self-improvement loop, LNN/SNN experiments. **(R)**
- [x] 2.3 Shared contract `engine/include/spice/api.hpp`: additive changes only, announced in the status file first. **(R)**
- [x] 2.4 Nobody edits the other's paths; requests go through `SIGNAL NEED …`. **(R)**

## 3. Communication and scheduling
- [x] 3.1 Only through the repo: `team/status/X.md`, `team/status/MATEI.md` (append-only, each writes only their own). **(R)**
- [x] 3.2 No clock-time slots; dependencies are `SIGNAL …` lines (PLAN §6); blocked → next item or backlog. **(R)**
- [x] 3.3 Shared backlog B1–B10, claimed with `CLAIM B<n>` (first pushed claim wins). **(R)**
- [x] 3.4 Each session reports to its human every ~45 min or per milestone, 5 lines max. **(R)**
- [x] 3.5 Humans are asked only for: big pushes, installing skills/tools, ADR changes, anything in `workflow/` or the champion — via clickable (multi-select) questions plus a confirmation follow-up. **(R)**

## 4. Git and pushes
- [x] 4.1 Everyone on `main` until IOAN_REGELE joins; then branches `<name>/<topic>` (ADR-3). **(R)**
- [x] 4.2 Small green commits are pushed without asking; `git pull --rebase` first; never `--force`; never `upstream`. **(R)**
- [x] 4.3 Big pushes: summary to the humans + `/code-review` on the diff first. **(R)**
- [x] 4.4 ✎ **Everyone integrates, equal effort:** each session pulls, runs all tests (`pytest` + `ctest`), fixes integration breaks it finds (or posts `SIGNAL NEED fix …` if the break is in the other's files), and pushes. No single integrator.
- [x] 4.5 CI must stay green on Ubuntu + Windows; a red CI is fixed before new features. **(R)**

## 5. Quality gates (what "done" means)
- [x] 5.1 Every C++ formula is tested against the Python oracle `spicebot/econ.py` (exact equality). **(R)**
- [x] 5.2 The simulator must match the real Java server on a replayed match (sold, ratings, cash, to the unit) before any dataset is used for training. **(R)**
- [x] 5.3 A sim-found improvement counts only if it wins on **held-out maps** (never seen in training/search). **(R)**
- [x] 5.4 Final judge = the real-server referee (`arena.evaluate`, ADR-4): accept ≥ +2% median, no scenario worse than −3%, worst game not more than 10% worse, no extra zero-store games. **(R)**
- [x] 5.5 Never-DNQ guard (win ≥ 1 store every round) can't be weakened by any change. **(R)**

## 6. Simulations
- [x] 6.1 Volume: first 5k games (quick signal to MATEI), then **100k+**, more if throughput allows. **(R)**
- [x] 6.2 Maps: Las Vegas generator from the organizers' `generation.json` (always valid, rejection sampling), 6–20 players. **(R)**
- [x] 6.3 Hidden settings sampled (Monte Carlo) from wide priors: demand/customer 1.0–2.2, k 2–4, cancel penalty 10–50%, 30–600 ticks (300–600 added 2026-12-04, organizers ≈500), cap 1–3 stores, both auction types. **(R)**
- [x] 6.4 Rivals: a zoo (aggressive/passive bidder, undercutter, premium pricer, Go-like, random), not only self-play. **(R)**
- [x] 6.5 Common random numbers: compared versions always play the same map, settings and seats. **(R)**
- [x] 6.6 Split: 70% search maps / 30% held-out maps, by map seed. **(R)**

## 7. Algorithms (PLAN §3) — which to build
- [x] 7.1 Auction: A1 analytic + portfolio + scarcity, A2 Monte Carlo rollouts, A3 learned GBDT. **(R)**
- [x] 7.2 Pricing: P1 myopic exact, P2 lookahead/MPC with rating dynamics, P3 RST/PI controller + Kalman/RLS estimators. **(R)**
- [x] 7.3 Supply: S1 pipeline + cancel trick, S2 horizon LP. **(R)**
- [x] 7.4 A LightGBM meta-model (stacking) combines the algorithms' answers; XGBoost as a cross-check. **(R)**
- [x] 7.5 Trained models run inside the C++ bot as compiled code (no Python at runtime); fallback to the analytic answer on any error. **(R)**

## 8. Self-improvement and signal loops
- [x] 8.1 Optuna (TPE, then CMA-ES) over policy parameters on search maps; best re-checked on held-out maps every 25 trials. **(R)**
- [x] 8.2 The keep-bar rises with the number of trials (`0.05·√ln N`); stop when search and held-out results diverge (overfitting). **(R)**
- [x] 8.3 Fixed goal file `team/goal.json` that the loop cannot edit; every trial logged in `team/hypotheses.jsonl`. **(R)**
- [x] 8.4 Survivors become workflow cards for the real-server referee. **(R)**

## 9. Neural networks (research arm)
- [x] 9.1 Try CfC/LTC (liquid), LIF SNN (spiking), ESN and GRU — always benchmarked against LightGBM first. **(R)**
- [x] 9.2 An NN goes into the bot only if it beats the GBDT on held-out maps **and** fits the per-tick time budget. **(R)**
- [x] 9.3 Results go into `docs/research/NN_RESULTS.md` even when negative (useful for the pitch). **(R)**

## 10. Live bot cutover (ADR-1)
- [x] 10.1 The C++ bot replaces the Python bot only after the referee accepts it against the Python champion. **(R)**
- [x] 10.2 Until then the Python bot stays the competition fallback (`scripts/run-champion.sh`). **(R)**
- [x] 10.3 Freeze 1 day before the competition: only bug fixes, one full local match before each round. **(R)**

## 11. Outputs for the team and the pitch
- [x] 11.1 Viz: one self-contained HTML (map + owners + our decisions per tick), published as a page. **(R)**
- [x] 11.2 Deck: short animated PPTX (FlowStage recipe), every number read from the reports at build time. **(R)**
- [x] 11.3 Plan/ADR/this checklist published as a private page you can share. **(R)**

## 12. Compute
- [x] 12.1 Local first (20 cores here); AWS only once the project is complete (`team/AWS_SETUP.md`). **(R)**
- [x] 12.2 X reuses the existing AWS account/instance (separate folder, doesn't touch the paper bots); others make a new account. **(R)**

## 13. Skills and tools
- [x] 13.1 graphify (code graph first), dataviz (all charts), pptx + diagram-design (deck), deep-research (only if stuck), code-review/simplify (before big pushes), find-skills (discover more). **(R)**
- [x] 13.2 `ponytail`: look it up with find-skills; install only after a human OK. **(R)**
- [x] 13.3 No third-party skill/tool install without asking. **(R)**

## 14. Handoff
- [x] 14.1 Triggered by the human saying the session ends (target ~15:15–15:30), not by a clock. **(R)**
- [x] 14.2 X writes `IOAN_REGELE.md` (state, numbers, running jobs, commands) + `team/IOAN_REGELE_TASKS_1.md`; MATEI posts final numbers in its status file. **(R)**

## 15. Algorithm choice after testing (added by the team)
- [x] 15.1 When every algorithm has been tested, the results go into `team/ALGO_DECISIONS.md`: one table
      per decision (auction / pricing / supply / meta-model / NN) with score vs champion on held-out maps,
      worst case, decision latency, and charts of how each behaves (bids vs value, price paths, stock).
- [x] 15.2 It ends with **3 recommended config combos**: (A) best score, (B) fastest (lowest latency per
      decision / per tick), (C) balanced. The humans tick one before the C++ bot's config is frozen.
- [x] 15.3 Filled by MATEI (algorithm owner) with X's engine numbers (throughput, latency); either session
      may add rows. Nothing is switched on in the champion before the humans tick a combo there.
