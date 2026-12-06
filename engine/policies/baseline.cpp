// C++ port of bots/spicebot/strategy/baseline.py — see baseline.hpp. Line-by-line mirror of the
// Python (same iteration orders and float expressions) so decisions are identical.
#include "baseline.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

#include "json.hpp"

namespace spice {
using namespace spice::pol;

namespace {
// Python floor division for possibly negative numerators
int64_t floordiv(int64_t a, int64_t b) {
  int64_t q = a / b;
  if ((a % b != 0) && ((a < 0) != (b < 0))) --q;
  return q;
}
constexpr int kHoldPrice = 1000000;
}  // namespace

BaselineParams BaselineParams::from_json(const std::string& params_json) {
  BaselineParams p;
  const auto j = nlohmann::json::parse(params_json.empty() ? "{}" : params_json);
  if (!j.is_object()) throw std::invalid_argument("baseline params must be a JSON object");
  for (auto it = j.begin(); it != j.end(); ++it) {
    const std::string& k = it.key();
    const auto& v = it.value();
    bool found = false;
    auto set = [&](const char* name, auto& field) {
      if (!found && k == name) {
        v.get_to(field);
        found = true;
      }
    };
    set("value_haircut", p.value_haircut);
    set("reserve_cash", p.reserve_cash);
    set("must_win_rounds_left", p.must_win_rounds_left);
    set("must_win_cap_frac", p.must_win_cap_frac);
    set("must_win_batch_aware", p.must_win_batch_aware);
    set("must_win_spread", p.must_win_spread);
    set("bid_increment_frac", p.bid_increment_frac);
    set("snipe_min_margin_ms", p.snipe_min_margin_ms);
    set("snipe_max_margin_ms", p.snipe_max_margin_ms);
    set("snipe_safety_ms", p.snipe_safety_ms);
    set("snipe_jump_min", p.snipe_jump_min);
    set("snipe_jump_max", p.snipe_jump_max);
    set("snipe_jump_headroom", p.snipe_jump_headroom);
    set("snipe_attempts", p.snipe_attempts);
    set("snipe_probe", p.snipe_probe);
    set("snipe_probe_max_round", p.snipe_probe_max_round);
    set("snipe_probe_max_game", p.snipe_probe_max_game);
    set("snipe_lead_model", p.snipe_lead_model);
    set("snipe_lead_z", p.snipe_lead_z);
    set("snipe_lead_z_mustwin", p.snipe_lead_z_mustwin);
    set("snipe_lead_min_ms", p.snipe_lead_min_ms);
    set("snipe_lead_max_ms", p.snipe_lead_max_ms);
    set("snipe_probe_window_frac", p.snipe_probe_window_frac);
    set("snipe_probe_stop_ms", p.snipe_probe_stop_ms);
    set("snipe_probe_block_ms", p.snipe_probe_block_ms);
    set("snipe_probe_need", p.snipe_probe_need);
    set("snipe_insure_full", p.snipe_insure_full);
    set("snipe_insure_cap_frac", p.snipe_insure_cap_frac);
    set("snipe_clock_mid", p.snipe_clock_mid);
    set("snipe_clock_mid_max_ms", p.snipe_clock_mid_max_ms);
    set("price_discount", p.price_discount);
    set("price_discount_long", p.price_discount_long);
    set("discount_off_last", p.discount_off_last);
    set("price_discount_long_frac", p.price_discount_long_frac);
    set("disc_max_rating", p.disc_max_rating);
    set("disc_min_rivals", p.disc_min_rivals);
    set("disc_fill_guard", p.disc_fill_guard);
    set("rv_shot", p.rv_shot);
    set("rv_guarantee_max", p.rv_guarantee_max);
    set("rv_max_shot", p.rv_max_shot);
    set("rv_margin", p.rv_margin);
    set("rv_obs_min", p.rv_obs_min);
    set("rv_ignore_failed", p.rv_ignore_failed);
    set("rv_active_after", p.rv_active_after);
    set("rv_wait", p.rv_wait);
    set("rv_rerank", p.rv_rerank);
    set("rv_lambda", p.rv_lambda);
    set("rv_overlap", p.rv_overlap);
    set("supply_at_set_price", p.supply_at_set_price);
    set("rating_guard_step", p.rating_guard_step);
    set("rating_guard_max", p.rating_guard_max);
    set("rating_guard_window", p.rating_guard_window);
    set("ration_cap_frac", p.ration_cap_frac);
    set("select_top_mult", p.select_top_mult);
    set("select_min_owned", p.select_min_owned);
    set("cap_rel_gamma", p.cap_rel_gamma);
    set("second_fallback_rounds", p.second_fallback_rounds);
    set("second_fallback_ratio", p.second_fallback_ratio);
    set("first_pick_top", p.first_pick_top);
    set("first_pick_fallback_rounds", p.first_pick_fallback_rounds);
    set("opportunistic_cap", p.opportunistic_cap);
    set("premium_band_lo", p.premium_band_lo);
    set("cap_potential_mix", p.cap_potential_mix);
    set("band_rank_global", p.band_rank_global);
    set("second_store_reserve", p.second_store_reserve);
    set("must_win_dynamic", p.must_win_dynamic);
    set("cap_budget_split", p.cap_budget_split);
    set("supplier_split_frac", p.supplier_split_frac);
    set("reserve_stock_mult", p.reserve_stock_mult);
    set("secondary_band_replaces_select", p.secondary_band_replaces_select);
    set("fallback_best_only", p.fallback_best_only);
    set("premium_band_hi", p.premium_band_hi);
    set("secondary_band_lo", p.secondary_band_lo);
    set("secondary_band_hi", p.secondary_band_hi);
    set("premium_budget_share", p.premium_budget_share);
    set("secondary_price_cap", p.secondary_price_cap);
    set("final_frac_mustwin", p.final_frac_mustwin);
    set("final_frac_target", p.final_frac_target);
    set("final_floor_cash_frac", p.final_floor_cash_frac);
    set("floor_only_contested", p.floor_only_contested);
    set("startup_reserve", p.startup_reserve);
    set("startup_short_d", p.startup_short_d);
    set("startup_short_until", p.startup_short_until);
    set("startup_short_always", p.startup_short_always);
    set("bid_model", p.bid_model);
    set("stock_reserve_mult", p.stock_reserve_mult);
    set("bid_model_minus", p.bid_model_minus);
    set("live_rival_lambda", p.live_rival_lambda);
    set("live_top_k", p.live_top_k);
    set("long_game_ticks", p.long_game_ticks);
    set("use_cancel_trick", p.use_cancel_trick);
    set("min_order_qty", p.min_order_qty);
    set("cash_buffer", p.cash_buffer);
    set("max_supplier_premium", p.max_supplier_premium);
    set("stock_buffer_frac", p.stock_buffer_frac);
    set("explore_ticks", p.explore_ticks);
    set("explore_delta_frac", p.explore_delta_frac);
    set("hold_price_until_stock", p.hold_price_until_stock);
    set("reestimate_every", p.reestimate_every);
    set("est_warm", p.est_warm);
    set("est_censored_lb", p.est_censored_lb);
    set("learn", p.learn);
    set("prior_playing_ticks", p.prior_playing_ticks);
    set("playing_ticks", p.playing_ticks);
    set("prior_dpc", p.prior_dpc);
    set("prior_k", p.prior_k);
    set("prior_penalty_pct", p.prior_penalty_pct);
    set("play_dpc", p.play_dpc);
    set("play_k", p.play_k);
    set("play_penalty_pct", p.play_penalty_pct);
    set("max_contract_fraction", p.max_contract_fraction);
    set("max_stores_wanted", p.max_stores_wanted);
    set("fixed_price_frac", p.fixed_price_frac);
    set("cash_shrink_qty", p.cash_shrink_qty);
    set("s2_min_margin", p.s2_min_margin);
    set("s2_frontload", p.s2_frontload);
    set("rr_lambda", p.rr_lambda);
    set("rr_horizon", p.rr_horizon);
    set("rr_ceiling", p.rr_ceiling);
    set("rr_max_disc", p.rr_max_disc);
    set("eg_ticks", p.eg_ticks);
    set("rr_push", p.rr_push);
    if (!found) throw std::invalid_argument("unknown baseline param: " + k);
  }
  return p;
}

void BaselinePolicy::reset(uint64_t seed, int team_index) {
  team_ = team_index;
  start_cash_ = 0;
  rv_seen_.clear();
  bid_rng_.seed(seed * 0x9E3779B97F4A7C15ULL + static_cast<uint64_t>(team_index) * 7919 + 17);
  dpc_ = p_.prior_dpc;
  k_ = p_.prior_k;
  pen_ = p_.prior_penalty_pct;
  penalty_known_ = false;
  carried_ = false;
  cap_ = 0;
  horizon_ = pol::HorizonBelief{};
  horizon_.prior = p_.prior_playing_ticks;
  horizon_.exact = p_.playing_ticks;
  horizon_.fraction = p_.max_contract_fraction;
  has_est_ = false;
  demand_confident_ = false;
  pending_obs_.clear();
  pending_obs_tick_ = -1000;
  has_prev_rev_ = false;
  prev_revenue_ = 0;
  explore_count_ = 0;
  supplier_premium_.clear();
  cancelled_.clear();
  live_.clear();
  pending_.clear();
  cash_ = 0;
  map_ = nullptr;
}

// Content hash: the live runtime rebuilds the SAME MapSpec object in place as store -> zone
// membership arrives (auction events, zone-stats), so the pointer alone is not a valid cache key.
static uint64_t map_signature(const MapSpec* m) {
  uint64_t h = 1469598103934665603ULL;
  auto mix = [&h](uint64_t v) { h = (h ^ v) * 1099511628211ULL; };
  mix(m->zones.size());
  for (const auto& z : m->zones) {
    mix(static_cast<uint64_t>(z.id));
    mix(static_cast<uint64_t>(z.population));
  }
  mix(m->stores.size());
  for (const auto& s : m->stores) {
    mix(static_cast<uint64_t>(s.id));
    mix(static_cast<uint64_t>(s.shelf_capacity));
    mix(s.zones.size());
    for (int z : s.zones) mix(static_cast<uint64_t>(z));
  }
  return h;
}

void BaselinePolicy::index_map(const MapSpec* m) {
  const uint64_t sig = m ? map_signature(m) : 0;
  if (m == map_ && sig == map_sig_) return;
  map_ = m;
  map_sig_ = sig;
  store_idx_.clear();
  zone_pop_.clear();
  zone_id_rank_.clear();
  zone_members_.clear();
  if (!m) return;
  for (size_t i = 0; i < m->zones.size(); ++i) zone_pop_[m->zones[i].id] = m->zones[i].population;
  std::vector<std::pair<int, int>> by_id;  // (store id, index)
  for (size_t i = 0; i < m->stores.size(); ++i) {
    store_idx_[m->stores[i].id] = static_cast<int>(i);
    by_id.push_back({m->stores[i].id, static_cast<int>(i)});
  }
  std::sort(by_id.begin(), by_id.end());
  for (auto [sid, i] : by_id)
    for (int z : m->stores[i].zones) zone_members_[z].push_back(i);
  topology_complete_ = !m->stores.empty();
  for (const auto& s : m->stores)
    if (s.zones.empty()) topology_complete_ = false;
}

// ------------------------------------------------------------------ helpers
double BaselinePolicy::avg_w(const MapSpec& m) const {
  // == average_wholesale(prices) without the per-call vector (exact int sum, then one division)
  if (m.suppliers.empty()) return 0.0;
  int64_t s = 0;
  for (const auto& sp : m.suppliers) s += sp.price;
  return static_cast<double>(s) / static_cast<double>(m.suppliers.size());
}

int BaselinePolicy::contract_cap() const {
  return cap_ > 0 ? cap_ : max_contract_duration(horizon_.plan_T(), p_.max_contract_fraction);
}

bool BaselinePolicy::trick_enabled(int d) const {
  if (d == 0) d = contract_cap();
  if (!p_.use_cancel_trick || d < 3) return false;
  const double keep = 1 - pen_ / 100.0;
  return 2 * keep > static_cast<double>(d) / (d - 1);
}

double BaselinePolicy::unit_cost(const MapSpec& m) const {
  if (m.suppliers.empty()) return 0.0;
  int mn = m.suppliers[0].price;
  for (const auto& s : m.suppliers) mn = std::min(mn, s.price);
  const int d = contract_cap();
  const double mult = trick_enabled(d) ? unit_cost_multiplier(d, d - 2, pen_)
                      : d >= 2         ? unit_cost_multiplier(d, -1, pen_)
                                       : 2.0;
  return mn * mult;
}

// ------------------------------------------------------------------ AUCTION
double BaselinePolicy::store_value(const AuctionObs& o, int si) const {
  const MapSpec& m = *o.map;
  const double R = reservation_price(avg_w(m), k_);
  const double c = unit_cost(m);
  if (R <= c) return 0.0;
  // expected_pool (spicebot: max-demand units/tick before price elasticity)
  const StoreSpec& st = m.stores[si];
  const int n_stores = std::max<int>(1, static_cast<int>(m.stores.size()));
  const int n_teams = std::max(1, o.n_teams ? o.n_teams : 8);
  const double own_ratio = std::min(1.0, static_cast<double>(n_teams * o.max_stores_per_team) / n_stores);
  double pool = 0.0;
  if (st.zones.empty()) {
    int64_t total_pop = 0;
    for (const auto& z : m.zones) total_pop += z.population;
    pool = static_cast<double>(total_pop) / n_stores / own_ratio * dpc_;
  } else {
    double avg_per_zone = 0.0;  // 0 = Python None
    if (!topology_complete_) {
      int64_t links = 0;
      for (const auto& s : m.stores) links += static_cast<int64_t>(s.zones.size());
      avg_per_zone = std::max(1.0, static_cast<double>(links) / std::max<size_t>(1, m.zones.size()));
    }
    for (int zid : st.zones) {
      auto zp = zone_pop_.find(zid);
      if (zp == zone_pop_.end()) continue;
      auto zm = zone_members_.find(zid);
      const bool has_members = zm != zone_members_.end() && !zm->second.empty();
      const double members = topology_complete_ && has_members ? static_cast<double>(zm->second.size())
                             : avg_per_zone != 0.0           ? avg_per_zone
                                                             : 3.0;
      const double owned_est = std::max(1.0, members * own_ratio);
      pool += zp->second / owned_est;
    }
    pool = pool * dpc_;
  }
  const int shelf = st.shelf_capacity;
  double units = pool * (R - c) / (2 * R);
  double price = (R + c) / 2;
  if (units > shelf) {
    units = shelf;
    price = R * (1 - shelf / pool);
  }
  const double per_tick = std::max(0.0, (price - c) * units);
  return per_tick * std::max(0, horizon_.plan_T() - 2) * p_.value_haircut;
}

bool BaselinePolicy::dnq_alarm(const AuctionObs& o) const {
  // must_win_dynamic f > 0: no store yet and the stores still to be auctioned (this one included) are <= f x the teams
  // that have none (they all want one now: waiting for a preferred store risks ending with zero)
  if (p_.must_win_dynamic <= 0 || o.owned > 0 || o.closed_winner.empty()) return false;
  const int nt = std::max(1, o.n_teams);
  std::vector<int> owned_by(nt, 0);
  int remaining = 0;
  for (int w : o.closed_winner) {
    if (w >= 0 && w < nt) ++owned_by[w];
    if (w == -2) ++remaining;
  }
  int zero_teams = 0;
  for (int c : owned_by) zero_teams += c == 0;
  return remaining <= p_.must_win_dynamic * zero_teams;
}

int64_t BaselinePolicy::auction_reserve(const AuctionObs& o) const {
  if (p_.reserve_stock_mult > 0 && o.map && o.store_index >= 0 && o.store_index < static_cast<int>(o.map->stores.size())) {
    // M4's reserve (default off): stock_mult x unit cost x (shelf of the store on sale + shelf of our other outpost:
    // the one we own, else the best other store still for sale)
    const MapSpec& m = *o.map;
    const int si = o.store_index;
    int other = -1;
    for (int j = 0; j < static_cast<int>(o.closed_winner.size()); ++j)
      if (j != si && o.closed_winner[j] == o.my_team) other = j;
    if (other < 0) {  // best other store still for sale by customer potential (no valuation call: store_value uses this)
      double best = -1;
      for (int j = 0; j < static_cast<int>(o.closed_winner.size()); ++j)
        if (j != si && o.closed_winner[j] == -2 && customer_potential(j) > best) { best = customer_potential(j); other = j; }
    }
    const double shelf = std::max(0, m.stores[si].shelf_capacity) + (other >= 0 ? std::max(0, m.stores[other].shelf_capacity) : 0);
    return static_cast<int64_t>(p_.reserve_stock_mult * unit_cost(m) * shelf);
  }
  return (o.owned >= 1 && p_.second_store_reserve >= 0) ? p_.second_store_reserve : p_.reserve_cash;
}

int64_t BaselinePolicy::single_cap(const AuctionObs& o, int si) const {
  floor_frac_ = 0;
  if (o.owned >= o.max_stores_per_team) return 0;
  if (p_.max_stores_wanted > 0 && o.owned >= p_.max_stores_wanted) return 0;
  if (p_.bid_model > 0) return model_bid(o, si);
  double value = store_value(o, si);
  const double raw_value = value;
  if (p_.first_pick_top > 0 && o.owned == 0 && value > 0 && o.rounds_left + 1 > p_.first_pick_fallback_rounds &&
      o.rounds_left + 1 > p_.must_win_rounds_left && !dnq_alarm(o) && !o.closed_winner.empty()) {
    const double mine = customer_potential(si);
    int better = 0;
    for (int j = 0; j < static_cast<int>(o.closed_winner.size()) && better < p_.first_pick_top; ++j)
      if (j != si && o.closed_winner[j] == -2) {
        const double pj = customer_potential(j);
        if (pj > mine || (pj == mine && j < si)) ++better;
      }
    if (better >= p_.first_pick_top) value = 0;
  }
  // portfolio bands (PLAN_STRATEGII_GA A, default off): the first / second store only if its value rank among the
  // not-yet-auctioned stores (1 = best, ties by index) is inside [lo, hi]; any store in the first-pick fallback rounds,
  // under the never-DNQ guard and in the second-store fallback
  bool band_take = false;  // the second store qualified through its band: skip the normal selection
  if (o.owned < 2 && value > 0 && !o.closed_winner.empty()) {
    const bool first = o.owned == 0;
    const int lo = first ? p_.premium_band_lo : p_.secondary_band_lo, hi = first ? p_.premium_band_hi : p_.secondary_band_hi;
    const bool fallback = first ? (o.rounds_left + 1 <= p_.first_pick_fallback_rounds ||
                                   o.rounds_left + 1 <= p_.must_win_rounds_left || dnq_alarm(o))
                                : second_fallback(o);
    if (hi > 0 && !fallback) {
      int rank;
      if (p_.band_rank_global) {  // rank on the whole map (lobby view, fixed for the game), 1 = best
        const std::vector<int>& lr = lobby_ranking(o);
        rank = static_cast<int>(std::find(lr.begin(), lr.end(), si) - lr.begin()) + 1;
      } else {                    // rank among the stores not yet auctioned
        const double mine = rank_value(o, si);
        int better = 0;
        for (int j = 0; j < static_cast<int>(o.closed_winner.size()); ++j)
          if (j != si && o.closed_winner[j] == -2) {
            const double vj = rank_value(o, j);
            if (vj > mine || (vj == mine && j < si)) ++better;
          }
        rank = better + 1;
      }
      store_value(o, si);  // restore the explain fields
      if (rank < std::max(1, lo) || rank > hi) value = 0;
      else if (!first && p_.secondary_band_replaces_select) band_take = true;
    }
  }
  if (start_cash_ == 0 && o.owned == 0) start_cash_ = o.cash;  // the first auction's cash = the starting balance
  const double spendable = static_cast<double>(o.cash - auction_reserve(o));
  if (p_.select_top_mult > 0 && value > 0 && !band_take && o.owned >= p_.select_min_owned && !second_fallback(o) &&
      !o.closed_winner.empty()) {
    const int slots = p_.max_stores_wanted > 0 ? std::min(p_.max_stores_wanted, o.max_stores_per_team)
                                              : o.max_stores_per_team;
    double mult = p_.select_top_mult;
    if (p_.rv_wait) {  // X23 #2: more stores left than rival bidder slots -> the late ones go uncontested
      const RivalView rv = rivals(o);
      if (rv.stores_left >= rv.bidder_slots + std::max(0, slots - o.owned)) mult = std::min(mult, 1.0);
    }
    const int want = static_cast<int>(std::ceil(std::max(0, slots - o.owned) * mult));
    int better = 0;
    const int ns = static_cast<int>(o.map->stores.size());
    const double mine = rv_rank(o, si);
    for (int j = 0; j < ns && better < want; ++j) {
      if (j == si || j >= static_cast<int>(o.closed_winner.size()) || o.closed_winner[j] != -2) continue;
      if (rv_rank(o, j) > mine) ++better;
    }
    store_value(o, si);  // restore the explain fields (A1 keeps the last valuation)
    if (better >= want) value = 0;
    else floor_frac_ = p_.final_frac_target;  // a store we chose for this slot
  }
  if (p_.cap_rel_gamma > 0 && value > 0 && spendable > 0 && !o.closed_winner.empty()) {
    const double mine = rank_value(o, si);
    double best = mine;
    for (int j = 0; j < static_cast<int>(o.map->stores.size()); ++j)
      if (j != si && j < static_cast<int>(o.closed_winner.size()) && o.closed_winner[j] == -2)
        best = std::max(best, rank_value(o, j));
    store_value(o, si);  // restore the explain fields
    double ratio = (mine > 0 && best > 0) ? std::min(1.0, mine / best) : 0.0;
    if (p_.cap_potential_mix > 0) {  // blend in the customer-potential ratio (trial logs: revenue tracks it, Spearman ~0.8)
      const double pm = customer_potential(si);
      double pb = pm;
      for (int j = 0; j < static_cast<int>(o.map->stores.size()); ++j)
        if (j != si && j < static_cast<int>(o.closed_winner.size()) && o.closed_winner[j] == -2)
          pb = std::max(pb, customer_potential(j));
      const double pr = pb > 0 ? std::min(1.0, pm / pb) : 0.0;
      const double w = std::min(1.0, p_.cap_potential_mix);
      ratio = (1 - w) * ratio + w * pr;
    }
    if (p_.cap_budget_split) {  // M4's cap (default off): split the budget with the best other store still for sale
      const int slots = p_.max_stores_wanted > 0 ? std::min(p_.max_stores_wanted, o.max_stores_per_team) : o.max_stores_per_team;
      double next = 0;
      for (int j = 0; j < static_cast<int>(o.map->stores.size()); ++j)
        if (j != si && j < static_cast<int>(o.closed_winner.size()) && o.closed_winner[j] == -2)
          next = std::max(next, rank_value(o, j));
      store_value(o, si);
      value = (slots - o.owned >= 2 && mine + next > 0) ? spendable * mine / (mine + next) : spendable;
    } else if (ratio > 0) {
      value = spendable * std::pow(ratio, p_.cap_rel_gamma);
    }
  }
  // second-store fallback, best-only (default off): in the fallback window want a store only if fewer than
  // fallback_best_only not-yet-auctioned stores are worth more (the last round always qualifies)
  if (p_.fallback_best_only > 0 && value > 0 && o.owned >= 1 && second_fallback(o) && !o.closed_winner.empty()) {
    const double mine = rank_value(o, si);
    int better = 0;
    for (int j = 0; j < static_cast<int>(o.closed_winner.size()); ++j)
      if (j != si && o.closed_winner[j] == -2 && rank_value(o, j) > mine) ++better;
    store_value(o, si);
    if (better >= p_.fallback_best_only) value = 0;
  }
  if (second_fallback(o) && value > 0) floor_frac_ = p_.final_frac_target;
  if (value <= 0 && raw_value > 0 && p_.opportunistic_cap > 0 && o.high_bid == 0)  // uncontested: take it cheap
    return std::max<int64_t>(0, std::min<int64_t>(p_.opportunistic_cap, static_cast<int64_t>(spendable)));
  double cap = std::min(value, spendable);
  // portfolio budget (PLAN A, default off): the first store takes at most premium_budget_share of the spendable cash,
  // the second at most secondary_price_cap x the starting cash (the never-DNQ raise below still applies)
  if (o.owned == 0 && p_.premium_budget_share > 0) cap = std::min(cap, p_.premium_budget_share * spendable);
  if (o.owned == 1 && p_.secondary_price_cap > 0 && start_cash_ > 0)
    cap = std::min(cap, p_.secondary_price_cap * static_cast<double>(start_cash_));
  int rounds_left = o.rounds_left + 1;  // spicebot counts the open round too
  if (p_.must_win_batch_aware && o.open_rounds.size() > 1)  // rounds after this batch, + this one
    rounds_left = std::max(1, o.rounds_left + 2 - static_cast<int>(o.open_rounds.size()));
  if (o.owned == 0 && (rounds_left <= p_.must_win_rounds_left || dnq_alarm(o))) {
    cap = std::max(cap, spendable * p_.must_win_cap_frac);
    floor_frac_ = p_.final_frac_mustwin;
  }
  return static_cast<int64_t>(std::max(0.0, cap));
}

const std::vector<int>& BaselinePolicy::lobby_ranking(const AuctionObs& o) const {
  const uint64_t sig = map_signature(o.map);
  if (lobby_rank_sig_ != sig || lobby_rank_.size() != o.map->stores.size()) {
    // every store valued as if all were still for sale (the lobby view), so the ranking is fixed for the game
    AuctionObs lob = o;
    lob.closed_winner.assign(o.map->stores.size(), -2);
    lob.owned = 0;
    std::vector<std::pair<double, int>> v;
    for (int j = 0; j < static_cast<int>(o.map->stores.size()); ++j) v.push_back({rank_value(lob, j), j});
    std::stable_sort(v.begin(), v.end(), [](const auto& a, const auto& b) { return a.first > b.first; });
    lobby_rank_.clear();
    for (auto& [val, j] : v) lobby_rank_.push_back(j);
    lobby_rank_sig_ = sig;
  }
  return lobby_rank_;
}

double BaselinePolicy::live_rivals(const AuctionObs& o, int si) const {
  const MapSpec& m = *o.map;
  const int ns = static_cast<int>(m.stores.size());
  // scarcity q = remaining team slots / remaining stores (as A1): expected owners of not-yet-auctioned stores
  std::vector<int> owned_by(std::max(1, o.n_teams), 0);
  int remaining = 0;
  for (int j = 0; j < ns && j < static_cast<int>(o.closed_winner.size()); ++j) {
    const int w = o.closed_winner[j];
    if (w >= 0 && w < static_cast<int>(owned_by.size())) ++owned_by[w];
    if (w == -2) ++remaining;
  }
  int slots = 0;
  for (int c : owned_by) slots += std::max(0, o.max_stores_per_team - c);
  const double q = remaining > 0 ? std::min(1.0, static_cast<double>(slots) / remaining) : 1.0;
  double pop_sum = 0, weighted = 0;
  for (int zid : m.stores[si].zones) {
    auto zp = zone_pop_.find(zid);
    auto zm = zone_members_.find(zid);
    if (zp == zone_pop_.end() || zm == zone_members_.end()) continue;
    std::set<int> teams;
    double pending = 0;
    for (int j : zm->second) {
      if (j == si || j >= static_cast<int>(o.closed_winner.size())) continue;
      const int w = o.closed_winner[j];
      if (w >= 0 && w != o.my_team) teams.insert(w);
      else if (w == -2) pending += q;
    }
    const double pop = static_cast<double>(zp->second);
    pop_sum += pop;
    weighted += pop * (static_cast<double>(teams.size()) + pending);
  }
  return pop_sum > 0 ? weighted / pop_sum : 0.0;
}

double BaselinePolicy::live_desirability(const AuctionObs& o, int si) const {
  return rank_value(o, si) / (1.0 + p_.live_rival_lambda * live_rivals(o, si));
}

int64_t BaselinePolicy::model_bid(const AuctionObs& o, int si) const {
  const MapSpec& m = *o.map;
  const int ns = static_cast<int>(m.stores.size());
  const int slots = p_.max_stores_wanted > 0 ? std::min(p_.max_stores_wanted, o.max_stores_per_team)
                                            : o.max_stores_per_team;
  const int free = std::max(1, slots - o.owned);
  auto open = [&](int j) { return j >= 0 && j < static_cast<int>(o.closed_winner.size()) && o.closed_winner[j] == -2; };
  const std::vector<int>& rank = lobby_ranking(o);
  const double V = rank_value(o, si);
  // the other outpost for the reserve: the store we own, else the model's other target / best open store
  int other = -1;
  for (int j = 0; j < ns && j < static_cast<int>(o.closed_winner.size()); ++j)
    if (o.closed_winner[j] == o.my_team && j != si) other = j;
  int a = rank.size() > 0 ? rank[0] : -1, b = rank.size() > 1 ? rank[1] : -1;  // lobby top 2
  if (other < 0) {
    if (p_.bid_model == 3 && (si == a || si == b)) other = si == a ? b : a;
    if (other < 0)
      for (int j : rank)
        if (j != si && open(j)) { other = j; break; }
  }
  const double shelf = static_cast<double>(std::max(0, m.stores[si].shelf_capacity)) +
                       (other >= 0 ? static_cast<double>(std::max(0, m.stores[other].shelf_capacity)) : 0.0);
  const double reserve = p_.stock_reserve_mult * unit_cost(m) * shelf;
  const double B = static_cast<double>(o.cash) - reserve;
  store_value(o, si);  // explain fields of the store on sale
  vb_reserve_ = reserve;
  vb_budget_ = B;
  floor_frac_ = 0;
  if (B < 1) return 0;
  const bool must_win = o.owned == 0 && (o.rounds_left + 1 <= p_.must_win_rounds_left || dnq_alarm(o));
  double bid = 0;
  if (must_win) {
    bid = B;
  } else if (second_fallback(o)) {  // second slot, last rounds: any store at the usual cap
    bid = std::min(V, B / free);
  } else if (p_.bid_model == 1 && o.owned < p_.select_min_owned) {  // first store as the champion: never DNQ
    bid = std::min(V, B / free);
  } else if (p_.bid_model == 1) {  // uniform: top remaining stores only, equal budget per free slot
    const int want = static_cast<int>(std::ceil(free * std::max(1.0, p_.select_top_mult)));
    int better = 0;  // ties broken by the lobby ranking (identical stores must not all qualify)
    const int my_pos = static_cast<int>(std::find(rank.begin(), rank.end(), si) - rank.begin());
    for (int p = 0; p < static_cast<int>(rank.size()); ++p) {
      const int j = rank[p];
      if (j == si || !open(j)) continue;
      const double vj = rank_value(o, j);
      if ((vj > V || (vj == V && p < my_pos)) && ++better >= want) break;
    }
    rank_value(o, si);
    store_value(o, si);
    bid = better < want ? std::min(V, B / free) : 0;
  } else if (p_.bid_model == 2) {  // global optimum at almost any cost, then anything
    if (si == a) bid = B;
    else if (!open(a)) bid = std::min(V, B / free);
  } else if (p_.bid_model == 4) {  // live top-k by desirability, M3-style cap
    const double D = live_desirability(o, si);
    std::vector<std::pair<double, int>> rest;  // (D, store) of the other remaining stores
    for (int j = 0; j < ns; ++j)
      if (j != si && open(j)) rest.push_back({live_desirability(o, j), j});
    std::sort(rest.begin(), rest.end(), [](const auto& x, const auto& y) { return x.first > y.first; });
    const int my_pos = static_cast<int>(std::find(rank.begin(), rank.end(), si) - rank.begin());
    int better = 0;
    for (auto& [dj, j] : rest) {
      const int pj = static_cast<int>(std::find(rank.begin(), rank.end(), j) - rank.begin());
      if (dj > D || (dj == D && pj < my_pos)) ++better;  // ties by the lobby ranking
    }
    store_value(o, si);
    if (better < std::max(1, p_.live_top_k)) {
      const double Dn = rest.empty() ? 0.0 : std::max(0.0, rest.front().first);
      bid = (free >= 2 && D + Dn > 0) ? B * std::max(0.0, D) / (std::max(0.0, D) + Dn) : B;
    }
  } else if (p_.bid_model == 3) {  // top 2
    if (si == a || si == b) {
      const int t2 = si == a ? b : a;
      if (open(t2) && o.owned == 0) {
        const double Va = rank_value(o, si), Vb = rank_value(o, t2);
        rank_value(o, si);
        store_value(o, si);
        bid = (Va + Vb > 0) ? B * Va / (Va + Vb) : B / 2;
      } else {
        bid = B;
      }
    } else if (!open(a) && !open(b)) {
      bid = std::min(V, B / free);
    }
  }
  bid -= p_.bid_model_minus;
  if (bid < 1 && V > 0 && p_.opportunistic_cap > 0 && o.high_bid == 0) {  // uncontested store: take it cheap
    vb_bid_ = static_cast<double>(std::min<int64_t>(p_.opportunistic_cap, static_cast<int64_t>(B)));
    return vb_bid_ >= 1 ? static_cast<int64_t>(vb_bid_) : 0;
  }
  if (bid >= 1) floor_frac_ = must_win ? p_.final_frac_mustwin : p_.final_frac_target;  // every model bid is a choice
  vb_share_ = B > 0 ? bid / B : 0;
  vb_bid_ = bid;
  return bid >= 1 ? static_cast<int64_t>(bid) : 0;
}

double BaselinePolicy::min_list_price(const MapSpec& m) const {
  if (m.suppliers.empty()) return 0;
  int mn = m.suppliers[0].price;
  for (const auto& sp : m.suppliers) mn = std::min(mn, sp.price);
  return mn;
}

double BaselinePolicy::customer_potential(int si) const {
  double s = 0;
  if (!map_ || si < 0 || si >= static_cast<int>(map_->stores.size())) return 0;
  for (int zid : map_->stores[si].zones) {
    auto zp = zone_pop_.find(zid);
    auto zm = zone_members_.find(zid);
    if (zp == zone_pop_.end()) continue;
    const size_t n = zm == zone_members_.end() ? 1 : std::max<size_t>(1, zm->second.size());
    s += static_cast<double>(zp->second) / static_cast<double>(n);
  }
  return s;
}

bool BaselinePolicy::second_fallback(const AuctionObs& o) const {
  if ((p_.second_fallback_rounds <= 0 && p_.second_fallback_ratio <= 0) || o.owned < 1) return false;
  const int slots = p_.max_stores_wanted > 0 ? std::min(p_.max_stores_wanted, o.max_stores_per_team)
                                            : o.max_stores_per_team;
  if (o.owned >= slots) return false;
  if (o.rounds_left + 1 <= p_.second_fallback_rounds) return true;
  if (p_.second_fallback_ratio > 0) {
    std::vector<int> owned_by(std::max(1, o.n_teams), 0);
    int remaining = 0;
    for (int w : o.closed_winner) {
      if (w >= 0 && w < static_cast<int>(owned_by.size())) ++owned_by[w];
      if (w == -2) ++remaining;
    }
    int free_all = 0;
    for (int c : owned_by) free_all += std::max(0, o.max_stores_per_team - c);
    if (remaining <= p_.second_fallback_ratio * free_all) return true;
  }
  return false;
}

// ------------------------------------------------------------------ X23 rival-aware auction
BaselinePolicy::RivalView BaselinePolicy::rivals(const AuctionObs& o) const {
  RivalView v;
  const int nt = std::max(o.n_teams, static_cast<int>(o.team_balance.size()));
  const int ns = static_cast<int>(o.closed_winner.size());
  std::vector<int> owned(std::max(0, nt), 0);
  std::vector<int64_t> paid(std::max(0, nt), 0), style(std::max(0, nt), -1);
  int closed = 0;
  for (int j = 0; j < ns; ++j) {
    const int w = o.closed_winner[j];
    if (w == -2) {
      if (j != o.store_index) ++v.stores_left;
      continue;
    }
    ++closed;
    if (w < 0 || w >= nt) continue;
    ++owned[w];
    const int64_t pr = j < static_cast<int>(o.closed_price.size()) ? o.closed_price[j] : 0;
    paid[w] += pr;
    if (w != o.my_team) {
      ++v.rival_wins;
      style[w] = std::max(style[w], pr);
    }
  }
  // starting balance (all teams start equal): our cash + what we paid; used when the leaderboard is missing
  const int64_t start = o.cash + (o.my_team >= 0 && o.my_team < nt ? paid[o.my_team] : 0);
  for (int r = 0; r < nt; ++r) {
    if (r == o.my_team || owned[r] >= o.max_stores_per_team) continue;
    if (p_.rv_ignore_failed && r < static_cast<int>(o.team_failed.size()) && o.team_failed[r]) continue;
    if (p_.rv_active_after > 0 && closed >= p_.rv_active_after &&
        !(r < static_cast<int>(rv_seen_.size()) && rv_seen_[r]))
      continue;
    const int64_t bal = r < static_cast<int>(o.team_balance.size()) && o.team_balance[r] >= 0 ? o.team_balance[r]
                                                                                                 : start - paid[r];
    const int64_t can = o.max_bid > 0 ? std::min(bal, o.max_bid) : bal;
    if (can <= o.high_bid || can < o.min_bid) continue;  // cannot beat the visible high
    ++v.threats;
    v.bidder_slots += o.max_stores_per_team - owned[r];
    v.max_wallet = std::max(v.max_wallet, can);
    v.style_max = std::max(v.style_max, style[r]);
  }
  return v;
}

double BaselinePolicy::rv_rank(const AuctionObs& o, int si) const {
  if (!p_.rv_rerank) return rank_value(o, si);
  const double base = rank_value(o, si);
  // zones we already serve (stores we own): a second store there cannibalises the first
  const MapSpec& m = *o.map;
  std::set<int> mine;
  for (int j = 0; j < static_cast<int>(o.closed_winner.size()); ++j)
    if (o.closed_winner[j] == o.my_team && o.my_team >= 0)
      for (int z : m.stores[j].zones) mine.insert(z);
  double pop = 0, shared = 0;
  for (int z : m.stores[si].zones) {
    auto zp = zone_pop_.find(z);
    if (zp == zone_pop_.end()) continue;
    pop += static_cast<double>(zp->second);
    if (mine.count(z)) shared += static_cast<double>(zp->second);
  }
  const double overlap = pop > 0 ? shared / pop : 0.0;
  return base / (1.0 + p_.rv_lambda * live_rivals(o, si)) * (1.0 - p_.rv_overlap * overlap);
}

int64_t BaselinePolicy::bid_shot(const AuctionObs& o, int64_t cap) {
  if (!p_.rv_shot || cap <= 0) return -1;
  index_map(o.map);
  const RivalView v = rivals(o);
  const int64_t next = std::max(o.min_bid, o.high_bid + 1);
  if (v.threats == 0) return std::min(cap, next);                                // #6/#8: nobody can follow
  if (p_.rv_guarantee_max > 0 && v.max_wallet + 1 <= std::min(cap, p_.rv_guarantee_max))
    return v.max_wallet + 1;                                                      // #1: guaranteed win
  if (v.rival_wins >= p_.rv_obs_min && v.style_max >= 0) {                        // #5: beat the field's style
    const int64_t s = static_cast<int64_t>(std::ceil(static_cast<double>(v.style_max) * (1 + p_.rv_margin))) + 1;
    if (s <= p_.rv_max_shot) return std::min(cap, std::max(next, s));
  }
  return -1;  // unknown or too rich a field: the usual jump
}

int64_t BaselinePolicy::bid_cap(const AuctionObs& o) {
  index_map(o.map);
  if (p_.rv_active_after > 0) {  // X23 #8: remember who ever led or won
    const int nt = std::max(o.n_teams, static_cast<int>(o.team_balance.size()));
    if (static_cast<int>(rv_seen_.size()) < nt) rv_seen_.resize(nt, 0);
    if (o.leader >= 0 && o.leader < nt) rv_seen_[o.leader] = 1;
    for (int w : o.closed_winner)
      if (w >= 0 && w < nt) rv_seen_[w] = 1;
  }
  if (o.open_rounds.size() <= 1) {
    const int64_t cap = single_cap(o, o.store_index);
    last_cap_ = static_cast<double>(cap);
    floor_store_ = o.store_index;
    floor_cap_ = cap;
    floor_cash_ = o.cash;
    return cap;
  }
  floor_store_ = -1;  // ZONE_PARALLEL: no final floor
  // ZONE_PARALLEL (spicebot feed_sniper): pursue at most `free slots` rounds, best surplus first,
  // each cap limited by spendable cash. In the sim nobody leads yet (simultaneous caps).
  const int64_t spendable = o.cash - auction_reserve(o);
  const int slots = p_.max_stores_wanted > 0 ? std::min(p_.max_stores_wanted, o.max_stores_per_team)
                                            : o.max_stores_per_team;
  const int free_slots = slots - o.owned;
  std::vector<std::pair<int64_t, int>> ranked;  // (cap, store index), open-round order
  for (int si : o.open_rounds) ranked.push_back({std::min(single_cap(o, si), spendable), si});
  std::stable_sort(ranked.begin(), ranked.end(), [](const auto& a, const auto& b) { return a.first > b.first; });
  int pursued = 0;
  int64_t mine = 0;
  int limit = std::max(0, free_slots);
  if (p_.must_win_spread && o.owned == 0) {
    const int rounds_after = o.rounds_left + 2 - static_cast<int>(o.open_rounds.size());  // incl. this batch
    if (rounds_after <= p_.must_win_rounds_left) limit = static_cast<int>(ranked.size());
  }
  for (auto [cap, si] : ranked) {
    if (pursued >= limit) cap = 0;
    else ++pursued;
    if (si == o.store_index) mine = std::max<int64_t>(0, cap);
  }
  last_cap_ = static_cast<double>(mine);
  return mine;
}

int64_t BaselinePolicy::final_floor(const AuctionObs& o) {
  if (o.store_index != floor_store_ || floor_cap_ <= 0 || floor_frac_ <= 0) return 0;
  if (p_.floor_only_contested && o.high_bid <= 0) return 0;  // nobody else bid: a plain high + J shot wins
  double f = std::min(1.0, floor_frac_) * static_cast<double>(floor_cap_);
  if (p_.final_floor_cash_frac > 0) f = std::min(f, p_.final_floor_cash_frac * static_cast<double>(floor_cash_));
  return static_cast<int64_t>(std::floor(f));
}

// ------------------------------------------------------------------ PLAYING
std::vector<int64_t> BaselinePolicy::my_customers(const TickObs& o, int si) const {
  // == split_customers(pop, ratings of [owned zone members..., si])[index of si], per zone in id order,
  // without the per-zone vectors: same members order, same rating sum order, same rounding (X17 speed)
  const MapSpec& m = *o.map;
  int zbuf[16];
  std::vector<int> zheap;
  const auto& zsrc = m.stores[si].zones;
  int* zones = zbuf;
  if (zsrc.size() > 16) {
    zheap = zsrc;
    zones = zheap.data();
  } else {
    std::copy(zsrc.begin(), zsrc.end(), zbuf);
  }
  std::sort(zones, zones + zsrc.size());
  std::vector<int64_t> out;
  out.reserve(zsrc.size());
  for (size_t zi = 0; zi < zsrc.size(); ++zi) {
    const int zid = zones[zi];
    auto zp = zone_pop_.find(zid);
    if (zp == zone_pop_.end()) continue;
    double total = 0.0;
    size_t n = 0;
    bool has_si = false;
    auto zm = zone_members_.find(zid);
    if (zm != zone_members_.end())
      for (int j : zm->second)
        if (o.store_owner[j] >= 0) {
          total += o.store_rating[j];
          ++n;
          has_si = has_si || j == si;
        }
    if (!has_si) {
      total += o.store_rating[si];
      ++n;
    }
    const int64_t pop = zp->second;
    out.push_back(total > 0 ? java_round(static_cast<double>(pop) * o.store_rating[si] / total)
                            : pop / static_cast<int64_t>(n));
  }
  return out;
}

int64_t BaselinePolicy::willing(const std::vector<int64_t>& pools, int price, double aw) const {
  int64_t s = 0;
  for (int64_t p : pools) s += willing_demand(p, price, aw, k_);
  return s;
}

int BaselinePolicy::choose_price(const std::vector<int64_t>& pools, int64_t stock, bool capped, double unit_value,
                                 double aw) const {
  const double R = reservation_price(aw, k_);
  int best = 1;
  double best_val = -kInf;
  const int hi = std::max(2, static_cast<int>(R));
  for (int price = 1; price <= hi; ++price) {
    const int64_t w = willing(pools, price, aw);
    const int64_t sold = capped ? std::min(w, stock) : w;
    const double val = (price - unit_value) * static_cast<double>(sold);
    if (val > best_val) {
      best = price;
      best_val = val;
    }
  }
  const bool long_game = horizon_.plan_T() >= p_.long_game_ticks;
  int disc = (p_.price_discount_long >= 0 && long_game) ? p_.price_discount_long : p_.price_discount;
  if (p_.price_discount_long_frac > 0 && long_game)
    disc = static_cast<int>(std::lround(p_.price_discount_long_frac * best));
  if (p_.discount_off_last > 0 && cur_tick_ > horizon_.plan_T() - p_.discount_off_last) disc = 0;
  if (!disc_gate_) disc = 0;
  if (capped && p_.disc_fill_guard > 0)
    while (disc > 0 && static_cast<double>(stock) < p_.disc_fill_guard * static_cast<double>(willing(pools, best - disc, aw)))
      --disc;
  return std::max(1, best - disc);
}

bool BaselinePolicy::discount_allowed(const TickObs& o, int si, double rating) const {
  if (p_.disc_max_rating > 0 && rating >= p_.disc_max_rating) return false;
  if (p_.disc_min_rivals > 0) {
    std::set<int> rivals;
    for (int zid : o.map->stores[si].zones) {
      auto zm = zone_members_.find(zid);
      if (zm == zone_members_.end()) continue;
      for (int j : zm->second)
        if (j != si && j < static_cast<int>(o.store_owner.size()) && o.store_owner[j] >= 0 &&
            o.store_owner[j] != o.my_team)
          rivals.insert(j);
    }
    if (static_cast<int>(rivals.size()) < p_.disc_min_rivals) return false;
  }
  return true;
}

int BaselinePolicy::explore(int price) {
  if (!p_.learn || explore_count_ >= p_.explore_ticks) return price;
  const int delta = static_cast<int>(std::max<int64_t>(2, py_round(price * p_.explore_delta_frac)));
  ++explore_count_;
  return std::max(1, price + (explore_count_ % 2 ? delta : -delta));
}

bool BaselinePolicy::trick_applies(const LiveC& c) const {
  if (!trick_enabled(c.duration)) return false;
  if (c.end_tick > horizon_.plan_T() - 3) return false;
  const int start = c.start_tick >= 0 ? c.start_tick : c.end_tick - c.duration + 1;
  return c.duration - ((c.end_tick - 1) - start) >= 2;
}

void BaselinePolicy::learn_from_tick(const TickObs& o) {
  const int t = o.tick;
  horizon_.observe_tick(t);
  if (!p_.learn) return;
  const MapSpec& m = *o.map;
  const bool has_rev = o.my_team >= 0 && o.my_team < static_cast<int>(o.team_revenue.size());
  const int64_t rev = has_rev ? o.team_revenue[o.my_team] : 0;
  if (!has_est_ && !m.suppliers.empty()) {
    est_ = DemandEstimator(avg_w(m), dpc_, k_);
    has_est_ = true;
  }
  // 1) sales observations, validated against the team's revenue delta
  if (has_est_ && !pending_obs_.empty() && pending_obs_tick_ == t - 1 && has_rev && has_prev_rev_) {
    std::vector<SalesObs> obs;
    for (const auto& [sid, po] : pending_obs_) {
      const StoreObs* so = nullptr;
      for (const auto& s : o.my_stores)
        if (s.store_id == sid) so = &s;
      if (so == nullptr || po.stock <= 0) continue;
      const int64_t sold = po.stock - so->inventory;
      if (!(0 <= sold && sold <= po.stock)) {
        obs.clear();
        break;
      }
      obs.push_back({t, sid, po.price, po.customers, sold, so->inventory == 0});
    }
    std::vector<std::pair<int64_t, int64_t>> ps;
    for (const auto& x : obs) ps.push_back({x.price, x.sold});
    if (!obs.empty() && revenue_consistent(rev - prev_revenue_, ps)) {
      for (const auto& x : obs) est_.add(x);
      const int n = static_cast<int>(est_.size());
      if (!demand_confident_ || n % p_.reestimate_every == 0) {
        const DemandEstimate e = est_.estimate(p_.est_warm, p_.est_censored_lb);
        if (e.confident || e.n_exact == 0) {
          dpc_ = e.dpc;
          k_ = e.k;
        }
        demand_confident_ = e.confident;
      }
    }
  }
  if (has_rev) {
    prev_revenue_ = rev;
    has_prev_rev_ = true;
  } else {
    has_prev_rev_ = false;
  }
  pending_obs_.clear();
  // 2) cancel penalty: score - cash - shelf*min price == sum of refunds(penalty)
  if (!penalty_known_ && !live_.empty() && !m.suppliers.empty() && o.my_team >= 0 &&
      o.my_team < static_cast<int>(o.team_score.size())) {
    int64_t shelf = 0;
    for (const auto& s : o.my_stores) shelf += s.inventory;
    int mn = m.suppliers[0].price;
    for (const auto& s : m.suppliers) mn = std::min(mn, s.price);
    std::vector<LiveContract> lc;
    for (const auto& c : live_) lc.push_back({c.offered_price, c.qty, c.duration, c.end_tick, c.start_tick});
    const int pen = infer_penalty_percent(o.team_score[o.my_team], o.cash, shelf, mn, lc, t);
    if (pen >= 0) {
      pen_ = pen;
      penalty_known_ = true;
    }
  }
}

int BaselinePolicy::coverage(int store_id, int x) const {
  int q = 0;
  for (const auto& c : live_) {
    if (c.store_id != store_id || cancelled_.count(c.id)) continue;
    if (x <= planned_last_delivery(c)) q += c.qty;
  }
  for (const auto& p : pending_)
    if (p.store_id == store_id && x <= p.last) q += p.qty;
  return q;
}

void BaselinePolicy::plan_supply(const TickObs& o, int si, int t, int64_t target, TickAction& out, int64_t cash_reserved,
                                 int max_d) {
  const MapSpec& m = *o.map;
  const int T = horizon_.plan_T();
  const int store_id = m.stores[si].id;
  const int minq = std::max(p_.min_order_qty, 1);
  int64_t shortfall = target - coverage(store_id, t + 2);
  if (shortfall < minq) return;
  int d = std::min(contract_cap(), T - t);
  if (max_d > 0) d = std::min(d, std::max(2, max_d));
  if (d < 2) return;
  std::map<int, int64_t> reserved;
  for (const auto& p : pending_) reserved[p.supplier_id] += p.qty;
  auto premium = [&](int sid) {
    auto f = supplier_premium_.find(sid);
    return f == supplier_premium_.end() ? 0 : f->second;
  };
  std::vector<int> cand(m.suppliers.size());
  for (size_t i = 0; i < cand.size(); ++i) cand[i] = static_cast<int>(i);
  auto sup_free = [&](int i) {
    const int used = i < static_cast<int>(o.supplier_used.size()) ? o.supplier_used[i] : 0;
    return static_cast<int64_t>(m.suppliers[i].capacity) - used;
  };
  std::stable_sort(cand.begin(), cand.end(), [&](int a, int b) {
    const int pa = m.suppliers[a].price + premium(m.suppliers[a].id);
    const int pb = m.suppliers[b].price + premium(m.suppliers[b].id);
    if (pa != pb) return pa < pb;
    return sup_free(a) > sup_free(b);
  });
  for (int i : cand) {
    const SupplierSpec& sp = m.suppliers[i];
    const int64_t free = sup_free(i) - (reserved.count(sp.id) ? reserved[sp.id] : 0);
    int64_t qty = std::min<int64_t>({shortfall, free, sp.capacity});
    // supplier_split_frac > 0 (default off): one contract takes at most this share of the supplier's capacity, the rest
    // goes to the next supplier. Live, at PLAYING start, many teams order from the cheapest supplier in the same tick and
    // a contract activates only if it fits whole (practice game 2026-12-06: our 176 and 158/tick orders queued 8 ticks)
    if (p_.supplier_split_frac > 0)
      qty = std::min<int64_t>(qty, std::max<int64_t>(minq, static_cast<int64_t>(p_.supplier_split_frac * sp.capacity)));
    if (qty < minq) continue;
    const int64_t offer = sp.price + premium(sp.id);
    const int64_t cash = cash_ - p_.cash_buffer - cash_reserved;
    int dd = d;
    if (p_.cash_shrink_qty && offer * qty * dd > cash && offer > 0) {
      // fewest wasted ticks per unit: longest affordable duration first, then shrink the quantity
      while (dd > 2 && floordiv(cash, offer * dd) < minq) --dd;
      qty = std::min<int64_t>(qty, floordiv(cash, offer * dd));
      if (qty < minq) return;
    }
    while (dd >= 2 && offer * qty * dd > cash) --dd;
    if (dd < 2) {
      qty = offer > 0 ? floordiv(cash, offer * 2) : 0;
      dd = 2;
      if (qty < minq) return;
    }
    if (p_.s2_min_margin >= 0 && dd >= 2) {  // S2: never buy a delivery that costs more than it sells for
      const bool trick = trick_enabled(dd) && t + dd <= T - 3;
      const double mult = trick ? unit_cost_multiplier(dd, dd - 2, pen_) : unit_cost_multiplier(dd, -1, pen_);
      if (offer * mult > sale_price_ * (1 - p_.s2_min_margin)) continue;
    }
    out.orders.push_back({sp.id, store_id, static_cast<int>(qty), static_cast<int>(offer), dd});
    cash_ -= offer * qty * dd;
    const int last = (trick_enabled(dd) && t + dd <= T - 3) ? t + dd - 1 : t + dd;
    pending_.push_back({store_id, sp.id, static_cast<int>(qty), last});
    shortfall -= qty;
    if (shortfall < minq) return;
  }
}

int BaselinePolicy::tick_price(const PriceCtx& c) {
  int price;
  if (p_.fixed_price_frac > 0) {
    price = std::max(1, static_cast<int>(p_.fixed_price_frac * reservation_price(c.aw, k_)));
  } else if (c.stock_next > 0 && p_.rr_lambda > 0 && !c.final_tick) {
    price = explore(rating_race_price(c));
  } else if (c.stock_next > 0) {
    price = choose_price(c.pools, c.stock_next, true, c.unit_value, c.aw);
    if (!c.final_tick) price = explore(price);
  } else {
    price = p_.hold_price_until_stock ? kHoldPrice : c.ideal;
  }
  return price;
}

double BaselinePolicy::rating_value(const TickObs& o, int si, double r) const {
  // d(customers)/d(rating), summed over our zones (0 when alone in every zone or at the ceiling)
  if (r >= p_.rr_ceiling - 1e-9) return 0.0;
  const MapSpec& m = *o.map;
  double dcust = 0.0;
  for (int zid : m.stores[si].zones) {
    auto zp = zone_pop_.find(zid);
    auto zm = zone_members_.find(zid);
    if (zp == zone_pop_.end() || zm == zone_members_.end()) continue;
    double others = 0.0;
    for (int j : zm->second)
      if (j != si && j < static_cast<int>(o.store_owner.size()) && o.store_owner[j] >= 0) others += o.store_rating[j];
    if (others <= 0) continue;
    dcust += static_cast<double>(zp->second) * others / ((r + others) * (r + others));
  }
  return dcust;
}

double BaselinePolicy::push_value(const TickObs& o, int si, double r) const {
  // customers we gain per rating point the rivals lose, x our share of the zone's sales (how much our price
  // moves the sales-weighted zone average that rates them), x the number of rival stores it rates
  const MapSpec& m = *o.map;
  double v = 0.0;
  for (int zid : m.stores[si].zones) {
    auto zp = zone_pop_.find(zid);
    auto zm = zone_members_.find(zid);
    if (zp == zone_pop_.end() || zm == zone_members_.end()) continue;
    double others = 0.0;
    int rivals = 0;
    for (int j : zm->second)
      if (j != si && j < static_cast<int>(o.store_owner.size()) && o.store_owner[j] >= 0) {
        others += o.store_rating[j];
        if (o.store_owner[j] != o.my_team) ++rivals;
      }
    if (others <= 0 || rivals == 0) continue;
    const double share = r / (r + others);
    v += static_cast<double>(zp->second) * r / ((r + others) * (r + others)) * share * rivals;
  }
  return v;
}

int BaselinePolicy::rating_race_price(const PriceCtx& c) const {
  const TickObs& o = *c.o;
  const double dcust = rating_value(o, c.si, c.so->rating);
  const double dpush = p_.rr_push > 0 ? push_value(o, c.si, c.so->rating) : 0.0;
  if (dcust <= 0 && dpush <= 0) return choose_price(c.pools, c.stock_next, true, c.unit_value, c.aw);
  const double R = reservation_price(c.aw, k_);
  const double ideal = static_cast<double>(c.ideal);
  // profit per customer at the myopic optimum
  const double pi = std::max(0.0, (ideal - c.unit_cost) * dpc_ * std::max(0.0, 1.0 - ideal / R));
  const int H = std::max(0, std::min(p_.rr_horizon, c.T - o.tick - 1));
  const double V = p_.rr_lambda * dcust * pi * H;
  const double VP = p_.rr_push * dpush * pi * H;  // aggressive: our low price lowers the zone average
  const double avg = std::max(1.0, ideal);  // rivals price near the myopic optimum
  int best = 1;
  double best_val = -kInf;
  const int hi = std::max(2, static_cast<int>(R));
  const int lo = std::max({1, static_cast<int>(std::ceil(c.unit_cost)) + 1, c.ideal - p_.rr_max_disc});
  for (int price = lo; price <= hi; ++price) {
    const int64_t w = willing(c.pools, price, c.aw);
    const int64_t sold = std::min(w, c.stock_next);
    double fr = w > 0 ? static_cast<double>(sold) / static_cast<double>(w) - 0.8 : 0.0;
    fr = fr >= 0 ? 0.02 * fr : 0.05 * fr;  // manual: 100 % -> +0.004, 50 % -> -0.015
    const double pr = sold > 0 ? 0.05 * (avg - price) / avg : 0.0;
    const double val = (price - c.unit_cost) * static_cast<double>(sold) + V * (fr + pr) + VP * pr;
    if (val > best_val) {
      best = price;
      best_val = val;
    }
  }
  return best;
}

int BaselinePolicy::supply_price(const PriceCtx& c, int price) const {
  if (p_.fixed_price_frac > 0) return price;
  // volume (MATEI) / rating race (X25): stock for the price actually set
  if ((p_.supply_at_set_price || p_.rr_lambda > 0) && price > 0 && price < kHoldPrice) return std::min(price, c.ideal);
  return c.ideal;
}

void BaselinePolicy::on_tick(const TickObs& o, TickAction& out) {
  index_map(o.map);
  const MapSpec& m = *o.map;
  const int t = o.tick;
  cur_tick_ = t;
  if (team_ < 0) team_ = o.my_team;
  if (cap_ == 0 && o.max_contract_duration > 0) {  // spicebot probes the cap at PLAYING start
    cap_ = o.max_contract_duration;
    horizon_.set_cap(cap_);
  }
  live_.clear();
  for (const auto& c : o.my_contracts)
    live_.push_back({c.id, c.supplier_id, c.store_id, c.qty_per_tick, c.offered_price, c.duration,
                     c.active ? c.start_tick : -1, c.submitted_tick + c.duration, c.active});
  cash_ = o.cash;
  pending_.clear();
  if (m.suppliers.empty()) return;
  if (!carried_) {  // before the estimator is created, so it starts from the carried values
    carried_ = true;
    if (p_.play_dpc > 0) dpc_ = p_.play_dpc;
    if (p_.play_k > 0) k_ = p_.play_k;
    if (p_.play_penalty_pct >= 0) {
      pen_ = p_.play_penalty_pct;
      penalty_known_ = true;
    }
  }
  learn_from_tick(o);
  on_observe(o);
  const int T = horizon_.plan_T();
  // cancel: the cancel trick on ACTIVE contracts, and QUEUED ones stuck for 2 activations
  for (const auto& c : live_) {
    if (cancelled_.count(c.id)) continue;
    bool cancel = false;
    if (c.active && trick_applies(c) && t == c.end_tick - 1) {
      cancel = true;
    } else if (!c.active && t >= (c.end_tick - c.duration) + 2 && t < c.end_tick) {
      cancel = true;
      supplier_premium_[c.supplier_id] = std::min(p_.max_supplier_premium, supplier_premium_[c.supplier_id] + 1);
    }
    if (!cancel) continue;
    out.cancel_ids.push_back(c.id);
    cancelled_.insert(c.id);
  }
  int min_price = m.suppliers[0].price;
  for (const auto& s : m.suppliers) min_price = std::min(min_price, s.price);
  const double aw = avg_w(m);
  // startup budgeting (default off): every store's uncovered need at t+2 at the myopic price
  std::map<int, int64_t> startup_need;  // store id -> credits to keep for its startup
  int startup_max_d = 0;
  if ((p_.startup_reserve || p_.startup_short_d > 0) && t + 2 <= horizon_.plan_T()) {
    const int T0 = horizon_.plan_T();
    const int long_d = std::max(2, std::min(contract_cap(), T0 - t));
    std::map<int, int64_t> units;
    double long_cost = 0;
    for (const auto& so : o.my_stores) {
      auto f = store_idx_.find(so.store_id);
      if (f == store_idx_.end()) continue;
      const auto cust = my_customers(o, f->second);
      if (cust.empty()) continue;
      std::vector<int64_t> pl;
      for (int64_t c : cust) pl.push_back(demand_pool(c, dpc_));
      disc_gate_ = discount_allowed(o, f->second, so.rating);
      const int id = choose_price(pl, 0, false, unit_cost(m), avg_w(m));
      const int64_t need = std::max<int64_t>(0, willing(pl, id, avg_w(m)) - coverage(so.store_id, t + 2));
      units[so.store_id] = std::min<int64_t>(need, so.shelf_capacity);
      long_cost += static_cast<double>(units[so.store_id]) * min_list_price(m) * long_d;
    }
    const bool short_mode = p_.startup_short_d > 0 &&
                            (p_.startup_short_until <= 0 || t < p_.startup_short_until) &&
                            (p_.startup_short_always || static_cast<double>(cash_ - p_.cash_buffer) < long_cost);
    if (short_mode) startup_max_d = std::min(long_d, std::max(2, p_.startup_short_d));
    const int d_eff = short_mode ? startup_max_d : long_d;
    if (p_.startup_reserve) {
      int64_t total = 0;
      for (auto& [id, u] : units) total += (startup_need[id] = u * static_cast<int64_t>(min_list_price(m)) * d_eff);
      // cash short of every store's startup: each store keeps a share proportional to its need
      const int64_t avail = std::max<int64_t>(0, cash_ - p_.cash_buffer);
      if (total > avail && total > 0)
        for (auto& [id, v] : startup_need) v = static_cast<int64_t>(static_cast<double>(v) * avail / total);
    }
  }
  for (const auto& so : o.my_stores) {
    auto f = store_idx_.find(so.store_id);
    if (f == store_idx_.end()) continue;
    const int si = f->second;
    const auto customers = my_customers(o, si);
    if (customers.empty()) continue;
    disc_gate_ = discount_allowed(o, si, so.rating);
    std::vector<int64_t> pools;
    for (int64_t c : customers) pools.push_back(demand_pool(c, dpc_));
    // --- price for the shopping of tick t+1
    int64_t q = 0;
    for (const auto& c : live_)
      if (c.store_id == so.store_id && c.active && c.end_tick >= t + 1 && !cancelled_.count(c.id)) q += c.qty;
    const int64_t stock_next = so.inventory + std::max<int64_t>(0, std::min<int64_t>(q, so.shelf_capacity - so.inventory));
    const bool final_tick = t + 1 >= T;
    const double uc = unit_cost(m);
    const bool endgame = final_tick || (p_.eg_ticks > 0 && t + 1 > T - p_.eg_ticks);  // X25 stock run-down
    const double unit_value = endgame ? static_cast<double>(min_price) : uc;
    const int ideal = choose_price(pools, 0, false, uc, aw);
    const PriceCtx pc{&o, si, &so, customers, pools, stock_next, final_tick, unit_value, uc, ideal, aw, T};
    int price = tick_price(pc);
    if (price < kHoldPrice && stock_next > 0) {
      if (p_.ration_cap_frac > 0)  // never ration far above the unconstrained optimum
        price = std::min(price, static_cast<int>(std::floor(ideal * (1 + p_.ration_cap_frac))));
      if (p_.rating_guard_step > 0) {  // above the zone average (rating falls with stock on the shelf): go lower
        GuardState& g = guard_[so.store_id];
        g.ratings.push_back(so.rating);
        g.stocked.push_back(so.inventory > 0 ? 1 : 0);
        const int w = std::max(2, p_.rating_guard_window);
        if (static_cast<int>(g.ratings.size()) > w + 1) {
          g.ratings.erase(g.ratings.begin());
          g.stocked.erase(g.stocked.begin());
        }
        if (static_cast<int>(g.ratings.size()) == w + 1) {
          const double drift = (g.ratings.back() - g.ratings.front()) / w;
          bool always_stocked = true;
          for (int x : g.stocked) always_stocked = always_stocked && x;
          if (drift < -1e-4 && always_stocked) g.offset = std::min(p_.rating_guard_max, g.offset + p_.rating_guard_step);
          else if (drift > 2e-3) g.offset = std::max(0, g.offset - p_.rating_guard_step);
        }
        price = std::max(static_cast<int>(std::ceil(uc)), price - g.offset);
      }
    }
    price = std::max(1, std::min(kHoldPrice, price));
    if (so.price != price) out.prices.push_back({so.store_id, price});
    pending_obs_.push_back({so.store_id, {price, stock_next, customers}});
    // --- supply for ticks >= t+2 (expected sales + buffer, minus the expected carry-over)
    if (t + 2 > T) continue;
    const int64_t sales = willing(pools, supply_price(pc, price), aw);
    const double buffer = p_.stock_buffer_frac * static_cast<double>(sales);
    const double carry = std::max(0.0, static_cast<double>(stock_next - willing(pools, price, aw)));
    const double want = std::max(0.0, static_cast<double>(sales) + buffer - carry);
    const double shelf = static_cast<double>(so.shelf_capacity);
    int64_t target = py_round(std::min(shelf, want));
    sale_price_ = supply_price(pc, price);
    if (p_.s2_frontload) {
      const int d_full = std::min(contract_cap(), T - t);
      const int gap = T - (t + d_full);  // final ticks the longest contract placed now cannot reach
      if (d_full >= 3 && gap > 0 && gap < contract_cap()) {
        const double extra_units = static_cast<double>(sales) * gap;
        const double room = std::max(0.0, shelf - static_cast<double>(sales));  // shelf headroom per tick
        const double per_tick = std::min(extra_units / (d_full - 1), room / (d_full - 1));
        target = std::min<int64_t>(static_cast<int64_t>(shelf), target + static_cast<int64_t>(per_tick));
      }
    }
    int64_t reserved = 0;  // startup need of the stores planned after this one in this tick
    if (!startup_need.empty()) {
      startup_need.erase(so.store_id);
      for (const auto& [id, v] : startup_need) reserved += v;
    }
    plan_supply(o, si, t, target, out, reserved, startup_max_d);
  }
  pending_obs_tick_ = t;
}

void BaselinePolicy::explain(std::vector<std::pair<std::string, double>>& out) const {
  out.push_back({"dpc", dpc_});
  out.push_back({"k", k_});
  out.push_back({"penalty_pct", static_cast<double>(pen_)});
  out.push_back({"penalty_known", penalty_known_ ? 1.0 : 0.0});
  out.push_back({"plan_T", static_cast<double>(horizon_.plan_T())});
  if (p_.bid_model > 0) {
    out.push_back({"vb_reserve", vb_reserve_});
    out.push_back({"vb_budget", vb_budget_});
    out.push_back({"vb_share", vb_share_});
    out.push_back({"vb_bid", vb_bid_});
  }
  out.push_back({"contract_cap", static_cast<double>(contract_cap())});
  out.push_back({"last_bid_cap", last_cap_});
  out.push_back({"demand_obs", static_cast<double>(est_.size())});
  out.push_back({"demand_confident", demand_confident_ ? 1.0 : 0.0});
}

}  // namespace spice
