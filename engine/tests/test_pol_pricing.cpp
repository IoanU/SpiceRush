// M3c: pricing P2 (MPC with rating dynamics) — falls back to P1 where it cannot pay, acts with rivals.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include "doctest.h"

#include "registry.hpp"

using namespace spice;

namespace {
MapSpec m2() {
  MapSpec m;
  m.zones = {{1, 800}};
  m.stores = {{11, 600, {1}}, {12, 600, {1}}};
  m.suppliers = {{1, 10, 5000}, {2, 12, 5000}, {3, 14, 5000}};
  return m;
}
TickObs obs(const MapSpec& m, int tick, bool rival, int64_t cash) {
  TickObs o{};
  o.tick = tick;
  o.cash = cash;
  o.my_team = 0;
  o.max_contract_duration = 5;
  o.map = &m;
  o.store_owner = {0, rival ? 1 : -1};
  o.store_rating = {3.0, 3.0};
  o.supplier_used = {0, 0, 0};
  o.team_score = {cash, cash};
  o.team_revenue = {0, 0};
  o.team_balance = {cash, cash};
  o.my_stores = {{11, 3.0, 300, 600, 40}};  // stock on the shelf, priced
  return o;
}
int price_of(Policy& p, const TickObs& o) {
  TickAction a;
  p.on_tick(o, a);
  return a.prices.empty() ? o.my_stores[0].price : a.prices[0].price;
}
}  // namespace

TEST_CASE("P2 equals P1 without a rival in the store's zones (rating cannot change the split)") {
  const MapSpec m = m2();
  auto p1 = make_policy("baseline", R"({"explore_ticks": 0})");
  auto p2 = make_policy("pricing_p2", R"({"explore_ticks": 0})");
  p1->reset(1, 0);
  p2->reset(1, 0);
  for (int t = 0; t < 5; ++t) CHECK(price_of(*p2, obs(m, t, false, 500000)) == price_of(*p1, obs(m, t, false, 500000)));
}

TEST_CASE("P2 plans with a rival and stays within (unit cost, R)") {
  const MapSpec m = m2();
  auto p2 = make_policy("pricing_p2", R"({"explore_ticks": 0, "p2_rating_scale": 0.5})");
  p2->reset(1, 0);
  const int pr = price_of(*p2, obs(m, 3, true, 500000));
  CHECK(pr > 10);
  CHECK(pr < 36);  // R = 3 x 12
  std::vector<std::pair<std::string, double>> ex;
  p2->explain(ex);
  double mpc = 0;
  for (auto& [k, v] : ex)
    if (k == "p2_mpc_decisions") mpc = v;
  CHECK(mpc >= 1);
}

TEST_CASE("P2 strong rating effect -> undercuts P1; liquidity guard -> back to P1 when cash is short") {
  const MapSpec m = m2();
  auto p1 = make_policy("baseline", R"({"explore_ticks": 0})");
  auto rich = make_policy("pricing_p2", R"({"explore_ticks": 0, "p2_rating_scale": 2.0})");
  auto poor = make_policy("pricing_p2", R"({"explore_ticks": 0, "p2_rating_scale": 2.0})");
  for (auto* p : {p1.get(), rich.get(), poor.get()}) p->reset(1, 0);
  const int base = price_of(*p1, obs(m, 3, true, 500000));
  CHECK(price_of(*rich, obs(m, 3, true, 500000)) < base);
  CHECK(price_of(*poor, obs(m, 3, true, 3000)) == price_of(*p1, obs(m, 3, true, 3000)));
}

TEST_CASE("P3: registered, deterministic per seed, prices inside (unit cost, R)") {
  const MapSpec m = m2();
  auto a = make_policy("pricing_p3", R"({"explore_ticks": 0, "p3_thompson": true})");
  auto b = make_policy("pricing_p3", R"({"explore_ticks": 0, "p3_thompson": true})");
  a->reset(5, 0);
  b->reset(5, 0);
  for (int t = 0; t < 12; ++t) {
    TickObs o = obs(m, t, true, 500000);
    o.my_stores[0].inventory = 100 + 10 * (t % 3);  // leftovers -> uncensored observations
    const int pa = price_of(*a, o), pb = price_of(*b, o);
    CHECK(pa == pb);
    CHECK(pa > 10);
    CHECK(pa < 36);
  }
}
