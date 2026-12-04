// X4 — Las Vegas map generator + Monte Carlo priors (team/PLAN.md §3.5).
//
// generate_map: samples a world from the organizers' generator config
// (game-server/src/main/resources/config/generation.json, "algorithm c") and REJECTS until every
// structural constraint holds, so the result is always valid; only the number of attempts is random
// (Las Vegas). In practice the zone assignment (least-filled zone first) satisfies the constraints by
// construction: 0 rejections in 12,000 maps for 2–40 players (generate_map_stats); the loop is a safety net. Calibrated on the Default map: 8 players → 24 stores, 8 zones of 220–450 people,
// shelves 220–440, 7 suppliers priced 18–24 with ~5 000 units/tick in total.
//
// sample_settings: hidden game settings drawn from wide priors (Monte Carlo), so policies are tuned
// for robustness instead of for the defaults.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <numeric>
#include <random>
#include <vector>

#include "spice/api.hpp"
#include "mapgen_stats.hpp"

namespace spice {

struct GenConfig {  // generation.json "config" (organizers' values)
  int stores_per_player = 3;
  int population_per_player = 335;
  int population_variation_pct = 37;
  int target_stores_per_zone = 4;
  double two_zone_store_frac = 0.21;  // zonesPerStoreDistribution {1: 79, 2: 21}
  int supplier_count = 7;
  int supplier_variation_pct = 20;
  double supplier_capacity_multiplier = 1.13;
  int base_price = 22;
  double demand_per_customer = 1.66;
  bool allow_zone_monopoly = false;
};


namespace {

int round_to(double x, int step) { return static_cast<int>(std::lround(x / step)) * step; }

// One attempt; returns false if a constraint fails (caller resamples).
bool try_generate(std::mt19937_64& rng, int players, const GenConfig& c, MapSpec& out, int& why) {
  std::uniform_real_distribution<double> U(0.0, 1.0);
  const int n_stores = std::max(2, players * c.stores_per_player);

  // zones per store: 1 or 2 (organizers' distribution), then the number of zones
  std::vector<int> zps(n_stores);
  int memberships = 0;
  for (int& z : zps) { z = U(rng) < c.two_zone_store_frac ? 2 : 1; memberships += z; }
  const int n_zones = std::max(2, static_cast<int>(std::lround(double(memberships) / c.target_stores_per_zone)));

  // assign memberships round-robin over a shuffled zone order so zone sizes stay near the target
  std::vector<std::vector<int>> zone_stores(n_zones);
  std::vector<std::vector<int>> store_zones(n_stores);
  std::vector<int> order(n_zones);
  std::iota(order.begin(), order.end(), 0);
  std::shuffle(order.begin(), order.end(), rng);
  int cursor = 0;
  for (int s = 0; s < n_stores; ++s) {
    for (int k = 0; k < zps[s]; ++k) {
      // pick the least-filled zone among the next few (randomized), never the same zone twice
      int best = -1;
      for (int tries = 0; tries < n_zones; ++tries) {
        int z = order[(cursor + tries) % n_zones];
        if (std::find(store_zones[s].begin(), store_zones[s].end(), z) != store_zones[s].end()) continue;
        if (best < 0 || zone_stores[z].size() < zone_stores[best].size()) best = z;
        if (tries >= 2 && best >= 0) break;
      }
      if (best < 0) return why = 0, false;
      zone_stores[best].push_back(s);
      store_zones[s].push_back(best);
      cursor = (cursor + 1) % n_zones;
      if (cursor == 0) std::shuffle(order.begin(), order.end(), rng);
    }
  }

  // constraints: no monopoly zone (>= 2 stores), sizes within target ± 2
  const size_t min_zone = c.allow_zone_monopoly ? 1 : 2;
  for (const auto& zs : zone_stores) {
    if (zs.size() < min_zone) return why = 1, false;
    if (static_cast<int>(zs.size()) > c.target_stores_per_zone + 2) return why = 2, false;
  }

  // populations: mean so that the total ≈ players × populationPerPlayer, each within ±variation
  const double mean_pop = double(players) * c.population_per_player / n_zones;
  std::vector<int> pop(n_zones);
  for (int& p : pop) {
    double f = 1.0 + (U(rng) * 2.0 - 1.0) * c.population_variation_pct / 100.0;
    p = std::max(50, round_to(mean_pop * f, 10));
  }

  // shelves: ~2× a store's share of its zones' demand per tick (averaged over its zones), rounded like the Default map
  std::vector<int> shelf(n_stores);
  for (int s = 0; s < n_stores; ++s) {
    double demand = 0;
    for (int z : store_zones[s]) demand += pop[z] * c.demand_per_customer / zone_stores[z].size();
    demand /= store_zones[s].size();  // Default map: two-zone shelves (310–440) are sized like one-zone ones
    double f = 1.7 + U(rng) * 0.8;
    shelf[s] = std::clamp(round_to(demand * f, 10), 100, 2000);
  }

  // suppliers: price base ± variation (never below 1), capacity shares summing to
  // multiplier × total max demand per tick
  double total_demand = 0;
  for (int p : pop) total_demand += p * c.demand_per_customer;
  const double total_cap = total_demand * c.supplier_capacity_multiplier;
  std::vector<double> w(c.supplier_count);
  for (double& x : w) x = 0.6 + U(rng) * 0.8;
  const double wsum = std::accumulate(w.begin(), w.end(), 0.0);
  std::vector<SupplierSpec> sup;
  int lo = 1 << 30, hi = 0;
  for (int i = 0; i < c.supplier_count; ++i) {
    double f = 1.0 + (U(rng) * 2.0 - 1.0) * c.supplier_variation_pct / 100.0;
    int price = std::max(1, static_cast<int>(std::lround(c.base_price * f)));
    int cap = std::max(20, static_cast<int>(std::lround(total_cap * w[i] / wsum)));
    lo = std::min(lo, price);
    hi = std::max(hi, price);
    sup.push_back({i + 1, price, cap});
  }
  if (hi == lo) return why = 3, false;  // need price dispersion (cheapest supplier matters for scoring)

  out.zones.clear();
  out.stores.clear();
  for (int z = 0; z < n_zones; ++z) out.zones.push_back({z + 1, pop[z]});
  for (int s = 0; s < n_stores; ++s) {
    std::vector<int> ids;
    for (int z : store_zones[s]) ids.push_back(z + 1);
    std::sort(ids.begin(), ids.end());
    out.stores.push_back({s + 1, shelf[s], ids});
  }
  out.suppliers = std::move(sup);
  return true;
}

}  // namespace

MapSpec detail::generate_map_stats(uint64_t seed, int players, GenStats& st, int stores_per_player) {
  players = std::clamp(players, 2, 40);
  std::mt19937_64 rng(seed ^ 0x9E3779B97F4A7C15ull);
  GenConfig c;
  c.stores_per_player = std::clamp(stores_per_player, 1, 6);
  MapSpec m;
  for (st.attempts = 1;; ++st.attempts) {  // Las Vegas: loop until valid (expected < 3 attempts)
    int why = -1;
    if (try_generate(rng, players, c, m, why)) break;
    ++st.rejected[why];
  }
  m.seed = seed == 0 ? 1 : seed;
  return m;
}

MapSpec generate_map(uint64_t seed, int players, int stores_per_player) {
  detail::GenStats st;
  return detail::generate_map_stats(seed, players, st, stores_per_player);
}

GameSettings sample_settings(uint64_t seed) {
  std::mt19937_64 rng(seed ^ 0xD1B54A32D192ED03ull);
  std::uniform_real_distribution<double> U(0.0, 1.0);
  auto pick = [&](std::initializer_list<int> xs) { return *(xs.begin() + rng() % xs.size()); };
  GameSettings g;
  // organizers 2026-12-04: playing phase "around 500" ticks (team/ORGANIZER_FACTS.md) -> weight the long tail
  g.playing_ticks = pick({30, 40, 50, 50, 60, 70, 80, 100, 120, 150, 200, 300, 400, 500, 500, 600});
  (void)(rng() % 15);  // was 6–20 teams; competition day: 20 teams on a 40-store map (draw kept)
  g.n_teams = 20;
  // docs/RULES_UPDATE.md: R2 max 2 stores per team, R1 SEQUENTIAL only. The old random draws are kept
  // so every other setting sampled for a given seed stays the same as before the rule change.
  (void)pick({1, 2, 2, 2, 3});
  g.max_stores_per_team = 2;
  (void)U(rng);
  g.auction = AuctionStrategy::Sequential;
  g.demand_per_customer = std::round((1.0 + U(rng) * 1.2) * 100) / 100;  // 1.0–2.2
  g.elasticity_k = std::round((2.0 + U(rng) * 2.0) * 100) / 100;         // 2–4
  g.cancel_penalty_pct = pick({10, 20, 20, 30, 35, 50});
  g.initial_rating = std::round((2.5 + U(rng) * 1.0) * 10) / 10;         // 2.5–3.5
  return g;
}

}  // namespace spice
