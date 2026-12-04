#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include <algorithm>
#include <vector>
#include <set>

#include "doctest.h"
#include "spice/api.hpp"

using namespace spice;

TEST_CASE("generated maps are always valid (Las Vegas)") {
  for (uint64_t seed = 1; seed <= 2000; ++seed) {
    int players = 6 + static_cast<int>(seed % 15);
    MapSpec m = generate_map(seed, players);
    REQUIRE(m.stores.size() == static_cast<size_t>(players * 3));
    REQUIRE(m.zones.size() >= 2);
    REQUIRE(m.suppliers.size() >= 3);
    REQUIRE(m.suppliers.size() <= 12);
    std::vector<int> per_zone(m.zones.size() + 1, 0);
    for (const auto& s : m.stores) {
      REQUIRE(!s.zones.empty());
      REQUIRE(s.zones.size() <= 4);
      REQUIRE(std::set<int>(s.zones.begin(), s.zones.end()).size() == s.zones.size());
      REQUIRE(s.shelf_capacity >= 100);
      for (int z : s.zones) per_zone.at(z)++;
    }
    for (size_t z = 1; z < per_zone.size(); ++z) REQUIRE(per_zone[z] >= 2);  // no monopoly zone
    int lo = 1 << 30, hi = 0;
    for (const auto& sp : m.suppliers) {
      REQUIRE(sp.price >= 1);
      REQUIRE(sp.capacity > 0);
      lo = std::min(lo, sp.price);
      hi = std::max(hi, sp.price);
    }
    REQUIRE(hi > lo);
  }
}

TEST_CASE("8 players resembles the Default map") {
  long pop = 0, cap = 0;
  int n = 200;
  for (uint64_t seed = 1; seed <= static_cast<uint64_t>(n); ++seed) {
    MapSpec m = generate_map(seed, 8);
    CHECK(m.stores.size() == 24);
    CHECK(m.zones.size() >= 5);
    CHECK(m.zones.size() <= 14);
    for (const auto& z : m.zones) pop += z.population;
    for (const auto& s : m.suppliers) cap += s.capacity;
  }
  double mean_pop = double(pop) / n, mean_cap = double(cap) / n;
  CHECK(mean_pop > 2300);  // 8 × 335 = 2680 ± variation
  CHECK(mean_pop < 3100);
  CHECK(mean_cap > 4000);  // Default map: 5 027
  CHECK(mean_cap < 6500);
}

TEST_CASE("deterministic by seed") {
  MapSpec a = generate_map(42, 10), b = generate_map(42, 10);
  REQUIRE(a.stores.size() == b.stores.size());
  for (size_t i = 0; i < a.stores.size(); ++i) {
    CHECK(a.stores[i].shelf_capacity == b.stores[i].shelf_capacity);
    CHECK(a.stores[i].zones == b.stores[i].zones);
  }
  GameSettings s1 = sample_settings(7), s2 = sample_settings(7);
  CHECK(s1.playing_ticks == s2.playing_ticks);
  CHECK(s1.demand_per_customer == s2.demand_per_customer);
}

TEST_CASE("settings priors stay in range") {
  double ticks = 0;
  for (uint64_t seed = 1; seed <= 5000; ++seed) {
    GameSettings g = sample_settings(seed);
    CHECK(g.playing_ticks >= 450);   // organizers: "around 500"
    CHECK(g.playing_ticks <= 550);
    CHECK(g.n_teams == 20);
    CHECK(g.max_stores_per_team == 2);
    CHECK(g.demand_per_customer >= 0.8);
    CHECK(g.demand_per_customer <= 2.5);
    CHECK(g.elasticity_k >= 2.0);
    CHECK(g.elasticity_k <= 4.5);
    CHECK(g.cancel_penalty_pct >= 0);
    CHECK(g.cancel_penalty_pct <= 60);
    ticks += g.playing_ticks;
  }
  CHECK(ticks / 5000 > 495);
  CHECK(ticks / 5000 < 505);
}

TEST_CASE("two-zone stores get Default-sized shelves") {
  // Default map: two-zone shelves 310-440, like one-zone ones (regression: they were summed over zones)
  std::vector<int> two;
  for (uint64_t seed = 1; seed <= 300; ++seed)
    for (const auto& s : spice::generate_map(seed, 8).stores)
      if (s.zones.size() == 2) two.push_back(s.shelf_capacity);
  REQUIRE(two.size() > 100);
  std::sort(two.begin(), two.end());
  CHECK(two[two.size() / 2] <= 450);
  CHECK(two[two.size() * 95 / 100] <= 600);
}

TEST_CASE("parameters vary per map around the Default map (normal priors)") {
  int stores = 0, multi = 0, three_plus = 0, sup_lo = 99, sup_hi = 0;
  double per_zone = 0;
  const int n = 2000;
  for (uint64_t seed = 1; seed <= static_cast<uint64_t>(n); ++seed) {
    MapSpec m = generate_map(seed, 8);
    for (const auto& s : m.stores) { ++stores; multi += s.zones.size() > 1; three_plus += s.zones.size() > 2; }
    per_zone += double(m.stores.size()) / m.zones.size();
    sup_lo = std::min<int>(sup_lo, m.suppliers.size());
    sup_hi = std::max<int>(sup_hi, m.suppliers.size());
  }
  const double multi_frac = double(multi) / stores;
  CHECK(multi_frac > 0.15);   // centred on the Default map's 5 of 24 (0.21)
  CHECK(multi_frac < 0.30);
  CHECK(three_plus > 0);      // 3- and 4-zone stores happen, rarely
  CHECK(double(three_plus) / stores < 0.05);
  CHECK(per_zone / n > 2.5);  // Default map: 24 stores in 8 zones = 3
  CHECK(per_zone / n < 3.6);
  CHECK(sup_lo < 7);
  CHECK(sup_hi > 7);
}

TEST_CASE("supplier capacity is proportional to price, as on the Default map") {
  for (uint64_t seed = 1; seed <= 500; ++seed) {
    MapSpec m = generate_map(seed, 20, 2);
    double mean = 0;
    for (const auto& sp : m.suppliers) mean += double(sp.capacity) / sp.price;
    mean /= m.suppliers.size();
    for (const auto& sp : m.suppliers) {
      CHECK(double(sp.capacity) / sp.price > mean * 0.65);
      CHECK(double(sp.capacity) / sp.price < mean * 1.35);
    }
  }
}
