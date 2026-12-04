// Engine core tests (X1): manual examples, auction rules, conservation, determinism, full games.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include "doctest.h"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <map>
#include <memory>
#include <numeric>

#include "econ.hpp"
#include "engine_internal.hpp"
#include "json.hpp"
#include "registry.hpp"
#include "script_policy.hpp"
#include "spice/api.hpp"

using namespace spice;
using detail::ScriptPolicy;
using nlohmann::json;

namespace {
// Tiny map: one zone, `n_stores` single-zone stores, one supplier.
MapSpec tiny_map(int n_stores, int shelf, int sup_price, int sup_cap, int pop = 200) {
  MapSpec m;
  m.zones.push_back({1, pop});
  for (int i = 0; i < n_stores; ++i) m.stores.push_back({i + 1, shelf, {1}});
  m.suppliers.push_back({1, sup_price, sup_cap});
  return m;
}

struct Owned {
  std::vector<std::unique_ptr<Policy>> p;
  std::vector<Policy*> raw;
  void add(std::unique_ptr<Policy> x) { raw.push_back(x.get()); p.push_back(std::move(x)); }
};

// Test-only trading policy: bids, prices, keeps shelves stocked, cancels sometimes.
class Trader final : public Policy {
 public:
  const char* name() const override { return "test_trader"; }
  void reset(uint64_t seed, int team) override { seed_ = seed; team_ = team; }
  int64_t bid_cap(const AuctionObs& o) override {
    if (o.owned >= o.max_stores_per_team) return 0;
    return 3000 + 500 * team_ + static_cast<int64_t>((seed_ >> (o.store_index % 32)) % 2000);
  }
  void on_tick(const TickObs& o, TickAction& out) override {
    const auto& sups = o.map->suppliers;
    for (const auto& s : o.my_stores) {
      int want = 30 + 3 * team_;
      if (s.price != want) out.prices.push_back({s.store_id, want});
      if (s.inventory < s.shelf_capacity / 2) {
        const auto& k = sups[(o.tick + team_) % sups.size()];
        out.orders.push_back({k.id, s.store_id, std::max(1, s.shelf_capacity / 5), k.price + team_,
                              o.max_contract_duration});
      }
    }
    if (o.my_contracts.size() > 6) out.cancel_ids.push_back(o.my_contracts.front().id);
  }

 private:
  uint64_t seed_ = 0;
  int team_ = 0;
};

const StoreTickRow* row(const GameResult& r, int tick, int store_index) {
  for (const auto& t : r.ticks)
    if (t.tick == tick && t.store_index == store_index) return &t;
  return nullptr;
}
}  // namespace

TEST_CASE("default map matches the server YAMLs") {
  MapSpec m = default_map();
  CHECK(m.zones.size() == 8);
  CHECK(m.stores.size() == 24);
  REQUIRE(m.suppliers.size() == 7);
  int cap = 0, lo = 1 << 30, hi = 0;
  for (auto& s : m.suppliers) { cap += s.capacity; lo = std::min(lo, s.price); hi = std::max(hi, s.price); }
  CHECK(cap == 5027);
  CHECK(lo == 18);
  CHECK(hi == 24);
  CHECK(m.zones[0].population == 450);
  // Malachite Salt Shop (last store) serves Sandsong Ridge (1) and Flint Ridge (2)
  CHECK(m.stores[23].shelf_capacity == 440);
  CHECK(m.stores[23].zones == std::vector<int>{1, 2});
  for (auto& s : m.stores) CHECK(!s.zones.empty());
}

TEST_CASE("refund examples (manual + slides)") {
  using detail::contract_refund;
  CHECK(contract_refund(50, 10, 5, 15, 11, 13, 20) == 1200);
  CHECK(contract_refund(50, 10, 5, 15, -1, 12, 20) == 2000);
  CHECK(contract_refund(50, 10, 5, 15, -1, 15, 20) == 0);
  CHECK(contract_refund(10, 10, 10, 20, -1, 3, 20) == 800);
  CHECK(contract_refund(10, 10, 10, 20, 5, 10, 20) == 400);
  CHECK(contract_refund(333, 3, 1, 10, -1, 1, 20) == 800);  // penalty floor
  CHECK(detail::max_contract_duration(50, 0.1) == 5);
  CHECK(detail::max_contract_duration(1800, 0.1) == 180);
  CHECK(detail::max_contract_duration(5, 0.1) == 1);
}

