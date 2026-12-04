// Internal economic kernels of the engine (X owns). Bit-exact ports of the Java server
// (SimulationEngine / ContractRefundCalculator) and of the Python oracle bots/spicebot/econ.py.
// Shared by engine.cpp (hot loop), capi.cpp (parity entry points) and the doctest suites.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <stdexcept>
#include <vector>

#include "spice/api.hpp"

namespace spice::detail {

// Java Math.round(double) as econ.java_round: floor(x + 0.5).
inline int64_t jround(double x) { return static_cast<int64_t>(std::floor(x + 0.5)); }

// Java DoubleStream.sum(): Kahan summation with the JDK's final compensation step.
struct JavaSum {
  double s = 0.0, c = 0.0;
  void add(double v) {
    double tmp = v - c;
    double velvel = s + tmp;
    c = (velvel - s) - tmp;
    s = velvel;
  }
  double value() const { return s - c; }
};

// ContractRefundCalculator.calculate (cancel refund == current score value). start_tick < 0: unstarted.
inline int64_t contract_refund(int64_t offered_price, int64_t qty, int64_t duration, int64_t end_tick,
                               int64_t start_tick, int64_t current_tick, int64_t penalty_pct) {
  if (start_tick < 0 && current_tick >= end_tick) return 0;
  int64_t cost_per_tick = offered_price * qty;
  int64_t original = cost_per_tick * duration;
  int64_t remaining_ticks = duration;
  if (start_tick >= 0) remaining_ticks = std::max<int64_t>(0, duration - (current_tick - start_tick));
  int64_t remaining = cost_per_tick * remaining_ticks;
  int64_t penalty = (remaining / 100) * penalty_pct + (remaining % 100) * penalty_pct / 100;
  return std::max<int64_t>(0, std::min(original, remaining - penalty));
}

inline int max_contract_duration(int playing_ticks, double fraction) {
  int64_t cap = static_cast<int64_t>(std::floor(playing_ticks * fraction));
  return static_cast<int>(std::max<int64_t>(1, std::min<int64_t>(playing_ticks, cap)));
}

// SimulationEngine.allocateStock: proportional whole units, leftovers to the largest remainders,
// ties to the lower index. n is tiny (zones of one store), so a selection pass beats sorting.
inline void allocate_stock(int64_t stock, const int* demand, int n, int* out) {
  int64_t total = 0;
  for (int i = 0; i < n; ++i) { total += demand[i]; out[i] = 0; }
  if (total == 0 || stock == 0) return;
  int64_t available = std::min(stock, total);
  int64_t leftover = available;
  int64_t rem[16];
  bool used[16];
  for (int i = 0; i < n; ++i) {
    int64_t num = available * demand[i];
    out[i] = static_cast<int>(num / total);
    leftover -= out[i];
    rem[i] = num % total;
    used[i] = false;
  }
  for (int64_t k = 0; k < leftover; ++k) {  // leftover < n
    int best = -1;
    for (int i = 0; i < n; ++i)
      if (!used[i] && (best < 0 || rem[i] > rem[best])) best = i;
    used[best] = true;
    ++out[best];
  }
}

struct EconParams {
  double demand_per_customer = 1.5, elasticity_k = 3.0;
  double fulfillment_target = 0.8, reward_scale = 0.02, penalty_scale = 0.05;
  double rating_delta_scale = 0.05, rating_floor = 0.5, rating_ceiling = 5.0;
  static EconParams from(const GameSettings& s) {
    return {s.demand_per_customer, s.elasticity_k, s.fulfillment_target, s.reward_scale,
            s.penalty_scale,       s.rating_delta_scale, s.rating_floor, s.rating_ceiling};
  }
};

inline double fulfillment_delta(int64_t demanded, int64_t sold, const EconParams& p) {
  if (demanded <= 0) return 0.0;
  double f = static_cast<double>(sold) / static_cast<double>(demanded);
  return f >= p.fulfillment_target ? (f - p.fulfillment_target) * p.reward_scale
                                   : -(p.fulfillment_target - f) * p.penalty_scale;
}

// Steps 5 (shop) and 6 (re-rate) of a tick over one map. Topology is fixed for a game; the
// dynamic per-store arrays are read/written in place. Index order of zones must be ascending id.
struct ShopWorld {
  // topology
  std::vector<int> zone_pop;                 // by zone index
  std::vector<std::vector<int>> zone_stores;  // zone -> store indices (store index order)
  std::vector<std::vector<int>> zone_slot;    // parallel to zone_stores: flattened slot index
  std::vector<int> slot_off;                 // store -> first slot; store s has slots [off[s], off[s+1])
  std::vector<int> slot_zone;                // slot -> zone index (ascending inside a store)
  // dynamic state, by store index
  std::vector<uint8_t> owned;
  std::vector<double> rating;
  std::vector<int64_t> price;  // 0 = unset (sells free)
  std::vector<int64_t> stock;
  // outputs of the last shop(), by slot / store
  std::vector<int> slot_cust, slot_pool, slot_will, slot_sold;
  std::vector<int64_t> revenue, will_total, sold_total, cust_total;
  std::vector<uint8_t> shopped;  // store took part (owned and serves >= 1 zone)
  // scratch
  std::vector<int> store_order, zone_seq, zone_first, sale_store, sale_qty, sale_zone_start;
  std::vector<double> price_delta;
  std::vector<uint8_t> has_delta;

