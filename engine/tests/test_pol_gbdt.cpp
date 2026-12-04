// M5: exported GBDT reproduces LightGBM's own predictions; features match the Python builder;
// latency per call.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include "doctest.h"

#include <chrono>
#include <cmath>

#include "gbdt.hpp"
#include "registry.hpp"
#include "test_pol_gbdt_vectors.hpp"

using namespace spice;

TEST_CASE("exported trees == LightGBM predictions on held-out rows") {
  REQUIRE(kGbdtVectors.size() >= 100);
  double worst = 0;
  for (const auto& v : kGbdtVectors) {
    const double p = gbdt::predict(v.id, v.x.data());
    worst = std::max(worst, std::abs(p - v.y) / std::max(1.0, std::abs(v.y)));
  }
  MESSAGE("max relative error vs LightGBM: " << worst);
  CHECK(worst < 1e-9);
}

TEST_CASE("latency per prediction (150 trees x 15 leaves)") {
  const auto& x = kGbdtVectors[0].x;
  volatile double sink = 0;
  const int n = 20000;
  const auto t0 = std::chrono::steady_clock::now();
  for (int i = 0; i < n; ++i) sink = sink + gbdt::predict(gbdt::ModelId::profit_per_tick, x.data());
  const double us = std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - t0).count() / n;
  MESSAGE("profit_per_tick: " << us << " us per call");
  CHECK(us < 50.0);
}

TEST_CASE("store_features on a hand-made map") {
  MapSpec m;
  m.zones = {{1, 1000}, {2, 600}};
  m.stores = {{11, 200, {1}}, {12, 300, {1, 2}}, {13, 150, {}}};
  m.suppliers = {{1, 10, 500}, {2, 14, 300}};
  AuctionObs o{};
  o.map = &m;
  o.n_teams = 4;
  o.max_stores_per_team = 2;
  o.closed_winner = {0, -2, -2};
  const auto f = gbdt::store_features(o, 1);
  CHECK(f[0] == 300);                         // shelf
  CHECK(f[1] == 2);                           // n_zones
  CHECK(f[2] == 1600);                        // zone_pop_sum
  CHECK(f[6] == doctest::Approx(500 + 600));  // pop_per_store: 1000/2 + 600/1
  CHECK(f[9] == 2);                           // n_zone_stores
  CHECK(f[14] == doctest::Approx(4.0));       // scarcity 4*2/2
  CHECK(f[15] == 12);                         // avg_w
  CHECK(f[19] == doctest::Approx(1.0));       // order_frac: 1 closed / (2-1)
  auto a3 = make_policy("auction_a3");
  a3->reset(1, 0);
  o.store_index = 1;
  o.cash = 100000;
  o.rounds_left = 1;
  o.owned = 0;
  CHECK(a3->bid_cap(o) >= 0);
}
