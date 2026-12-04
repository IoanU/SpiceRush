// M2 rival zoo: each opponent does what its name promises, deterministically.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include "doctest.h"

#include "registry.hpp"

using namespace spice;

namespace {
MapSpec tiny_map() {
  MapSpec m;
  m.zones = {{1, 1000}, {2, 600}};
  m.stores = {{11, 200, {1}}, {12, 200, {1}}, {13, 150, {2}}, {14, 150, {1, 2}}};
  m.suppliers = {{1, 10, 500}, {2, 12, 500}, {3, 14, 500}};
  return m;
}
AuctionObs aobs(const MapSpec& m, int owned, int rounds_left, int64_t cash = 100000) {
  AuctionObs o{};
  o.store_index = 0;
  o.leader = -1;
  o.cash = cash;
  o.owned = owned;
  o.rounds_left = rounds_left;
  o.my_team = 0;
  o.n_teams = 4;
  o.max_stores_per_team = 2;
  o.map = &m;
  o.closed_winner.assign(m.stores.size(), -2);
  o.closed_price.assign(m.stores.size(), 0);
  return o;
}
TickObs tobs(const MapSpec& m, int tick = 0) {
  TickObs o{};
  o.tick = tick;
  o.cash = 60000;
  o.my_team = 0;
  o.max_contract_duration = 5;
  o.map = &m;
  o.store_owner = {0, 1, -1, -1};
  o.store_rating = {3.0, 3.0, 3.0, 3.0};
  o.supplier_used = {0, 0, 0};
  o.team_score = {60000, 70000};
  o.team_revenue = {0, 0};
  o.team_balance = {60000, 70000};
  o.my_stores = {{11, 3.0, 0, 200, -1}};
  return o;
}
}  // namespace

TEST_CASE("every zoo policy is registered and plays a tick") {
  const MapSpec m = tiny_map();
  for (const char* n : {"zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"}) {
    auto p = make_policy(n);
    CHECK(std::string(p->name()) == n);
    p->reset(3, 0);
    CHECK(p->bid_cap(aobs(m, 0, 5)) >= 0);
    TickAction a;
    p->on_tick(tobs(m), a);
    for (const auto& o : a.orders) CHECK(o.duration <= 5);
  }
}

TEST_CASE("aggressive outbids baseline; passive stops at one store") {
  const MapSpec m = tiny_map();
  auto base = make_policy("baseline"), agg = make_policy("zoo_aggressive"), pas = make_policy("zoo_passive");
  for (auto* p : {base.get(), agg.get(), pas.get()}) p->reset(1, 0);
  CHECK(agg->bid_cap(aobs(m, 0, 10)) > base->bid_cap(aobs(m, 0, 10)));
  CHECK(pas->bid_cap(aobs(m, 0, 10)) < base->bid_cap(aobs(m, 0, 10)));
  CHECK(pas->bid_cap(aobs(m, 1, 10)) == 0);
  CHECK(base->bid_cap(aobs(m, 1, 10)) > 0);
}

TEST_CASE("undercut / premium post their fixed fraction of R") {
  const MapSpec m = tiny_map();
  const double R = 3.0 * 12.0;  // prior k x average supplier price
  for (auto [name, frac] : {std::pair{"zoo_undercut", 0.4}, std::pair{"zoo_premium", 0.85}}) {
    auto p = make_policy(name);
    p->reset(1, 0);
    TickAction a;
    p->on_tick(tobs(m), a);
    REQUIRE(a.prices.size() == 1);
    CHECK(a.prices[0].price == static_cast<int>(frac * R));
  }
}

TEST_CASE("zoo_go bids once, then never; one contract with the first supplier; prices once") {
  const MapSpec m = tiny_map();
  auto p = make_policy("zoo_go");
  p->reset(1, 0);
  CHECK(p->bid_cap(aobs(m, 0, 10)) == 30000);
  CHECK(p->bid_cap(aobs(m, 0, 9)) == 0);
  TickAction a;
  TickObs o = tobs(m);
  p->on_tick(o, a);
  REQUIRE(a.orders.size() == 1);
  CHECK(a.orders[0].supplier_id == 1);
  CHECK(a.orders[0].qty_per_tick == 60);
  CHECK(a.prices.empty());  // naive.go prices a store only once it has a contract
  o.my_contracts.push_back({1, 1, 11, 60, 10, 5, 0, -1, false});
  TickAction b;
  p->on_tick(o, b);
  CHECK(b.orders.empty());
  REQUIRE(b.prices.size() == 1);
  CHECK(b.prices[0].price == 12);  // 10 x 1.2
  TickAction c;
  p->on_tick(o, c);
  CHECK(c.prices.empty());
}

TEST_CASE("zoo_random is legal and reproducible per seed") {
  const MapSpec m = tiny_map();
  auto a = make_policy("zoo_random"), b = make_policy("zoo_random");
  a->reset(42, 1);
  b->reset(42, 1);
  for (int t = 0; t < 20; ++t) {
    TickAction x, y;
    a->on_tick(tobs(m, t), x);
    b->on_tick(tobs(m, t), y);
    REQUIRE(x.prices.size() == y.prices.size());
    for (size_t i = 0; i < x.prices.size(); ++i) {
      CHECK(x.prices[i].price == y.prices[i].price);
      CHECK(x.prices[i].price >= 10);
      CHECK(x.prices[i].price <= 36);
    }
    for (const auto& o : x.orders) {
      CHECK(o.duration >= 2);
      CHECK(o.duration <= 5);
      CHECK(o.qty_per_tick >= 5);
    }
  }
  CHECK(a->bid_cap(aobs(m, 0, 0)) > 0);  // last round with no store: always bids
}
