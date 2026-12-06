// M3a — auction algorithm A1: analytic store value with portfolio overlap, scarcity and topology.
// PLAYING is the baseline's (P1 pricing + S1 supply); only the auction valuation changes.
//
// For the store s on sale, per zone z it serves (equal ratings assumed, as at auction time):
//   others_z = expected number of OTHER owned stores in z when play starts:
//              closed rounds: known (winner >= 0 -> 1, unsold -> 0);
//              not yet auctioned: q = remaining team slots / remaining stores (scarcity, <= 1)
//   k_z      = stores WE already own in z
//   customers we gain = pop_z * ((k_z+1)/(k_z+1+others_z) - k_z/(k_z+others_z))   (portfolio overlap)
// The store's own customer pool sets its units (capped by the shelf, which multi-zone stores
// share), and the gain/own ratio scales the profit (cannibalisation of our existing store).
// Value = profit/tick at the myopic optimum x (T - 2) x a1_haircut x (1 - a1_wait * (1 - q)),
// where the last factor is an optional discount for waiting (q < 1 => stores will go unsold).
// Unknown topology (live Default map before auction events): zone sizes from stores/zones.
#include <algorithm>
#include <cmath>
#include <memory>
#include <string>

#include "auction_analytic.hpp"
#include "baseline.hpp"
#include "json.hpp"

