// C++ port of bots/spicebot/strategy/baseline.py (BaselineStrategy) — M1.
// ADR-1: this is also the live C++ bot's strategy, so every decision must equal the Python
// champion's on the same observations (bots/tests/test_pol_baseline_parity.py replays engine
// games recorded with the "record" policy through the real Python strategy).
// Sim/live differences handled here: the sim states one cap per round (no sniper; the live
// runtime turns the cap into snipes), the contract cap is in TickObs from tick 0 (the Python
// probes it at PLAYING start), and every order is assumed accepted (as the Python does).
#pragma once
#include <cstdint>
#include <map>
#include <random>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include "estimate.hpp"
#include "spice/api.hpp"

namespace spice {

struct BaselineParams {
  // auction
  double value_haircut = 0.5;
  int64_t reserve_cash = 20000;
  int must_win_rounds_left = 3;
  double must_win_cap_frac = 0.6;
  // C++-only fix (default off = Python parity): in ZONE_PARALLEL count rounds left AFTER the open
  // batch, so the never-DNQ escalation also fires in the final batch
  bool must_win_batch_aware = false;
  // C++-only (default off): when the never-DNQ escalation is active in a ZONE_PARALLEL batch, bid on
  // EVERY open round instead of only the best `free slots` ones (all teams rank rounds alike and
  // collide on the same store; rounds close one by one and a team at its store limit is skipped)
  bool must_win_spread = false;
  // live sniper timing (used by the live runtime, not by the policy itself)
  double bid_increment_frac = 0.02;
  double snipe_min_margin_ms = 30.0, snipe_max_margin_ms = 400.0, snipe_safety_ms = 25.0;
  // last-second jump bid (live runtime, issue #10): final shot = min(cap, high + J), J ~ U[min, max]; 0 = off
  int snipe_jump_min = 0, snipe_jump_max = 0;
  double snipe_jump_headroom = 0.0;  // live runtime: J >= this x (cap - high), docs/results/jump-rule
  int snipe_attempts = 2;  // live runtime: shots per round in the final window (1 final snipe, 5 bidding war)
  // VB-12 live runtime timing (read by bot/runtime apply_sniper_params; the sim ignores them), all off by default
  bool snipe_probe = false;
  int snipe_probe_max_round = 2, snipe_probe_max_game = 40, snipe_lead_model = 0;
  double snipe_lead_z = 2.33, snipe_lead_z_mustwin = 3.09, snipe_lead_min_ms = 60, snipe_lead_max_ms = 400;
  double snipe_probe_window_frac = 0.7, snipe_probe_stop_ms = 3000, snipe_probe_block_ms = 1500;
  int snipe_probe_need = 8;
  bool snipe_insure_full = false;
  double snipe_insure_cap_frac = 0;
  bool snipe_clock_mid = false;
  double snipe_clock_mid_max_ms = 100;
  // pricing
  int price_discount = 0;
  // C++-only (default off = Python parity): in long games price below the myopic optimum. The
  // rating's relative-price term compounds over the horizon (sim, final-like field: 500 ticks,
  // discount 4 -> median x1.23 vs champion; 50 ticks: slightly worse) -> switch on by known horizon.
  int price_discount_long = -1;       // < 0 = same as price_discount
  int long_game_ticks = 300;          // plan_T() >= this -> price_discount_long
  int discount_off_last = 0;          // > 0: no price discount in the last N planned ticks (rating can't pay back)
  double price_discount_long_frac = 0; // > 0: long-game discount = round(frac x best price) instead of credits (LOOP4)
  // C++-only discount guards (MATEI item 3, default off). The discount buys rating through the zone
  // relative-price term; it pays only when the store has rating left to gain and rivals to gain it from.
  double disc_max_rating = 0;         // > 0: no discount while this store's rating >= this (near the ceiling)
  int disc_min_rivals = 0;
  // C++-only fill guard (default off): a rationing store (stock < willing at the best price) gains no
  // customers it can serve from a discount, and fulfilment below the target costs rating. With f > 0 the
  // discount shrinks until stock >= f x willing demand at the discounted price.
  double disc_fill_guard = 0;
  // C++-only "volume" levers (MATEI 2026-12-05, default off). Colleagues' games: the best teams reinvest every credit
  // in stock (cash ~8k at tick 10 vs our 28-42k), price under the zone average (rating +2..+7e-3/tick) and sell
  // more; we sized supply for the myopic price, rationed the short stock by raising the price (40-44) and lost
  // rating (-1..-4e-3/tick).
  //   supply_at_set_price: size supply for the price actually set (discount / guard included), not the myopic one
  //   rating_guard_*: a store whose rating fell over the last window ticks while it never ran out of stock is
  //     priced above its zones' average -> lower its price by step credits (up to max); rising again -> back off
  //   ration_cap_frac > 0: the stock-rationing price never exceeds (1 + frac) x the unconstrained optimum
  bool supply_at_set_price = false;
  int rating_guard_step = 0, rating_guard_max = 0, rating_guard_window = 5;
  double ration_cap_frac = 0;
  // C++-only RATING RACE pricing (X25, default 0 = off). Customers split by rating, and a store's rating
  // moves by fulfilment (reward / penalty around the 0.8 target) + 0.05 x (zone average - price) / average.
  // With rr_lambda > 0 the price maximises  profit(p) + rr_lambda x V x rating_delta(p),  where
  // V = value of one rating point = sum over our zones of d(customers)/d(rating) x profit per customer x
  // H (H = min(ticks left, rr_horizon)); d(customers)/d(rating) = pop x R_rivals / (r + R_rivals)^2 is 0
  // when we are alone in a zone (rating cannot win customers there) and V = 0 at the ceiling. The zone
  // average is taken as the myopic optimum (rivals price near it). Replaces the fixed discount.
  double rr_lambda = 0;
  int rr_horizon = 150;
  double rr_ceiling = 5.0;
  int rr_max_disc = 8;  // the rating-race price stays within rr_max_disc credits of the myopic optimum, above unit cost
  // X25 endgame run-down (default 0 = off): in the last eg_ticks planned ticks an unsold unit is valued at the
  // cheapest supplier price (what the final score counts), so the price clears the shelf instead of keeping it
  int eg_ticks = 0;
  // X25 aggressive term (default 0 = off, needs rr_lambda > 0): also value that our low price lowers the zone
  // average, which lowers every rival store rated against it (their customers come to us)
  double rr_push = 0;
  // C++-only store selection (MATEI bidding system, default off). Live rounds clear at a few credits
  // (last-second +1 races), so WHICH stores we pursue matters more than the bid level: want the store
  // on sale only if fewer than ceil(free slots x select_top_mult) not-yet-auctioned stores are worth more
  // to us (store_value). Never-DNQ guard (must_win_*) still overrides.
  double select_top_mult = 0;
  int select_min_owned = 0;
  // C++-only value-relative cap (default off): a wanted store's cap = spendable x min(1, V / V_best)^gamma,
  // V = rank value of the store on sale, V_best = the best not-yet-auctioned store (incl. this one). In the
  // ascending auction the cap is how far we climb: the best store left may take all the spendable cash, weaker
  // ones much less (UI game 4: average first stores for 13-16k, two-zone stores lost at ~2.5k). The never-DNQ
  // escalation still overrides.
  double cap_rel_gamma = 0;
  // never finish with one store while stores go unsold (UI sim 14:21: every selective champion kept ONE store):
  // with >= 1 store owned and <= second_fallback_rounds rounds left (incl. the open one), any store is wanted
  // (selection and bid-model targets no longer filter); 0 = off
  int second_fallback_rounds = 0;
  // dynamic version (UI sim 15:10: 15 mid stores went unsold while every clone waited for the same top stores):
  // also want any store once the not-yet-auctioned stores <= second_fallback_ratio x the free slots of ALL
  // teams (waiting is pointless when every remaining store will be contested); 0 = off
  double second_fallback_ratio = 0;
  // FIRST store: want it only if fewer than first_pick_top not-yet-auctioned stores have a higher customer
  // potential (sum over its zones of population / stores in the zone; two-zone stores rank high); in the last
  // first_pick_fallback_rounds rounds (and under the never-DNQ guard) any store. 0 = off. Colleagues' games
  // 2026-12-05: the score tracked the customer potential (300 customers -> 400-480k, ~97 -> 180-210k).
  int first_pick_top = 0;
  int first_pick_fallback_rounds = 10;
  // a store nobody is bidding on (high bid 0) that selection / the model would skip: still take it for
  // opportunistic_cap credits if a slot is free (it would otherwise go unsold); 0 = off
  int64_t opportunistic_cap = 0;
  // portfolio (docs/research/PLAN_STRATEGII_GA.md A, default off = unchanged): value-rank bands among the stores not yet
  // auctioned (1 = best) for the first ("premium") and second store; 0 = no band. Budget: the first store at most
  // premium_budget_share x spendable cash, the second at most secondary_price_cap x the starting cash. Fallbacks
  // (first-pick fallback rounds, never-DNQ, second-store fallback) still want any store.
  int premium_band_lo = 0, premium_band_hi = 0, secondary_band_lo = 0, secondary_band_hi = 0;
  double premium_budget_share = 0, secondary_price_cap = 0;
  // trial-log fixes (default off). cap_potential_mix w in [0, 1]: the relative cap uses
  // (1 - w) x V / V_best + w x P / P_best, P = customer potential (sum over zones of population / stores in the zone).
  // fallback_best_only k > 0: in the second-store fallback window want a store only if fewer than k remaining stores
  // are worth more (the fallback took the first store of the window while better ones came later, some unsold).
  double cap_potential_mix = 0;
  // band_rank_global: the portfolio bands rank a store on the whole map (lobby ranking) instead of among the stores
  // not yet auctioned. secondary_band_replaces_select: a second store inside its band is wanted even when the normal
  // selection (select_top_mult) would wait for better ones (take a top 5-10 store when it comes, at a smaller cap)
  bool band_rank_global = false, secondary_band_replaces_select = false;
  // second_store_reserve >= 0 (default -1 = reserve_cash): the auction reserve once we own a store. With a low
  // reserve_cash the first store can take the cash down to the reserve, leaving a cap of 0 for any second store
  // (VB-09: 173 of 174 one-store seats left stores go unsold after the first purchase without a single bid).
  int64_t second_store_reserve = -1;
  // must_win_dynamic f > 0 (default 0 = off): the never-DNQ escalation also starts when we own no store and the
  // stores left (this one included) are <= f x the teams with no store; it then also bypasses the first-pick and
  // band preferences (X's arms-race fields: VB-09 waited for its top-8 first pick with the copies and ended with zero)
  double must_win_dynamic = 0;
  // M4 pieces on the relative-cap path (default off): cap_budget_split = cap spendable x V / (V + V_next best still for
  // sale) with two free slots (all of it with one) instead of the (V / V_best)^gamma cap; reserve_stock_mult > 0 = the
  // auction reserve is mult x unit cost x (shelf of the store on sale + shelf of our other outpost) instead of reserve_cash
  bool cap_budget_split = false;
  double reserve_stock_mult = 0;
  // supplier_split_frac > 0: a contract takes at most this share of a supplier's capacity (spread over suppliers)
  double supplier_split_frac = 0;
  int fallback_best_only = 0;
  // C++-only BID MODELS (MATEI 2026-12-05, default 0 = off). Rivals are not modelled: the CAP is what WE think the
  // store is worth (rank_value = A1 value before the cash clamp, on the known horizon). The live auction is
  // ascending (re-bids allowed): the runtime climbs by increments up to the cap and its last shot bids
  // min(cap, high + J); the winner pays ~ the runner-up's cap. Reserve for all models:
  //   Res = stock_reserve_mult x unit cost x (shelf of the store on sale + shelf of our other store / target)
  //   B   = cash - Res   (full stock at tick 1 for BOTH outposts + 50 % by default)
  // bid_model 1 "uniform": first store as the champion (select_min_owned), then only stores among the top
  //   ceil(free slots x select_top_mult) remaining; cap = min(V, B / free slots)
  // bid_model 2 "global": the best store of the map (lobby ranking) with cap B, nothing before it; once it is
  //   closed (won or lost) anything: cap = min(V, B / free slots)
  // bid_model 3 "top2": the two best stores of the map: first one met gets cap B x V_a / (V_a + V_b), the second
  //   B; other stores only after both targets are closed (then min(V, B / free slots))
  // bid_model 4 "live top-3": D = rank_value / (1 + live_rival_lambda x R), R = pop-weighted number of DISTINCT
  //   rival teams with access to the store's zones (sold: one per rival team; not yet auctioned: q each),
  //   re-ranked every round; store on sale in the top live_top_k remaining by D -> cap as M3, else no bid
  // never-DNQ guard (must_win_rounds_left) forces cap B with no store and few rounds left;
  // second_fallback_rounds wants any store for the second slot at the end.
  // final-shot floor (live runtime: last shot = min(cap, max(high + J, floor))), floor = frac x cap:
  //   final_frac_mustwin: never-DNQ guard active (no store, few rounds left)  -> 1.0 = bid the whole cap
  //   final_frac_target : a store we chose (bid-model target, selected 2nd store, second-slot fallback)
  // 0 = off (plain jump). UI sim 14:55: two M4 bots DNQ'd with an 80k cap because their last shot was high + 2k.
  double final_frac_mustwin = 0, final_frac_target = 0;
  double final_floor_cash_frac = 0;
  // trial game 3 (2026-12-05): must-win / fallback floors were sent in full on stores nobody else bid on (Camel 37 525,
  // Drywell 13 000, sole bidder both times). true: the floor applies only when a rival bid is visible (high > 0);
  // otherwise the last shot is high + J. The cap (what we are willing to pay) is unchanged.
  bool floor_only_contested = false;
  // startup supply (trial game 3: the first store's 50-tick contract took 46 550 of 49 475 cash; the second store got
  // its first contract at tick 22 and 5 units/tick for dozens of ticks):
  //   startup_reserve: before ordering for a store, keep the uncovered startup need of the other stores
  //   startup_short_d > 0: while cash cannot fund long contracts for every store's uncovered need, cap new
  //     contracts at this many ticks (back to long contracts once it can)
  bool startup_reserve = false;
  int startup_short_d = 0;
  int startup_short_until = 0;      // > 0: short mode only before this tick (startup only)
  bool startup_short_always = false;  // diagnostic: short contracts whatever the cash  // > 0: the floor never exceeds this share of our cash (stock money)
  int bid_model = 0;
  double stock_reserve_mult = 1.5;
  int bid_model_minus = 0;  // optional: subtract this from every model cap
  double live_rival_lambda = 0.25;
  int live_top_k = 3;
  // C++-only RIVAL-AWARE AUCTION (X23, default off = champion). Rivals = other teams with a free slot (< max
  // stores), not flagged as failed payers (#7, rv_ignore_failed), and active (#8: seen leading/winning once
  // rv_active_after rounds have closed; 0 = everyone counts). Their balances come from the leaderboard (sim:
  // exact cash), their bidding level from the closing prices of the rounds they won (#5; ascending auction:
  // a close is the winner's last accepted bid).
  //  rv_shot  (#1/#5/#6): the LAST shot of a round is set from the rivals instead of high + random jump:
  //     no rival can follow (none left, or none has more than the visible high) -> high + 1 (#6);
  //     G = max rival min(balance, max bid) + 1 <= rv_guarantee_max -> G (guaranteed win, #1);
  //     else S = highest price a current rival paid (needs rv_obs_min rival wins) -> S x (1 + rv_margin) + 1
  //     if that is <= rv_max_shot (beat the field's style), otherwise -1 (the champion's jump).
  //  rv_wait  (#2): bidder slots (free slots of rivals that can pay) < stores left after this one ->
  //     late stores go uncontested: want only the top `free slots` remaining stores (select mult 1).
  //  rv_rerank (#3): selection ranks stores by rank_value / (1 + rv_lambda x distinct rival teams in the
  //     store's zones) x (1 - rv_overlap x population share of zones we already serve).
  bool rv_shot = false;
  int64_t rv_guarantee_max = 0;  // 0 = never pay a wallet-guaranteed price
  int64_t rv_max_shot = 5000;
  double rv_margin = 0.1;
  int rv_obs_min = 1;
  bool rv_ignore_failed = true;
  int rv_active_after = 0;
  bool rv_wait = false;
  bool rv_rerank = false;
  double rv_lambda = 0.25, rv_overlap = 0.5;
  // supply
  bool use_cancel_trick = true;
  int min_order_qty = 5;
  int64_t cash_buffer = 2000;
  int max_supplier_premium = 3;
  double stock_buffer_frac = 0.1;
  // online learning
  int explore_ticks = 6;
  double explore_delta_frac = 0.06;
  bool hold_price_until_stock = false;
  int reestimate_every = 5;
  bool est_warm = false;  // X17 speed: warm-started demand estimator (not decision-identical; default off)
  // C++-only (default off = Python parity): a store that sells out every tick never yields an uncensored
  // observation, so dpc stayed at the prior all game (~12% of final-shape games, demand underestimated ->
  // shelf rationed too cheaply). On: use the smallest dpc consistent with the sell-outs instead.
  bool est_censored_lb = false;
  bool learn = true;
  // priors (the hidden settings are unknown to players; same defaults as spicebot)
  int prior_playing_ticks = 50;
  int playing_ticks = 0;  // > 0 only if the organizers announce it
  double prior_dpc = pol::kDefaultDpc, prior_k = pol::kDefaultK;
  int prior_penalty_pct = pol::kDefaultPenaltyPct;
  // C++-only carry-over between competition rounds (default off): settings learned in the previous round,
  // applied from the first PLAYING tick so the auction valuation (prior_dpc/prior_k) is unchanged.
  double play_dpc = 0, play_k = 0;  // > 0: start PLAYING from these demand settings
  int play_penalty_pct = -1;        // >= 0: cancel penalty known from the start of PLAYING
  double max_contract_fraction = 0.1;
  // C++-only variants for the rival zoo (M2); the defaults keep the exact Python behaviour
  int max_stores_wanted = 0;      // > 0: stop bidding once this many stores are owned
  double fixed_price_frac = 0.0;  // > 0: always post max(1, floor(frac * R)); supply for that price
  // liquidity-trap rescue (C++ only, default off = Python parity): when cash binds, keep the long
  // contract and order fewer units (unit cost d/(d-1) x list) instead of shortening it to 2 ticks
  // (2 x list: break-even at best -> the team never rebuilds cash)
  bool cash_shrink_qty = false;
  // S2 (M3e, C++ only, default off): skip contracts whose cost per DELIVERED unit (offer x d/(d-1),
  // cancel-trick adjusted) exceeds the expected sale price x (1 - margin); < 0 = off
  double s2_min_margin = -1.0;
  // S2 endgame front-loading: when the longest contract placed now cannot reach the end, buy the
  // uncovered final ticks' sales now (stored on the shelf; leftovers keep the min list price)
  // instead of 2-3 tick contracts later (2x / 1.5x list per unit)
  bool s2_frontload = false;