  void build(const MapSpec& m);  // topology from a map (zones sorted by id)
  void shop(double avg_wholesale, const EconParams& p);
};

inline void ShopWorld::build(const MapSpec& m) {
  const int nz = static_cast<int>(m.zones.size()), ns = static_cast<int>(m.stores.size());
  std::vector<int> zidx(nz);
  for (int i = 0; i < nz; ++i) zidx[i] = i;
  std::stable_sort(zidx.begin(), zidx.end(), [&](int a, int b) { return m.zones[a].id < m.zones[b].id; });
  zone_pop.assign(nz, 0);
  for (int i = 0; i < nz; ++i) zone_pop[i] = m.zones[zidx[i]].population;
  auto zone_index_of_id = [&](int id) {
    for (int i = 0; i < nz; ++i)
      if (m.zones[zidx[i]].id == id) return i;
    return -1;
  };
  zone_stores.assign(nz, {});
  zone_slot.assign(nz, {});
  slot_off.assign(ns + 1, 0);
  slot_zone.clear();
  for (int s = 0; s < ns; ++s) {
    std::vector<int> zs;
    for (int zid : m.stores[s].zones) {
      int z = zone_index_of_id(zid);
      if (z >= 0 && std::find(zs.begin(), zs.end(), z) == zs.end()) zs.push_back(z);
    }
    std::sort(zs.begin(), zs.end());
    if (zs.size() > 16) throw std::invalid_argument("a store may serve at most 16 zones");
    slot_off[s] = static_cast<int>(slot_zone.size());
    for (int z : zs) {
      zone_stores[z].push_back(s);
      zone_slot[z].push_back(static_cast<int>(slot_zone.size()));
      slot_zone.push_back(z);
    }
  }
  slot_off[ns] = static_cast<int>(slot_zone.size());
  const size_t nslot = slot_zone.size();
  owned.assign(ns, 0);
  rating.assign(ns, 3.0);
  price.assign(ns, 0);
  stock.assign(ns, 0);
  slot_cust.assign(nslot, 0);
  slot_pool.assign(nslot, 0);
  slot_will.assign(nslot, 0);
  slot_sold.assign(nslot, 0);
  revenue.assign(ns, 0);
  will_total.assign(ns, 0);
  sold_total.assign(ns, 0);
  cust_total.assign(ns, 0);
  shopped.assign(ns, 0);
  store_order.reserve(ns);
  zone_seq.reserve(nz);
  zone_first.assign(nz, 0);
  sale_store.reserve(nslot);
  sale_qty.reserve(nslot);
  price_delta.assign(ns, 0.0);
  has_delta.assign(ns, 0);
}

inline void ShopWorld::shop(double avg_wholesale, const EconParams& p) {
  const int nz = static_cast<int>(zone_pop.size()), ns = static_cast<int>(owned.size());
  store_order.clear();
  std::fill(shopped.begin(), shopped.end(), 0);
  // 1) customers + demand pools per (store, zone), zones in ascending id
  for (int z = 0; z < nz; ++z) {
    const auto& mem = zone_stores[z];
    JavaSum tot;
    int n_owned = 0;
    for (int s : mem)
      if (owned[s]) { tot.add(rating[s]); ++n_owned; }
    if (n_owned == 0) continue;
    const double total = tot.value();
    const int pop = zone_pop[z];
    for (size_t i = 0; i < mem.size(); ++i) {
      int s = mem[i];
      if (!owned[s]) continue;
      int c = total > 0 ? static_cast<int>(jround(pop * rating[s] / total)) : pop / n_owned;
      int slot = zone_slot[z][i];
      slot_cust[slot] = c;
      slot_pool[slot] = static_cast<int>(jround(c * p.demand_per_customer));
      if (!shopped[s]) { shopped[s] = 1; store_order.push_back(s); }
    }
  }
  // 2) per store: willing demand, shared-shelf allocation, sales
  sale_store.clear();
  sale_qty.clear();
  zone_seq.clear();
  std::fill(zone_first.begin(), zone_first.end(), -1);
  // sales are grouped per zone later; remember them as (slot) in store order
  for (int s : store_order) {
    const int a = slot_off[s], b = slot_off[s + 1], n = b - a;
    const double pr = static_cast<double>(price[s]);
    const double frac = (avg_wholesale <= 0 || p.elasticity_k <= 0)
                            ? 1.0 : std::max(0.0, 1.0 - pr / (p.elasticity_k * avg_wholesale));
    int demand[16];
    int64_t wt = 0, ct = 0;
    for (int j = 0; j < n; ++j) {
      int pool = slot_pool[a + j];
      int w = static_cast<int>(jround(pool * frac));
      int d = std::min(w, pool);
      slot_will[a + j] = d;
      demand[j] = d;
      wt += d;
      ct += slot_cust[a + j];
    }
    allocate_stock(stock[s], demand, n, &slot_sold[a]);
    int64_t sold = 0;
    for (int j = 0; j < n; ++j) {
      int q = slot_sold[a + j];
      if (!q) continue;
      sold += q;
      sale_store.push_back(a + j);  // slot of the sale
      int z = slot_zone[a + j];
      if (zone_first[z] < 0) { zone_first[z] = static_cast<int>(zone_seq.size()); zone_seq.push_back(z); }
    }
    stock[s] -= sold;
    will_total[s] = wt;
    sold_total[s] = sold;
    cust_total[s] = ct;
    revenue[s] = price[s] > 0 ? price[s] * sold : 0;
  }
  // 3) price comparison per zone (zones in first-sale order, sales in store order)
  for (int s : store_order) { price_delta[s] = 0.0; has_delta[s] = 0; }
  for (int z : zone_seq) {
    int64_t units = 0;
    double value = 0.0;
    int first_store = -1;
    bool two = false;
    for (int slot : sale_store) {
      if (slot_zone[slot] != z) continue;
      int s = static_cast<int>(std::upper_bound(slot_off.begin(), slot_off.end(), slot) - slot_off.begin()) - 1;
      units += slot_sold[slot];
      value += static_cast<double>(price[s]) * slot_sold[slot];
      if (first_store < 0) first_store = s;
      else if (s != first_store) two = true;
    }
    if (!two) continue;
    const double avg = value / static_cast<double>(units);
    if (avg == 0) continue;
    for (int slot : sale_store) {
      if (slot_zone[slot] != z) continue;
      int s = static_cast<int>(std::upper_bound(slot_off.begin(), slot_off.end(), slot) - slot_off.begin()) - 1;
      double diff = (avg - static_cast<double>(price[s])) / avg;
      double weight = static_cast<double>(slot_sold[slot]) / static_cast<double>(sold_total[s]);
      double v = weight * diff * p.rating_delta_scale;
      if (has_delta[s]) price_delta[s] += v;
      else { price_delta[s] = v; has_delta[s] = 1; }
    }
  }
  // 4) re-rate every store that shopped
  for (int s : store_order) {
    double delta = fulfillment_delta(will_total[s], sold_total[s], p) + (has_delta[s] ? price_delta[s] : 0.0);
    rating[s] = std::min(p.rating_ceiling, std::max(p.rating_floor, rating[s] + delta));
  }
  (void)ns;
}

}  // namespace spice::detail
