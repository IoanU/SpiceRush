// X4 — Las Vegas map generator + Monte Carlo priors (team/PLAN.md §3.5).
//
// generate_map: one map = one draw of the generator parameters, then one world from them.
// The parameters are NOT fixed to the organizers' generation.json (game-server/src/main/resources/config,
// "algorithm c"): that file describes ONE map (the Default one), so every value is only the centre of a
// normal prior (sample_config). Their generator supports 1–5 zones per store (zonesPerStoreDistribution);
// the Default config sets 3+ to 0, our prior keeps a small chance of 3- and 4-zone stores.
// Calibrated on the Default map (8 players): 24 stores, 8 zones of 220–450 people (3–4 stores each),
// shelves 220–440, 7 suppliers priced 18–24 whose capacity is proportional to price (~33 units per price
// unit, 5 027 units/tick in total = population × 1.66 × 1.13).
// The world is rejected and redrawn (Las Vegas) until every structural constraint holds.
//
// sample_settings: hidden game settings drawn from normal priors around the known values (Monte Carlo),
// so policies are tuned for robustness instead of for the defaults.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <numeric>
#include <random>
#include <vector>

#include "spice/api.hpp"
#include "mapgen_stats.hpp"

namespace spice {

struct GenConfig {  // one draw of the generator parameters (see sample_config)
  int stores_per_player = 3;
  double population_per_player = 335;
  double population_variation_pct = 37;
  double target_stores_per_zone = 4;
  std::array<double, 4> zones_per_store{0.79, 0.21, 0.0, 0.0};  // P(1), P(2), P(3), P(4 zones)
  int supplier_count = 7;
  double supplier_variation_pct = 20;
  double supplier_capacity_multiplier = 1.13;
  double base_price = 22;
  double demand_per_customer = 1.66;   // shelf and supplier sizing (the game's own setting is separate)
  double shelf_factor = 2.45;          // shelf ≈ factor × a store's share of its zones' demand per tick
  bool allow_zone_monopoly = false;
};

namespace {

int round_to(double x, int step) { return static_cast<int>(std::lround(x / step)) * step; }

double normal(std::mt19937_64& rng, double mean, double sd, double lo, double hi) {
  return std::clamp(std::normal_distribution<double>(mean, sd)(rng), lo, hi);
}

// Every generation.json value is the centre of a normal prior; the spreads are judgement calls, wide
// enough that a policy tuned on these maps is not tuned to the Default map.
GenConfig sample_config(std::mt19937_64& rng, int stores_per_player) {
  GenConfig c;
  c.stores_per_player = stores_per_player;
  c.population_per_player = normal(rng, 335, 50, 150, 600);
  c.population_variation_pct = normal(rng, 37, 8, 10, 60);
  c.target_stores_per_zone = normal(rng, 4, 0.5, 2.5, 6);
  const double multi = normal(rng, 0.21, 0.08, 0.0, 0.6);   // stores in 2+ zones (Default: 5 of 24)
  const double three = normal(rng, 0.10, 0.10, 0.0, 0.5);   // of those, share in 3 zones
  const double four = normal(rng, 0.02, 0.04, 0.0, 0.2);    // ... and in 4 zones
  c.zones_per_store = {1 - multi, multi * (1 - three - four), multi * three, multi * four};
  c.supplier_count = static_cast<int>(std::lround(normal(rng, 7, 1.5, 3, 12)));
  c.supplier_variation_pct = normal(rng, 20, 5, 5, 40);
  c.supplier_capacity_multiplier = normal(rng, 1.13, 0.10, 0.85, 1.5);
  c.base_price = normal(rng, 22, 2.5, 10, 40);
  c.demand_per_customer = normal(rng, 1.66, 0.2, 1.0, 2.5);
  c.shelf_factor = normal(rng, 2.45, 0.25, 1.7, 3.2);   // Default map: median shelf 350
  return c;
}

// One attempt; returns false if a constraint fails (caller resamples).
bool try_generate(std::mt19937_64& rng, int players, const GenConfig& c, MapSpec& out, int& why) {
  std::uniform_real_distribution<double> U(0.0, 1.0);
  const int n_stores = std::max(2, players * c.stores_per_player);

  // zones per store from the sampled distribution, then the number of zones, rounded up like the Default map
  // (29 memberships / 4 -> 8 zones of 3-4 stores)
  std::discrete_distribution<int> zones_of(c.zones_per_store.begin(), c.zones_per_store.end());
  std::vector<int> zps(n_stores);
  int memberships = 0, widest = 1;
  for (int& z : zps) { z = 1 + zones_of(rng); memberships += z; widest = std::max(widest, z); }
  const int n_zones = std::max({2, widest, static_cast<int>(std::ceil(memberships / c.target_stores_per_zone))});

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

  // constraint (generation.json allowZoneMonopoly=false): every zone has >= 2 stores; duopolies are allowed
  const size_t min_zone = c.allow_zone_monopoly ? 1 : 2;
  for (const auto& zs : zone_stores)
    if (zs.size() < min_zone) return why = 1, false;

  // populations: mean so that the total ≈ players × populationPerPlayer, each within ±variation
  const double mean_pop = players * c.population_per_player / n_zones;
  std::vector<int> pop(n_zones);
  for (int& p : pop) {
    double f = 1.0 + (U(rng) * 2.0 - 1.0) * c.population_variation_pct / 100.0;
    p = std::max(50, round_to(mean_pop * f, 10));
  }

  // shelves: ~shelf_factor × a store's share of its zones' demand per tick (averaged over its zones), rounded
  // like the Default map
  std::vector<int> shelf(n_stores);
  for (int s = 0; s < n_stores; ++s) {
    double demand = 0;
    for (int z : store_zones[s]) demand += pop[z] * c.demand_per_customer / zone_stores[z].size();
    demand /= store_zones[s].size();  // Default map: two-zone shelves (310–440) are sized like one-zone ones
    double f = c.shelf_factor - 0.4 + U(rng) * 0.8;
    shelf[s] = std::clamp(round_to(demand * f, 10), 100, 2000);
  }

  // suppliers: price base ± variation (never below 1); capacity proportional to price (as on the Default map,
  // cheap suppliers are the small ones) with a little noise, summing to multiplier × total max demand per tick
  double total_demand = 0;
  for (int p : pop) total_demand += p * c.demand_per_customer;
  const double total_cap = total_demand * c.supplier_capacity_multiplier;
  std::vector<int> price(c.supplier_count);
  std::vector<double> w(c.supplier_count);
  for (int i = 0; i < c.supplier_count; ++i) {
    double f = 1.0 + (U(rng) * 2.0 - 1.0) * c.supplier_variation_pct / 100.0;
    price[i] = std::max(1, static_cast<int>(std::lround(c.base_price * f)));
    w[i] = price[i] * normal(rng, 1.0, 0.08, 0.7, 1.3);
  }
  const double wsum = std::accumulate(w.begin(), w.end(), 0.0);
  std::vector<SupplierSpec> sup;
  int lo = 1 << 30, hi = 0;
  for (int i = 0; i < c.supplier_count; ++i) {
    int cap = std::max(20, static_cast<int>(std::lround(total_cap * w[i] / wsum)));
    lo = std::min(lo, price[i]);
    hi = std::max(hi, price[i]);
    sup.push_back({i + 1, price[i], cap});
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
  const GenConfig c = sample_config(rng, std::clamp(stores_per_player, 1, 6));   // one parameter draw per map
  st.population_per_player = c.population_per_player;
  st.population_variation_pct = c.population_variation_pct;
  st.target_stores_per_zone = c.target_stores_per_zone;
  for (int i = 0; i < 4; ++i) st.zones_per_store[i] = c.zones_per_store[i];
  st.supplier_count = c.supplier_count;
  st.supplier_variation_pct = c.supplier_variation_pct;
  st.supplier_capacity_multiplier = c.supplier_capacity_multiplier;
  st.base_price = c.base_price;
  st.gen_demand_per_customer = c.demand_per_customer;
  st.shelf_factor = c.shelf_factor;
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
  GameSettings g;
  // Stated for competition day (docs/RULES_UPDATE.md R1-R3, team/ORGANIZER_FACTS.md): 20 teams, at most 2
  // stores each, SEQUENTIAL auction, a playing phase of "around 500" ticks. Everything else is not stated,
  // so it is a normal prior centred on the server default (docs/GAME_MANUAL.md).
  g.playing_ticks = static_cast<int>(std::lround(normal(rng, 500, 25, 450, 550)));
  g.n_teams = 20;
  g.max_stores_per_team = 2;
  g.auction = AuctionStrategy::Sequential;
  g.demand_per_customer = std::round(normal(rng, 1.5, 0.25, 0.8, 2.5) * 100) / 100;
  g.elasticity_k = std::round(normal(rng, 3.0, 0.4, 2.0, 4.5) * 100) / 100;
  g.cancel_penalty_pct = static_cast<int>(std::lround(normal(rng, 20, 8, 0, 60)));
  g.initial_rating = std::round(normal(rng, 3.0, 0.3, 2.0, 4.0) * 10) / 10;
  return g;
}

}  // namespace spice