  static BaselineParams from_json(const std::string& params_json);  // unknown keys -> throw
};

class BaselinePolicy : public Policy {
 public:
  explicit BaselinePolicy(BaselineParams p = {}) : p_(p) { reset(0, -1); }
  const char* name() const override { return "baseline"; }
  void reset(uint64_t seed, int team_index) override;
  int64_t bid_cap(const AuctionObs& obs) override;
  int64_t final_floor(const AuctionObs& obs) override;
  int64_t bid_shot(const AuctionObs& obs, int64_t cap) override;  // X23 rv_shot (-1 = off / the usual jump)
  void on_tick(const TickObs& obs, TickAction& out) override;

  // X23: what we can infer about the rivals at this auction round (tests + explain)
  struct RivalView {
    int threats = 0;          // rivals that can still bid (free slot, not failed, active, money above high)
    int bidder_slots = 0;     // their free slots
    int64_t max_wallet = 0;   // max over threats of min(balance, max bid)
    int64_t style_max = -1;   // highest first-price close won by a current threat (-1 = none observed)
    int rival_wins = 0;       // closes won by any rival so far
    int stores_left = 0;      // not yet auctioned, excluding the store on sale
  };
  RivalView rivals(const AuctionObs& o) const;
  void explain(std::vector<std::pair<std::string, double>>& out) const override;

