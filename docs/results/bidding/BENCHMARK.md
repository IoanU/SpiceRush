# Benchmarking the bidding branch (`matei`) — for IOAN_REGELE

> **INVALID (2026-12-05, afternoon).** These results assume one bid per team and round and/or a first-price
> auction (rivals that never re-bid, `snipe_prob` 1, exact bids). The mentors clarified that the live auction is
> ASCENDING: re-bids are allowed >= 500 ms apart per team and lot, the high bid is public and the leader cannot
> raise. Sections 1-4 describe the old mechanism; do not use their numbers for decisions; see `docs/results/bidding/BENCHMARK.md` section 5.


Branch `matei` = main + the full bidding mechanism:
* **store selection** (policy): `select_top_mult` 1.5, `select_min_owned` 1 (first store as today, selective for
  the second -> never DNQ);
* **last-second jump bid** (runtime, issue #10): one shot at the final slot, `min(cap, high + J)`,
  J ~ U[`snipe_jump_min`, `snipe_jump_max`] per round (no early +1 bid: the leader cannot raise, and it
  reveals our style);
* **issue #11**: `snipe_*` / `bid_increment_frac` / jump keys in `--params` now reach the live sniper
  (note `sniper_config` in the flight record);
* **issue #12**: note `lobby_values` in the flight record = every store's cap, rank and A1 explain before round 1.

All new keys default to off: the champion's params behave exactly as on main.

## Candidate spec
```
cpp@origin/matei:auction_a1:{"a1_haircut":0.1931735499366078,"a1_wc_cycles":0.47666851302986446,"cash_shrink_qty":true,"hold_price_until_stock":true,"must_win_cap_frac":0.5907087906861901,"must_win_rounds_left":6,"must_win_spread":true,"reserve_cash":36474,"s2_frontload":true,"s2_min_margin":-0.046585569155815076,"stock_buffer_frac":0.29971277193888446,"select_top_mult":1.5,"select_min_owned":1,"snipe_jump_min":1500,"snipe_jump_max":3000}
```

## 1. Referee vs the champion (real server, 20 seats, paired rule)
```
bash scripts/build-server.sh && PORT=8081 bash scripts/run-server.sh      # other terminal
cd bots
uv run python -m arena.evaluate --rule paired --games 8 --label bidding-v1 --server http://127.0.0.1:8081 \
  --candidate 'cpp@origin/matei:auction_a1:{"a1_haircut":0.1931735499366078,"a1_wc_cycles":0.47666851302986446,"cash_shrink_qty":true,"hold_price_until_stock":true,"must_win_cap_frac":0.5907087906861901,"must_win_rounds_left":6,"must_win_spread":true,"reserve_cash":36474,"s2_frontload":true,"s2_min_margin":-0.046585569155815076,"stock_buffer_frac":0.29971277193888446,"select_top_mult":1.5,"select_min_owned":1,"snipe_jump_min":1500,"snipe_jump_max":3000}'
```
The report prints both rules (`median` and `paired`); `--rule paired` decides (MATEI item 2, awaiting the
humans' approval as the default). Use >= 8 games per scenario (2 candidate seats per 20-seat game).

## 2. Manual single match (watch it in the dashboard / admin page)
```
cd bots
uv run python -m arena.match --ticks 500 --tick-ms 500 --map ../workflow/maps/final20-s1.zip --label manual-bidding \
  --bots 'cpp@origin/matei:auction_a1:{"a1_haircut":0.1931735499366078,"a1_wc_cycles":0.47666851302986446,"cash_shrink_qty":true,"hold_price_until_stock":true,"must_win_cap_frac":0.5907087906861901,"must_win_rounds_left":6,"must_win_spread":true,"reserve_cash":36474,"s2_frontload":true,"s2_min_margin":-0.046585569155815076,"stock_buffer_frac":0.29971277193888446,"select_top_mult":1.5,"select_min_owned":1,"snipe_jump_min":1500,"snipe_jump_max":3000}' 'cpp@main:auction_a1:<champion params>' <18 more seats>
```
What to check in `runs/<ts>-manual-bidding/Team_*/bot-*.jsonl` of the candidate seats:
* `"what":"sniper_config"` -> `jump_min` 1500, `jump_max` 3000;
* `"what":"lobby_values"` -> 40 stores, `topology` true, ranks 1..40;
* `"what":"snipe"` -> exactly ONE shot per round, ~30-70 ms before the deadline, `amount` = high + jump.

## 3. Sim numbers behind it
`docs/results/bidding/README.md` (selection + jump vs A x1.38-1.47 on final-like fields, 0 extra DNQ in every
field incl. rivals that copy this strategy).

## 4. Live check on this branch (MATEI, real server, 20 seats, final20-s3, 500 ticks)
Candidate seats (Alpha, Gamma) vs champion A seats (Beta, Delta), 12 zoo, 4 baseline, one game:
* candidate 3,656,199 (3rd) / 3,311,134 (4th); champion 2,551,358 (8th) / 2,455,372 (9th) -> x1.38 (one game: direction only);
* candidate: ONE shot per round, won rounds 2 + 19 and 3 + 13 for 1,613-2,773 credits (= high + J); 3-4 rounds shot
  in total (style hidden); champion: two +1 shots per round, 12 rounds shot, won at 2 credits;
* `sniper_config` jump 1500-3000 on candidate seats, 0 on champion seats; `lobby_values` in LOBBY with 40 stores,
  topology true; 0 errors. `live/jump-summary.json`.
Fixes after this run: `lobby_values` assumed cash 0 in LOBBY (server reports balance 0 before the auction) ->
uses `auctionSettings.startingBalance`; selection now ranks stores by the A1 value BEFORE the cash clamp
(`rank_value`; clamped values tie at the cash limit). Sim on the same games: unchanged (x1.43-1.73, 0 DNQ).

## 5. 2026-12-05 afternoon: the auction is ASCENDING (mentors) — what changed
Re-bids are allowed (>= 500 ms apart per team and lot), the high bid is public, the leader cannot raise.
Deprecated and removed: the one-bid-per-round rule, the value bid (`value_bid`, `stock_reserve_ticks`,
`value_bid_minus_*`), exact bids (`snipe_bid_exact`, `bid_model_exact`, the sim wrapper's `exact`), the
`bidding.json` candidate and the 1 s margin. Bid models M1-M4 only give a CAP (what the store is worth to us);
the live sniper climbs:
* `snipe_attempts` N: N shots per round over the last ~N x 0.5 s; intermediate shots high + increment, the
  last one min(cap, high + J); default 2 (pre-final + final word); candidates use 5 ("bidding war");
* `bid_live3_snipe`: M4 caps with `snipe_attempts` 1 = silent until the final word, bids only if the price
  still fits the cap;
* `second_fallback_rounds` 8: in the last 8 rounds any store is wanted for the 2nd slot (UI sim 14:21: six
  selective champions each finished with ONE store while 10 stores went unsold).
The sim's cap auction (winner pays the runner-up's cap + 1) is the right model of a well-played ascending
round; results measured with `snipe_prob` 1 (first price) do not apply any more.

## 6. Final word = sealed bid (UI sim 14:55, 4x, 20 seats)
Nobody can answer a shot fired inside the last cooldown (500 ms), so the end of a round is a sealed-bid
auction among the final shots. With every bot sending high + 1.5..3k, the winner was a coin flip and two M4 bots
DNQ'd with an 80k must-win cap (their last shots were 1.8-2.9k). Fix:
* `Policy::final_floor` (new, api.hpp): the policy tells the runtime how far its last shot must reach;
  last shot = min(cap, max(high + J, floor));
* `final_frac_target` 0.5: floor = 0.5 x cap on stores we chose (bid-model targets, the selected 2nd store,
  the second-slot fallback); `final_frac_mustwin` 1.0: the whole cap under the never-DNQ guard;
* `snipe_attempts` 1 for the champion and M1-M3 + M4 snipe: an earlier lead blocks the final raise (the leader
  cannot raise) and only reveals interest; M4 war keeps 2 shots for comparison.

## 7. Branch matei: clone wars (UI sim 15:10, 4x, 18 of 20 seats our own variants)
15 mid-auction stores went unsold while every clone waited for the same top stores; the end became a
sealed-bid war (must-win floors 1.0 x cap paid 72-90k per store, two DNQs) and every champion kept ONE store.
Champion on `matei` (main unchanged; `workflow/candidates/champion_main.json` = main's champion for A/B):
* `opportunistic_cap` 200: a store nobody bids on (high 0) that selection would skip is taken for <= 200;
* `second_fallback_ratio` 1.5: stop waiting once remaining stores <= 1.5 x the free slots of all teams
  (plus `second_fallback_rounds` 8);
* lower floors: `final_frac_target` 0.2, `final_frac_mustwin` 0.5, each capped at `final_floor_cash_frac`
  0.25 of cash (keep money for stock).
UI preset "Champion A/B (matei vs main) · 20": 4 + 4 champions, 4 C++ baseline, 2 Python baseline,
3 zoo aggressive, 3 Go reference.