namespace spice {
using namespace spice::pol;

void AuctionA1Policy::explain(std::vector<std::pair<std::string, double>>& out) const {
  BaselinePolicy::explain(out);
  out.push_back({"a1_gain_customers", last_gain_});
  out.push_back({"a1_own_customers", last_own_});
  out.push_back({"a1_q", last_q_});
  out.push_back({"a1_value", last_val_});
  out.push_back({"a1_raw_value", last_raw_});
}

A1Params A1Params::take(nlohmann::json& j) {
  A1Params a;
  for (const char* k : {"a1_enabled", "a1_haircut", "a1_wait", "a1_wc_cycles", "a1_wc_ticks", "a1_learned_p",
                        "a1_wc_flat"}) {
    if (!j.contains(k)) continue;
    const std::string key = k;
    if (key == "a1_enabled") a.enabled = j[k].get<bool>();
    if (key == "a1_haircut") a.haircut = j[k].get<double>();
    if (key == "a1_wait") a.wait = j[k].get<double>();
    if (key == "a1_wc_cycles") a.wc_cycles = j[k].get<double>();
    if (key == "a1_wc_ticks") a.wc_ticks = j[k].get<double>();
    if (key == "a1_learned_p") a.learned_p = j[k].get<bool>();
    if (key == "a1_wc_flat") a.wc_flat = j[k].get<bool>();
    j.erase(k);
  }
  if (a.enabled && !j.contains("must_win_batch_aware")) j["must_win_batch_aware"] = true;
  return a;
}

double AuctionA1Policy::store_value(const AuctionObs& o, int si) const {
if (!a_.enabled) return BaselinePolicy::store_value(o, si);
  const MapSpec& m = *o.map;
  const StoreSpec& st = m.stores[si];
  if (st.zones.empty()) return BaselinePolicy::store_value(o, si);  // nothing known: baseline
  const double R = reservation_price(avg_w(m), k_);
  const double c = unit_cost(m);
  if (R <= c) return 0.0;
  const int ns = static_cast<int>(m.stores.size());
  // scarcity: remaining slots over remaining (not yet auctioned) stores
  std::vector<int> owned_by(std::max(1, o.n_teams), 0);
  int remaining = 0;
  for (int j = 0; j < ns; ++j) {
    const int w = j < static_cast<int>(o.closed_winner.size()) ? o.closed_winner[j] : -2;
    if (w >= 0 && w < static_cast<int>(owned_by.size())) ++owned_by[w];
    if (w == -2) ++remaining;
  }
  int slots = 0;
  for (int t = 0; t < static_cast<int>(owned_by.size()); ++t)
    slots += std::max(0, o.max_stores_per_team - owned_by[t]);
  const double q = remaining > 0 ? std::min(1.0, static_cast<double>(slots) / remaining) : 1.0;
  // average stores per zone when the topology is not fully known
  const double avg_members = m.zones.empty() ? 3.0 : std::max(1.0, static_cast<double>(ns) / m.zones.size());
  double own = 0.0, gain = 0.0;
  for (int zid : st.zones) {
    auto zp = zone_pop_.find(zid);
    if (zp == zone_pop_.end()) continue;
    double others = 0.0;
    int mine = 0;
    auto zm = zone_members_.find(zid);
    if (topology_complete_ && zm != zone_members_.end()) {
      for (int j : zm->second) {
        if (j == si) continue;
        const int w = j < static_cast<int>(o.closed_winner.size()) ? o.closed_winner[j] : -2;
        if (w == o.my_team) ++mine;
        else if (w >= 0) others += 1.0;
        else if (w == -2) others += a_.learned_p ? p_sold(o, j) : q;
      }
    } else {
      int known = 0;  // stores already known to serve z (auction events so far)
      if (zm != zone_members_.end())
        for (int j : zm->second) {
          if (j == si) continue;
          ++known;
          const int w = j < static_cast<int>(o.closed_winner.size()) ? o.closed_winner[j] : -2;
          if (w == o.my_team) ++mine;
          else if (w >= 0) others += 1.0;
          else if (w == -2) others += q;
        }
      others += std::max(0.0, avg_members - 1 - known) * q;
    }
    const double pop = zp->second;
    own += pop / (1.0 + mine + others);
    const double with = pop * (mine + 1) / (mine + 1 + others);
    const double without = mine > 0 ? pop * mine / (mine + others) : 0.0;
    gain += with - without;
  }
  last_own_ = own;
  last_gain_ = gain;
  last_q_ = q;
  if (own <= 0) return 0.0;
  const double pool = own * dpc_;
  const int shelf = st.shelf_capacity;
  double units = pool * (R - c) / (2 * R);
  double price = (R + c) / 2;
  if (units > shelf && shelf > 0) {
    units = shelf;
    price = R * (1 - shelf / pool);
  }
  last_units_ = units;
  const double per_tick = std::max(0.0, (price - c) * units) * (gain / own);
  double v = per_tick * std::max(0, horizon_.plan_T() - 2) * a_.haircut * (1 - a_.wait * (1 - q));
  last_raw_ = v;  // before the cash clamp: what select_top_mult ranks by
  // working capital: a store we cannot stock is worth little — never bid into the cash the
  // store needs to prepay its supply (units x unit cost x contract length)
  double wc_units = units;
  if (a_.wc_flat && !m.stores.empty()) {  // an average store of the map: every store owned, equal shares
    int64_t pop_all = 0;
    for (const auto& z : m.zones) pop_all += z.population;
    const double avg_pool = static_cast<double>(pop_all) / static_cast<double>(m.stores.size()) * dpc_;
    wc_units = avg_pool * (R - c) / (2 * R);
  }
  const double wc = (a_.wc_ticks >= 0 ? a_.wc_ticks : a_.wc_cycles * contract_cap()) * c * wc_units;
  v = std::min(v, static_cast<double>(o.cash - auction_reserve(o)) - wc);
  last_val_ = v;
  return std::max(0.0, v);
}

// Learned P(store j gets an owner): logistic regression on 1.2M stores of 30 000 sim games (varied maps, hidden
// settings and lineups; docs/results/store-valuation/competition.py):
//   logit = -2.416 - 1.893 pct + 2.399 pct^2 + 3.072 q + 0.285 pct q + 0.301 zones - 0.032 members + 0.031 ln v
// pct = the store's percentile by static value in its game (1 = best), q = min(1, slots / stores), zones = zones
// served, members = mean stores per zone, v = mechanics value with every store owned (prior dpc / k).
double AuctionA1Policy::p_sold(const AuctionObs& o, int j) const {
  const MapSpec& m = *o.map;
  const int ns = static_cast<int>(m.stores.size());
  size_t key = static_cast<size_t>(ns);
  for (const auto& s : m.stores) key = key * 31 + s.zones.size();
  if (ps_map_ != &m || ps_key_ != key || static_cast<int>(ps_logit_.size()) != ns) {
    ps_map_ = &m;
    ps_key_ = key;
    int minp = m.suppliers.empty() ? 0 : m.suppliers[0].price;
    for (const auto& s : m.suppliers) minp = std::min(minp, s.price);
    const double R = reservation_price(avg_w(m), k_), c = minp;
    std::vector<double> v(ns, 0.0), members(ns, 1.0);
    for (int i = 0; i < ns; ++i) {
      double cust = 0, mem = 0;
      for (int zid : m.stores[i].zones) {
        auto zp = zone_pop_.find(zid);
        auto zm = zone_members_.find(zid);
        const double n = zm == zone_members_.end() ? 1.0 : std::max<size_t>(1, zm->second.size());
        if (zp != zone_pop_.end()) cust += zp->second / n;
        mem += n;
      }
      members[i] = m.stores[i].zones.empty() ? 1.0 : mem / m.stores[i].zones.size();
      const double pool = cust * dpc_;
      if (R > c && pool > 0) {
        double units = pool * (R - c) / (2 * R), price = (R + c) / 2;
        const int shelf = m.stores[i].shelf_capacity;
        if (units > shelf && shelf > 0) {
          units = shelf;
          price = R * (1 - shelf / pool);
        }
        v[i] = std::max(0.0, (price - c) * units) * std::max(0, horizon_.plan_T() - 2);
      }
    }
    std::vector<int> idx(ns);
    for (int i = 0; i < ns; ++i) idx[i] = i;
    std::stable_sort(idx.begin(), idx.end(), [&](int a, int b) { return v[a] < v[b]; });
    ps_pct_.assign(ns, 0.0);
    ps_logit_.assign(ns, 0.0);
    for (int r = 0; r < ns; ++r) ps_pct_[idx[r]] = static_cast<double>(r + 1) / ns;
    for (int i = 0; i < ns; ++i) {
      const double pct = ps_pct_[i];
      ps_logit_[i] = -2.416 - 1.893 * pct + 2.399 * pct * pct +
                     0.301 * static_cast<double>(m.stores[i].zones.size()) - 0.032 * members[i] +
                     0.031 * std::log(std::max(v[i], 1.0));
    }
  }
  const double q0 = ns > 0 ? std::min(1.0, static_cast<double>(o.max_stores_per_team * std::max(1, o.n_teams)) / ns) : 1.0;
  const double z = ps_logit_[j] + 3.072 * q0 + 0.285 * ps_pct_[j] * q0;
  return 1.0 / (1.0 + std::exp(-z));
}

double AuctionA1Policy::rank_value(const AuctionObs& o, int si) const {
  last_raw_ = -1;
  const double v = store_value(o, si);
  return last_raw_ >= 0 ? last_raw_ : v;  // early returns (no topology, R <= c, ...) keep store_value
}

std::unique_ptr<Policy> make_auction_a1(const std::string& params_json) {
  auto j = nlohmann::json::parse(params_json.empty() ? "{}" : params_json);
  const A1Params a = A1Params::take(j);
  return std::make_unique<AuctionA1Policy>(BaselineParams::from_json(j.dump()), a);
}
}  // namespace spice