  // --- learned / believed settings (tests + explain)
  double dpc() const { return dpc_; }
  double k() const { return k_; }
  int penalty_pct() const { return pen_; }
  bool penalty_known() const { return penalty_known_; }
  int plan_T() const { return horizon_.plan_T(); }
  const BaselineParams& params() const { return p_; }

 protected:
  // valuation helpers (exposed to subclasses: A1/P1/S1 variants reuse them)
  double avg_w(const MapSpec& m) const;
  int contract_cap() const;
  bool trick_enabled(int d) const;
  double unit_cost(const MapSpec& m) const;
  virtual double store_value(const AuctionObs& o, int store_index) const;  // A1/A2/A3 override
  // value used to RANK stores for select_top_mult: the store's worth before the cash / working-capital
  // clamp (clamped values tie at the cash limit and hide which store is better). Default = store_value.
  virtual double rank_value(const AuctionObs& o, int store_index) const { return store_value(o, store_index); }
  bool second_fallback(const AuctionObs& o) const;
  double customer_potential(int si) const;
  double min_list_price(const MapSpec& m) const;
  int64_t model_bid(const AuctionObs& o, int si) const;
  const std::vector<int>& lobby_ranking(const AuctionObs& o) const;  // stores by rank_value, best first

 public:  // M4 inputs (also used by tests / diagnostics)
  double live_rivals(const AuctionObs& o, int si) const;              // R: distinct rival teams per zone
  double live_desirability(const AuctionObs& o, int si) const;        // D = rank_value / (1 + lambda R)
  double rank_value_of(const AuctionObs& o, int si) const { return rank_value(o, si); }

