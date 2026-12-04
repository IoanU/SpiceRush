# MATEI_TASKS_2 — from sim evidence to the competition bot

> Paste this whole file as the first prompt of the next MATEI Claude session (repo root = SpiceRush clone).
> Same rules as `team/MATEI_TASKS_1.md` (status protocol, signals, never wait, max 2 forks, FIG per task,
> ask the humans only for big pushes / installs / ADR / workflow / champion). Read first: the newest lines of
> `team/status/MATEI.md` and `team/status/X.md`, `team/ALGO_DECISIONS.md` (has a combo been ticked?),
> `docs/research/ALGOS_REPORT.md` (every result so far) and `docs/research/NN_RESULTS.md`.

## 0. Where MATEI_TASKS_1 ended (2026-12-04)

Done: M1–M9, B4, B9, liquidity rescue, auction-regime emulation. Key facts the next session must know:
* The C++ policies (`engine/policies/**`) are bit-identical to the Python champion when run as `baseline`
  (36 k sim decisions + live, 0 mismatches; `bots/tests/test_pol_baseline_parity.py`).
* **Money is in cash + the auction, not pricing.** P2 (MPC) and P3 (RST/RLS) are neutral; the exact
  demand formula with online-learned dpc/k beats every model (GBDT, CfC, GRU, SNN, ESN) by ~60×.
* **Valuation accuracy does not move the score, the bid level does.** A1 (analytic) is the best value
  predictor (R² 0.37); A2 (Monte Carlo) and A3 (GBDT) tie the tuned A1; stacking adds nothing.
* Tuned combo A (`auction_a1` + `docs/results/M7/m7a_confirm.json`): sim median ×1.36 / ×1.46 when rivals
  bid up to their value; ×1.005–1.012 against last-second snipers (live-like) — never worse.
* **Sim/live auction gap:** the sim clears at the runner-up's cap; live snipers pay ~2 per store unless
  someone bids early. `sniper` wrapper + `compare.py --regime cap|sniper|mixed` emulate it (validated).
* Store value at auction time is mostly **game length** (R² 0.03 → 0.59 when known) + hidden settings + luck.
* Tools: `bots/learn/compare.py` (paired CRN evaluator, referee-rule metrics), `bots/learn/improve.py`
  + `team/goal.json` (Optuna loop), `bots/learn/datagen.py`, `surrogate.py`, `export_gbdt.py` (GBDT → C++),
  `stack.py`, `bots/nn/bench.py`; policies: baseline, auction_a1/a2/a3, pricing_p2/p3, zoo_*, record,
  sniper, valuation_probe.
* Local machine notes: Linux (Arch), zsh; `source scripts/env.sh` works in zsh and bash; graphify is a
  local code-only graph (`graphify query …`), kept out of git. torch/ncps/snntorch/cmaes installed locally
  with `uv pip` (SIGNAL NEED posted).

## Priority queue

1. **Referee verdicts (check first).** Combos A and C were run through Ioan's league referee locally
   (scenarios default-50, hidden-70, parallel-60 + `scarce-50` = 8 teams × 3 stores on 24 stores) — results in
   the newest `NOTE` lines of `team/status/MATEI.md`. If a human ticked a combo in `team/ALGO_DECISIONS.md`
   §6, write the workflow card request (`SIGNAL CANDIDATE …`) for X/Ioan; never switch the champion yourself.
2. **C++ "silent death at tick 1"** (Ioan's league-baseline report, Windows evaluator, `cpp@<ref>`
   snapshot build). Not reproduced on Linux. With Ioan's `runs/*` logs: find whether it is the snapshot build,
   the runtime (X's `engine/bot/**` → `SIGNAL NEED fix …`) or a policy exception (then fix in
   `engine/policies/**` + a regression doctest). Blocks any C++ combo from becoming champion.
3. ~~**Game length during the auction**~~ — DONE 2026-12-04: not readable by players; knowing it does not help
   (common multiplier of all store values; `docs/results/game-length/known_T.json`). Old notes: Ideas: the auction length / round
   timing, map size and the organizers' round numbers as priors; posterior over T from public signals;
   bid as a function of the T-distribution (value is linear in T, risk is not). Evaluate with `compare.py`
   on settings with varied `playing_ticks` (held-out), both auction regimes. Target: tails (p10) ≥ 0.97.
4. **Rating-sensitivity learner** (makes P2 useful if the organizers raise `ratingDeltaScale`): infer the
   price-term scale online from our own rating changes (fulfilment term known when not sold out); feed it to
   P2; evaluate with `compare.py --override '{"rating_delta_scale":0.25}'` and the default constants.
5. **SNN / sequence models on live bid event trains** (M8 leftover): build a dataset from the referee's flight
   records (`runs/*/Team_*/bot-*.jsonl`, `auction` events with high bids and timestamps) → final price /
   P(contested); LightGBM first, then LIF SNN / CfC; results into `docs/research/NN_RESULTS.md`.
6. **Re-tune on X's sniper-style sim auction** once X posts it (`SIGNAL NEED sim auction realism`):
   `uv run python -m learn.improve --tag m7b` with the goal extended to both regimes.
7. Backlog (claim in `team/status/MATEI.md`): B5 (profile the hot loop — the demand estimator re-fit is
   ~50 % of policy time), B8 (literature notes for the pitch: RST, TAC SCM, sniping), B10 (statistical gates
   in Python: paired t / bootstrap CI on `compare.py` ratios so verdicts carry confidence intervals).
8. Wrap-up when the human ends the session: final numbers, running jobs, next steps in
   `team/status/MATEI.md`; X/Ioan write the handoff from it.