TEST_CASE("shared-shelf allocation: 7 units over demand 40/60 -> 3/4") {
  int d[2] = {40, 60}, out[2];
  detail::allocate_stock(7, d, 2, out);
  CHECK(out[0] == 3);
  CHECK(out[1] == 4);
  int e[3] = {1, 1, 1}, o3[3];
  detail::allocate_stock(2, e, 3, o3);  // ties -> lower index
  CHECK(o3[0] == 1);
  CHECK(o3[1] == 1);
  CHECK(o3[2] == 0);
}

TEST_CASE("rating worked example 3.013889 / 2.981778") {
  MapSpec m = tiny_map(2, 1000, 20, 100, 200);
  detail::ShopWorld w;
  w.build(m);
  w.owned = {1, 1};
  w.rating = {3.0, 3.0};
  w.price = {20, 40};
  w.stock = {80, 50};
  w.shop(20.0, detail::EconParams{});
  CHECK(w.slot_cust[0] == 100);
  CHECK(w.slot_pool[0] == 150);
  CHECK(w.will_total[0] == 100);
  CHECK(w.will_total[1] == 50);
  CHECK(w.sold_total[0] == 80);
  CHECK(w.sold_total[1] == 50);
  CHECK(w.revenue[0] == 1600);
  CHECK(w.revenue[1] == 2000);
  CHECK(w.rating[0] == doctest::Approx(3.013889).epsilon(1e-6));
  CHECK(w.rating[1] == doctest::Approx(2.981778).epsilon(1e-6));
  CHECK(w.stock[0] == 0);
  CHECK(w.stock[1] == 0);
}