 protected:
  int64_t single_cap(const AuctionObs& o, int store_index) const;
  int64_t auction_reserve(const AuctionObs& o) const;
  bool dnq_alarm(const AuctionObs& o) const;  // must_win_dynamic condition  // reserve_cash, or second_store_reserve once a store is owned
  double rv_rank(const AuctionObs& o, int si) const;  // X23 #3 (rank_value when rv_rerank is off)
  std::vector<char> rv_seen_;  // X23 #8: teams seen leading or winning

  struct LiveC {  // live contract as the Python sees it (end = submitted + duration)
    int64_t id;
    int supplier_id, store_id, qty, offered_price, duration, start_tick, end_tick;
    bool active;
  };
  struct Pending { int store_id, supplier_id, qty, last; };
  // ---- extension points (P2/P3 override pricing; defaults = the Python champion)
  struct PriceCtx {
    const TickObs* o;
    int si;                    // store index
    const StoreObs* so;
    const std::vector<int64_t>& customers;  // per zone, next shopping (exact)
    const std::vector<int64_t>& pools;      // customers x dpc
    int64_t stock_next;        // stock at the next shopping
    bool final_tick;
    double unit_value;         // value of an unsold unit (min supplier price on the final tick)
    double unit_cost;          // replacement cost per unit
    int ideal;                 // myopic unconstrained optimum
    double aw;                 // average listed supplier price
    int T;                     // planned game length
  };
  virtual int tick_price(const PriceCtx& c);                    // price for the next shopping
  virtual int supply_price(const PriceCtx& c, int price) const;  // price the supply target assumes
  double rating_value(const TickObs& o, int si, double rating) const;  // X25: d(customers)/d(rating)
  int rating_race_price(const PriceCtx& c) const;                     // X25: rr_lambda pricing
  double push_value(const TickObs& o, int si, double rating) const;    // X25: rr_push
  virtual void on_observe(const TickObs&) {}                    // after the learners, every tick
  bool trick_applies(const LiveC& c) const;
  int planned_last_delivery(const LiveC& c) const { return trick_applies(c) ? c.end_tick - 1 : c.end_tick; }
  std::vector<int64_t> my_customers(const TickObs& o, int store_index) const;
  int64_t willing(const std::vector<int64_t>& pools, int price, double aw) const;
  int choose_price(const std::vector<int64_t>& pools, int64_t stock, bool capped, double unit_value, double aw) const;
  int explore(int price);
  void learn_from_tick(const TickObs& o);
  void plan_supply(const TickObs& o, int store_index, int t, int64_t target, TickAction& out, int64_t reserved = 0,
                   int max_d = 0);
  int coverage(int store_id, int x) const;

  BaselineParams p_;
  int team_ = -1;
  // believed settings
  double dpc_, k_;
  int pen_;
  bool penalty_known_ = false;
  bool carried_ = false;  // play_* settings applied (first PLAYING tick)
  int cur_tick_ = 0;
  int cap_ = 0;  // contract cap from the obs (0 = unknown -> from the horizon belief)
  pol::HorizonBelief horizon_;
  // learning state
  bool has_est_ = false;
  pol::DemandEstimator est_{1.0, pol::kDefaultDpc, pol::kDefaultK};
  bool demand_confident_ = false;
  struct PendObs { int price; int64_t stock; std::vector<int64_t> customers; };
  std::vector<std::pair<int, PendObs>> pending_obs_;  // store id -> prediction, insertion order
  int pending_obs_tick_ = -1000;
  bool has_prev_rev_ = false;
  int64_t prev_revenue_ = 0;
  int explore_count_ = 0;
  // supply state
  std::map<int, int> supplier_premium_;
  struct GuardState { std::vector<double> ratings; std::vector<int> stocked; int offset = 0; };
  std::map<int, GuardState> guard_;  // per store id: rating-guard history and current price offset
  std::set<int64_t> cancelled_;
  std::vector<LiveC> live_;
  std::vector<Pending> pending_;
  int64_t cash_ = 0;  // balance as tracked during this tick (orders debit it)
  double sale_price_ = 0;  // expected sale price of the store being supplied (S2 margin filter)
  // map lookups (rebuilt when the map changes)
  void index_map(const MapSpec* m);
  const MapSpec* map_ = nullptr;
  uint64_t map_sig_ = 0;
  std::map<int, int> store_idx_, zone_pop_, zone_id_rank_;
  std::map<int, std::vector<int>> zone_members_;  // zone id -> store indices (store id order)
  bool disc_gate_ = true;
  mutable std::mt19937_64 bid_rng_{12345};
  mutable double vb_reserve_ = 0, vb_budget_ = 0, vb_share_ = 0, vb_bid_ = 0;
  mutable std::vector<int> lobby_rank_;
  mutable double floor_frac_ = 0;   // floor class of the last bid_cap decision (0 / target / must-win)
  mutable int floor_store_ = -1;
  mutable int64_t floor_cap_ = 0, floor_cash_ = 0;
  mutable int64_t start_cash_ = 0;  // cash at the first auction decision (= starting balance)
  mutable uint64_t lobby_rank_sig_ = 0;  // per-store discount guard result for the store being priced (on_tick)
  bool discount_allowed(const TickObs& o, int si, double rating) const;
  bool topology_complete_ = false;
  // explain
  double last_value_ = 0, last_cap_ = 0;
};

}  // namespace spice