TEST_CASE("manual contract timing: submit after tick 10, d=5 -> active 11, delivers 12..15") {
  MapSpec m = tiny_map(1, 1000, 50, 1000);
  GameSettings g;
  g.playing_ticks = 20;
  g.max_contract_fraction = 1.0;
  Owned t;
  t.add(std::make_unique<ScriptPolicy>(json::parse(R"({"bids": {"1": 100},
      "prices": [{"tick": 0, "store_id": 1, "price": 1000000}],
      "orders": [{"tick": 10, "supplier_id": 1, "store_id": 1, "qty": 10, "price": 50, "duration": 5}]})")));
  auto r = run_game(m, g, t.raw, 7, true);
  REQUIRE(r.auction.size() == 1);
  CHECK(r.auction[0].winner == 0);
  CHECK(r.auction[0].price == 1);  // lone bidder pays the minimum bid
  for (int tick = 1; tick <= 11; ++tick) CHECK(row(r, tick, 0)->stock_before == 0);
  CHECK(row(r, 12, 0)->stock_before == 10);
  CHECK(row(r, 15, 0)->stock_before == 40);
  CHECK(row(r, 16, 0)->stock_before == 40);  // no 5th delivery
  CHECK(row(r, 20, 0)->sold == 0);           // priced above the reservation price
  // score: cash 100000 - 1 - 2500 + 40 units * cheapest supplier price 50; contract expired
  CHECK(r.scores[0] == 100000 - 1 - 2500 + 40 * 50);
}

TEST_CASE("queued contract expires at endTick without delivery or refund; duration 1 never delivers") {
  MapSpec m = tiny_map(1, 1000, 50, 10);  // supplier capacity 10
  GameSettings g;
  g.playing_ticks = 20;
  g.max_contract_fraction = 1.0;
  Owned t;
  t.add(std::make_unique<ScriptPolicy>(json::parse(R"({"bids": {"1": 100},
      "prices": [{"tick": 0, "store_id": 1, "price": 1000000}],
      "orders": [{"tick": 9, "supplier_id": 1, "store_id": 1, "qty": 10, "price": 60, "duration": 5},
                 {"tick": 10, "supplier_id": 1, "store_id": 1, "qty": 10, "price": 50, "duration": 5},
                 {"tick": 16, "supplier_id": 1, "store_id": 1, "qty": 5, "price": 50, "duration": 1}]})")));
  auto r = run_game(m, g, t.raw, 3, true);
  // first: active 10, delivers 11..14 = 40; second stays QUEUED (capacity freed at 14 is usable
  // at 15 = its endTick) and expires; the 1-tick contract expires before activation.
  CHECK(row(r, 11, 0)->stock_before == 10);
  CHECK(row(r, 14, 0)->stock_before == 40);
  CHECK(row(r, 20, 0)->stock_before == 40);
  CHECK(r.scores[0] == 100000 - 1 - 3000 - 2500 - 250 + 40 * 50);
}

TEST_CASE("queue activates by offeredPrice desc; a smaller lower offer fits when a larger does not") {
  MapSpec m = tiny_map(1, 10000, 10, 100);
  GameSettings g;
  g.playing_ticks = 8;
  g.max_contract_fraction = 1.0;
  Owned t;
  t.add(std::make_unique<ScriptPolicy>(json::parse(R"({"bids": {"1": 100},
      "prices": [{"tick": 0, "store_id": 1, "price": 1000000}],
      "orders": [{"tick": 0, "supplier_id": 1, "store_id": 1, "qty": 60, "price": 10, "duration": 3},
                 {"tick": 0, "supplier_id": 1, "store_id": 1, "qty": 70, "price": 12, "duration": 3},
                 {"tick": 0, "supplier_id": 1, "store_id": 1, "qty": 30, "price": 11, "duration": 3}]})")));
  auto r = run_game(m, g, t.raw, 3, true);
  // tick 1: 70@12 activates, 60@10 does not fit (30 left), 30@11 fits -> 100 units/tick at 2, 3
  CHECK(row(r, 2, 0)->stock_before == 100);
  CHECK(row(r, 3, 0)->stock_before == 200);
  CHECK(row(r, 4, 0)->stock_before == 200);
}

TEST_CASE("replay hooks (X5): equal-price queue order follows tie_key across teams; team_ticks trace") {
  // two teams, one store each, same supplier and price; capacity fits only one contract
  MapSpec m = tiny_map(2, 10000, 10, 100);
  GameSettings g;
  g.playing_ticks = 4;
  g.max_contract_fraction = 1.0;
  for (int64_t key_a : {1, 3}) {  // team A's real contract id 1 (first) or 3 (after B's id 2)
    Owned t;
    t.add(std::make_unique<ScriptPolicy>(json::parse(
        R"({"bids": {"1": 2, "2": 1}, "prices": [{"tick": 0, "store_id": 1, "price": 1000000}],
            "orders": [{"tick": 0, "supplier_id": 1, "store_id": 1, "qty": 80, "price": 10, "duration": 3, "key": )" +
        std::to_string(key_a) + "}]}")));
    t.add(std::make_unique<ScriptPolicy>(json::parse(
        R"({"bids": {"1": 1, "2": 2}, "prices": [{"tick": 0, "store_id": 2, "price": 1000000}],
            "orders": [{"tick": 0, "supplier_id": 1, "store_id": 2, "qty": 80, "price": 10, "duration": 3, "key": 2}]})")));
    auto r = run_game(m, g, t.raw, 5, true);
    const int winner = key_a == 1 ? 0 : 1;  // the lower key activates, the other expires queued
    CHECK(row(r, 2, winner)->stock_before == 80);
    CHECK(row(r, 2, 1 - winner)->stock_before == 0);
    REQUIRE(r.team_ticks.size() == static_cast<size_t>((g.playing_ticks + 1) * 2));
    CHECK(r.team_ticks.front().tick == 0);
    CHECK(r.team_ticks.back().tick == g.playing_ticks);
    for (const auto& tt : r.team_ticks)
      if (tt.tick == g.playing_ticks) CHECK(tt.score == r.scores[tt.team]);
  }
}

TEST_CASE("replay hooks (X5): forced SEQUENTIAL auction order") {
  MapSpec m = tiny_map(3, 100, 10, 100);
  GameSettings g;
  g.playing_ticks = 2;
  g.max_stores_per_team = 1;
  g.auction_order = {3, 1, 2};
  Owned t;
  t.add(std::make_unique<ScriptPolicy>(json::parse(R"({"default_bid": 9000})")));
  t.add(std::make_unique<ScriptPolicy>(json::parse(R"({"default_bid": 5000})")));
  auto r = run_game(m, g, t.raw, 11, false);
  REQUIRE(r.auction.size() == 3);
  CHECK(r.auction[0].store_index == 2);  // store id 3 first
  CHECK(r.auction[1].store_index == 0);
  CHECK(r.auction[2].store_index == 1);
  CHECK(r.auction[0].winner == 0);
  CHECK(r.auction[1].winner == 1);
}

TEST_CASE("shelf overflow is discarded") {
  MapSpec m = tiny_map(1, 25, 10, 100);
  GameSettings g;
  g.playing_ticks = 8;
  g.max_contract_fraction = 1.0;
  Owned t;
  t.add(std::make_unique<ScriptPolicy>(json::parse(R"({"bids": {"1": 100},
      "prices": [{"tick": 0, "store_id": 1, "price": 1000000}],
      "orders": [{"tick": 0, "supplier_id": 1, "store_id": 1, "qty": 10, "price": 10, "duration": 5}]})")));
  auto r = run_game(m, g, t.raw, 3, true);
  CHECK(row(r, 2, 0)->stock_before == 10);
  CHECK(row(r, 3, 0)->stock_before == 20);
  CHECK(row(r, 4, 0)->stock_before == 25);
  CHECK(row(r, 5, 0)->stock_before == 25);
}

TEST_CASE("cancel of an ACTIVE contract refunds per the formula and frees capacity") {
  MapSpec m = tiny_map(1, 10000, 50, 10);
  GameSettings g;
  g.playing_ticks = 20;
  g.max_contract_fraction = 1.0;
  Owned t;
  // submitted at 10 -> active 11; cancelled after tick 13 -> refund 1200 (manual example)
  t.add(std::make_unique<ScriptPolicy>(json::parse(R"({"bids": {"1": 100},
      "prices": [{"tick": 0, "store_id": 1, "price": 1000000}],
      "orders": [{"tick": 10, "supplier_id": 1, "store_id": 1, "qty": 10, "price": 50, "duration": 5},
                 {"tick": 13, "supplier_id": 1, "store_id": 1, "qty": 10, "price": 50, "duration": 2}],
      "cancels": [{"tick": 13, "nth": 0}]})")));
  auto r = run_game(m, g, t.raw, 3, true);
  CHECK(row(r, 13, 0)->stock_before == 20);  // delivered 12, 13
  // second contract activates at 14 (capacity freed by the cancel), delivers at 15
  CHECK(row(r, 15, 0)->stock_before == 30);
  CHECK(r.scores[0] == 100000 - 1 - 2500 + 1200 - 1000 + 30 * 50);
}

TEST_CASE("sequential auction: winner pays second cap + increment; store cap respected") {
  MapSpec m = tiny_map(3, 100, 10, 100);
  GameSettings g;
  g.playing_ticks = 2;
  g.max_stores_per_team = 1;
  Owned t;
  t.add(std::make_unique<ScriptPolicy>(json::parse(R"({"default_bid": 9000})")));
  t.add(std::make_unique<ScriptPolicy>(json::parse(R"({"default_bid": 5000})")));
  auto r = run_game(m, g, t.raw, 11, false);
  REQUIRE(r.auction.size() == 3);
  // first round: 0 beats 1 and pays 5001; then 0 is capped, 1 wins the next alone for 1
  CHECK(r.auction[0].winner == 0);
  CHECK(r.auction[0].price == 5001);
  CHECK(r.auction[1].winner == 1);
  CHECK(r.auction[1].price == 1);
  CHECK(r.auction[2].winner == -1);
  CHECK(r.stores_won == std::vector<int>{1, 1});
  CHECK(r.scores[0] == 100000 - 5001);
}

TEST_CASE("zone-parallel: batches, close order by high bid, fallback to the next bidder") {
  MapSpec dm = default_map();
  auto batches = detail::zone_parallel_batches(dm);
  int total = 0;
  for (auto& b : batches) { CHECK(b.size() >= 2); total += static_cast<int>(b.size()); }
  CHECK(total == 24);

  MapSpec m = tiny_map(2, 100, 10, 100);
  GameSettings g;
  g.playing_ticks = 2;
  g.max_stores_per_team = 1;
  g.auction = AuctionStrategy::ZoneParallel;
  Owned t;
  t.add(std::make_unique<ScriptPolicy>(json::parse(R"({"bids": {"1": 9000, "2": 9500}})")));
  t.add(std::make_unique<ScriptPolicy>(json::parse(R"({"bids": {"1": 8000}})")));
  t.add(std::make_unique<ScriptPolicy>(json::parse(R"({"bids": {"2": 7000}})")));
  auto r = run_game(m, g, t.raw, 5, false);
  REQUIRE(r.auction.size() == 2);
  // store 1 (high 8001) closes before store 2 (high 7001)
  CHECK(r.auction[0].store_index == 0);
  CHECK(r.auction[0].winner == 0);
  CHECK(r.auction[0].price == 8001);
  CHECK(r.auction[1].store_index == 1);
  CHECK(r.auction[1].winner == 2);  // team 0 is capped -> FALLBACK to team 2 at its own bid
  CHECK(r.auction[1].price == 7000);
}

TEST_CASE("full games: conservation of goods and money, determinism") {
  MapSpec m = default_map();
  GameSettings g;
  for (auto strat : {AuctionStrategy::Sequential, AuctionStrategy::ZoneParallel}) {
    g.auction = strat;
    std::vector<std::unique_ptr<Policy>> own;
    std::vector<Policy*> teams;
    for (int i = 0; i < 6; ++i) { own.push_back(std::make_unique<Trader>()); teams.push_back(own.back().get()); }
    auto a = run_game(m, g, teams, 42, true);
    auto b = run_game(m, g, teams, 42, true);
    CHECK(a.scores == b.scores);
    CHECK(a.store_profit == b.store_profit);
    REQUIRE(a.ticks.size() == b.ticks.size());
    for (size_t i = 0; i < a.ticks.size(); ++i) {
      CHECK(a.ticks[i].sold == b.ticks[i].sold);
      CHECK(a.ticks[i].rating_after == b.ticks[i].rating_after);
    }
    // goods: per store, stock evolves only by deliveries (>= 0, within shelf) and sales
    std::map<int, int> prev_after;  // store -> stock after last shop
    int64_t sold_total = 0;
    for (const auto& t : a.ticks) {
      CHECK(t.sold <= t.stock_before);
      CHECK(t.sold <= t.willing);
      CHECK(t.willing <= static_cast<int>(std::llround(t.customers * g.demand_per_customer)) + 1);
      CHECK(t.stock_before <= m.stores[t.store_index].shelf_capacity);
      int before = prev_after.count(t.store_index) ? prev_after[t.store_index] : 0;
      CHECK(t.stock_before >= before);  // deliveries only add
      prev_after[t.store_index] = t.stock_before - t.sold;
      sold_total += t.sold;
    }
    CHECK(sold_total > 0);
    // money: score = start - auction price + sum of own stores' value added
    std::vector<int64_t> paid(teams.size(), 0), value(teams.size(), 0);
    for (const auto& r : a.auction)
      if (r.winner >= 0) { paid[r.winner] += r.price; value[r.winner] += a.store_profit[r.store_index]; }
    for (size_t i = 0; i < teams.size(); ++i) CHECK(a.scores[i] == g.starting_cash - paid[i] + value[i]);
    auto c = run_game(m, g, teams, 43, false);
    CHECK(c.scores.size() == teams.size());
  }
}

TEST_CASE("50-tick game with 4 fixed policies: every team with a store has score > 0") {
  MapSpec m = default_map();
  GameSettings g;
  std::vector<std::unique_ptr<Policy>> own;
  std::vector<Policy*> teams;
  for (int i = 0; i < 4; ++i) { own.push_back(make_policy("fixed")); teams.push_back(own.back().get()); }
  auto r = run_game(m, g, teams, 1, false);
  REQUIRE(r.scores.size() == 4);
  for (int i = 0; i < 4; ++i)
    if (r.stores_won[i] > 0) CHECK(r.scores[i] > 0);
  CHECK(std::accumulate(r.stores_won.begin(), r.stores_won.end(), 0) >= 1);
}

TEST_CASE("throughput: Default map, 8 fixed policies, 50 ticks (single thread)") {
  MapSpec m = default_map();
  GameSettings g;
  std::vector<std::unique_ptr<Policy>> own;
  std::vector<Policy*> teams;
  for (int i = 0; i < 8; ++i) { own.push_back(make_policy("fixed")); teams.push_back(own.back().get()); }
  const int n = 2000;
  int64_t sink = 0;
  auto t0 = std::chrono::steady_clock::now();
  for (int i = 0; i < n; ++i) sink += run_game(m, g, teams, static_cast<uint64_t>(i), false).scores[0];
  double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
  std::printf("[throughput] fixed x8: %.0f games/s (%d games, %.3f s, sink %lld)\n", n / sec, n, sec,
              static_cast<long long>(sink));
  own.clear();
  teams.clear();
  for (int i = 0; i < 8; ++i) { own.push_back(std::make_unique<Trader>()); teams.push_back(own.back().get()); }
  t0 = std::chrono::steady_clock::now();
  for (int i = 0; i < n; ++i) sink += run_game(m, g, teams, static_cast<uint64_t>(i), false).scores[0];
  sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
  std::printf("[throughput] trader x8: %.0f games/s (%d games, %.3f s)\n", n / sec, n, sec);
  CHECK(sec > 0);
}
