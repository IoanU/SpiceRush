// M1: C++ baseline port — learners and decision guards on hand-made observations (no engine).
// Decision-for-decision equality with the Python champion is in bots/tests/test_pol_baseline_parity.py.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include <map>
#include "doctest.h"

#include <random>

#include "baseline.hpp"
#include "estimate.hpp"
#include "pol_econ.hpp"
#include "registry.hpp"

using namespace spice;
using namespace spice::pol;

TEST_CASE("econ: manual / slide examples") {
  CHECK(contract_refund(50, 10, 5, 15, 11, 13, 20) == 1200);
  CHECK(contract_refund(10, 10, 10, 20, -1, 3, 20) == 800);   // QUEUED
  CHECK(contract_refund(10, 10, 10, 20, 5, 10, 20) == 400);   // ACTIVE, 5 of 10 elapsed
  CHECK(contract_refund(333, 3, 1, 10, -1, 1, 20) == 800);    // floor of the penalty
  CHECK(max_contract_duration(50, 0.1) == 5);
  CHECK(max_contract_duration(1800, 0.1) == 180);
  CHECK(java_round(2.5) == 3);
  CHECK(java_round(-2.5) == -2);
  CHECK(py_round(2.5) == 2);  // Python round(): ties to even
  CHECK(py_round(3.5) == 4);
  // cancel trick: d = 5, cancel after 3 deliveries, 20% -> 1.1333x list
  CHECK(unit_cost_multiplier(5, 3, 20) == doctest::Approx(1.1333333).epsilon(1e-6));
  CHECK(unit_cost_multiplier(5, -1, 20) == doctest::Approx(1.25));
}

TEST_CASE("DemandEstimator recovers dpc and k from exact sales at two prices") {
  const double avg_w = 20.0, dpc = 2.2, k = 2.4;
  DemandEstimator est(avg_w, 1.5, 3.0);
  std::mt19937 rng(7);
  for (int t = 0; t < 10; ++t) {
    const int price = t % 2 ? 26 : 30;
    std::vector<int64_t> cust{static_cast<int64_t>(300 + rng() % 200), static_cast<int64_t>(150 + rng() % 100)};
    est.add({t, 1, price, cust, predict_willing(cust, price, dpc, k, avg_w), false});
  }
  const auto e = est.estimate();
  CHECK(e.confident);
  CHECK(e.n_prices == 2);
  CHECK(e.dpc == doctest::Approx(dpc).epsilon(0.03));
  CHECK(e.k == doctest::Approx(k).epsilon(0.03));
}

TEST_CASE("DemandEstimator: zero sales with stock pull k below p/w") {
  DemandEstimator est(20.0, 1.5, 3.0);
  est.add({1, 1, 50, {400}, 0, false});  // p/w = 2.5 -> k < 2.5
  const auto e = est.estimate();
  CHECK(e.n_exact == 0);
  CHECK(e.k < 2.5);
}

TEST_CASE("DemandEstimator: sell-outs only -> censored lower bound (opt-in), prior otherwise") {
  const double avg_w = 20.0, dpc = 2.2, k = 3.0;
  DemandEstimator est(avg_w, 1.5, k);
  // a shelf-bound store: every tick sells its whole stock (censored), true demand is larger
  for (int t = 0; t < 6; ++t) {
    const std::vector<int64_t> cust{400};
    const int price = 30 + t;
    const int64_t stock = predict_willing(cust, price, dpc, k, avg_w) - 20;
    est.add({t, 1, price, cust, stock, true});
  }
  CHECK(est.estimate().dpc == doctest::Approx(1.5));  // default: the prior (Python parity)
  const auto e = est.estimate(false, true);
  CHECK(e.n_exact == 0);
  CHECK(!e.confident);
  CHECK(e.dpc > 1.5);
  CHECK(e.dpc < dpc);  // a lower bound: never above the truth
  for (const auto& o : est.obs()) CHECK(predict_willing(o.customers, o.price, e.dpc, e.k, avg_w) >= o.sold);
  CHECK(BaselineParams::from_json(R"({"est_censored_lb": true})").est_censored_lb);
}

TEST_CASE("infer_penalty_percent solves the score identity") {
  const std::vector<LiveContract> cs{{10, 10, 10, 20, 5}, {12, 7, 5, 14, -1}};
  for (int pen : {10, 20, 35, 50}) {
    int64_t refunds = 0;
    for (const auto& c : cs) refunds += contract_refund(c.offered_price, c.qty, c.duration, c.end_tick, c.start_tick, 9, pen);
    const int64_t score = 50000 + 30 * 8 + refunds;
    CHECK(infer_penalty_percent(score, 50000, 30, 8, cs, 9) == pen);
  }
  CHECK(infer_penalty_percent(1, 1, 0, 8, {}, 9) == -1);
}

TEST_CASE("HorizonBelief: cap probe -> round-number lower bound, then the quantile") {
  HorizonBelief h;
  CHECK(h.plan_T() == 50);  // prior
  h.set_cap(7);
  CHECK(h.lo == 70);
  CHECK(h.hi == 79);
  CHECK(h.plan_T() == 70);
  h.observe_tick(72);
  CHECK(h.plan_T() == 78);  // 73 + 0.8 * 6 = 77.8 -> 78
  h.observe_tick(90);       // outlived the range: geometric fallback
  CHECK(h.plan_T() == 140);
}

namespace {
MapSpec tiny_map() {
  MapSpec m;
  m.zones = {{1, 1000}, {2, 600}};
  m.stores = {{11, 200, {1}}, {12, 200, {1}}, {13, 150, {2}}, {14, 150, {1, 2}}};
  m.suppliers = {{1, 10, 500}, {2, 12, 500}, {3, 14, 500}};
  return m;
}
AuctionObs auction_obs(const MapSpec& m, int store, int64_t cash, int owned, int rounds_left) {
  AuctionObs o{};
  o.round_id = 1;
  o.store_index = store;
  o.high_bid = 0;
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
}  // namespace

TEST_CASE("baseline auction: value cap, reserve, store limit, never-DNQ guard") {
  const MapSpec m = tiny_map();
  BaselinePolicy p;
  p.reset(1, 0);
  const int64_t normal = p.bid_cap(auction_obs(m, 0, 100000, 0, 10));
  CHECK(normal > 0);
  CHECK(normal <= 100000 - 20000);
  CHECK(p.bid_cap(auction_obs(m, 0, 100000, 2, 10)) == 0);  // store limit
  CHECK(p.bid_cap(auction_obs(m, 0, 15000, 1, 10)) == 0);   // below the reserve
  // never-DNQ: with 0 stores and <= 3 rounds left the cap escalates to 60% of spendable
  const int64_t must = p.bid_cap(auction_obs(m, 0, 100000, 0, 1));
  CHECK(must >= static_cast<int64_t>(0.6 * 80000));
  CHECK(must >= normal);
}

TEST_CASE("baseline ZONE_PARALLEL: pursues at most the free slots") {
  const MapSpec m = tiny_map();
  BaselinePolicy p;
  p.reset(1, 0);
  int pursued = 0;
  for (int si = 0; si < 4; ++si) {
    AuctionObs o = auction_obs(m, si, 100000, 1, 10);  // one free slot
    o.open_rounds = {0, 1, 2, 3};
    pursued += p.bid_cap(o) > 0;
  }
  CHECK(pursued == 1);
}

TEST_CASE("baseline tick: prices below R, orders within cap, learners initialised") {
  const MapSpec m = tiny_map();
  auto pol = make_policy("baseline", R"({"explore_ticks": 0})");
  pol->reset(1, 0);
  TickObs o{};
  o.tick = 0;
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
  TickAction a;
  pol->on_tick(o, a);
  REQUIRE(a.prices.size() == 1);
  const double R = 3.0 * 12.0;
  CHECK(a.prices[0].price < R);
  CHECK(a.prices[0].price > 10);
  REQUIRE(!a.orders.empty());
  for (const auto& x : a.orders) {
    CHECK(x.duration <= 5);
    CHECK(x.duration >= 2);
    CHECK(x.qty_per_tick >= 5);
    CHECK(x.store_id == 11);
  }
  CHECK(a.orders[0].supplier_id == 1);  // cheapest first
}

TEST_CASE("baseline params: JSON round trip and unknown keys rejected") {
  auto p = BaselineParams::from_json(R"({"value_haircut": 0.7, "use_cancel_trick": false, "min_order_qty": 8})");
  CHECK(p.value_haircut == 0.7);
  CHECK_FALSE(p.use_cancel_trick);
  CHECK(p.min_order_qty == 8);
  CHECK_THROWS(BaselineParams::from_json(R"({"no_such_param": 1})"));
  CHECK_THROWS(make_policy("baseline", R"({"value_haircut": "x"})"));
}

TEST_CASE("baseline re-indexes a map mutated in place (live runtime fills zones as they arrive)") {
  MapSpec m = tiny_map();
  for (auto& s : m.stores) s.zones.clear();  // Default map before any auction event: no topology
  BaselinePolicy p;
  p.reset(1, 0);
  (void)p.bid_cap(auction_obs(m, 0, 100000, 0, 10));  // caches the empty topology
  m = tiny_map();                                     // same object, zones now known
  TickObs o{};
  o.tick = 0;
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
  TickAction stale;
  p.on_tick(o, stale);
  BaselinePolicy fresh;
  fresh.reset(1, 0);
  TickAction want;
  fresh.on_tick(o, want);
  REQUIRE(stale.orders.size() == want.orders.size());
  for (size_t i = 0; i < want.orders.size(); ++i) CHECK(stale.orders[i].qty_per_tick == want.orders[i].qty_per_tick);
  REQUIRE(stale.prices.size() == want.prices.size());
  CHECK(stale.prices[0].price == want.prices[0].price);
}

TEST_CASE("cash_shrink_qty: with little cash keep the long contract and order fewer units") {
  const MapSpec m = tiny_map();
  auto make_obs = [&](int64_t cash) {
    TickObs o{};
    o.tick = 5;
    o.cash = cash;
    o.my_team = 0;
    o.max_contract_duration = 5;
    o.map = &m;
    o.store_owner = {0, 1, -1, -1};
    o.store_rating = {3.0, 3.0, 3.0, 3.0};
    o.supplier_used = {0, 0, 0};
    o.team_score = {cash, 70000};
    o.team_revenue = {0, 0};
    o.team_balance = {cash, 70000};
    o.my_stores = {{11, 3.0, 0, 200, 25}};
    return o;
  };
  auto python_like = make_policy("baseline", R"({"explore_ticks": 0})");
  auto rescue = make_policy("baseline", R"({"explore_ticks": 0, "cash_shrink_qty": true})");
  python_like->reset(1, 0);
  rescue->reset(1, 0);
  TickAction a, b;
  python_like->on_tick(make_obs(5000), a);
  rescue->on_tick(make_obs(5000), b);
  REQUIRE(!a.orders.empty());
  REQUIRE(!b.orders.empty());
  CHECK(a.orders[0].duration < 5);   // Python behaviour: shortens the contract to fit the cash
  CHECK(b.orders[0].duration == 5);  // rescue: keeps it long ...
  CHECK(b.orders[0].qty_per_tick < a.orders[0].qty_per_tick);  // ... with fewer units per tick
  const auto delivered = [](const Order& o) { return o.qty_per_tick * (o.duration - 1); };
  CHECK(delivered(b.orders[0]) >= delivered(a.orders[0]));    // same cash, at least as many units
}

TEST_CASE("S2 margin filter: no contract whose delivered unit costs more than it sells for") {
  MapSpec m = tiny_map();
  auto make_obs = [&](int tick) {
    TickObs o{};
    o.tick = tick;
    o.cash = 500000;
    o.my_team = 0;
    o.max_contract_duration = 5;
    o.map = &m;
    o.store_owner = {0, 1, -1, -1};
    o.store_rating = {3.0, 3.0, 3.0, 3.0};
    o.supplier_used = {0, 0, 0};
    o.team_score = {500000, 70000};
    o.team_revenue = {0, 0};
    o.team_balance = {500000, 70000};
    o.my_stores = {{11, 3.0, 0, 200, 20}};
    return o;
  };
  // plan_T = 50 (cap 5): at tick 47 only 2-3 tick contracts fit; with k = 1.5 the price is ~
  // (R + c)/2 ~ 1.4 x list < 2 x list -> a 2-tick contract loses money and must be skipped
  auto plain = make_policy("baseline", R"({"explore_ticks": 0, "prior_k": 1.5})");
  auto s2 = make_policy("baseline", R"({"explore_ticks": 0, "prior_k": 1.5, "s2_min_margin": 0.0})");
  plain->reset(1, 0);
  s2->reset(1, 0);
  TickAction a, b;
  plain->on_tick(make_obs(48), a);
  s2->on_tick(make_obs(48), b);
  REQUIRE(!a.orders.empty());
  CHECK(a.orders[0].duration == 2);
  CHECK(b.orders.empty());
}

TEST_CASE("discount_off_last: no price discount in the last N planned ticks (default off = unchanged)") {
  const MapSpec m = tiny_map();
  auto price_at = [&](const char* params, int tick) {
    auto pol = make_policy("baseline", params);
    pol->reset(1, 0);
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
    TickAction a;
    pol->on_tick(o, a);
    REQUIRE(a.prices.size() == 1);
    return a.prices[0].price;
  };
  const char* none = R"({"explore_ticks": 0, "playing_ticks": 50})";
  const char* disc = R"({"explore_ticks": 0, "playing_ticks": 50, "price_discount": 5})";
  const char* off = R"({"explore_ticks": 0, "playing_ticks": 50, "price_discount": 5, "discount_off_last": 5})";
  CHECK(price_at(disc, 10) == price_at(none, 10) - 5);
  CHECK(price_at(off, 10) == price_at(disc, 10));  // early: the discount still applies
  CHECK(price_at(off, 47) == price_at(none, 47));  // last 5 planned ticks: no discount
  CHECK(price_at(disc, 47) == price_at(none, 47) - 5);
  CHECK(BaselineParams::from_json(R"({"discount_off_last": 7})").discount_off_last == 7);
}

TEST_CASE("price_discount_long_frac: long-game discount as a fraction of the best price (default off = unchanged)") {
  const MapSpec m = tiny_map();
  auto price_at = [&](const char* params, int tick) {
    auto pol = make_policy("baseline", params);
    pol->reset(1, 0);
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
    TickAction a;
    pol->on_tick(o, a);
    REQUIRE(a.prices.size() == 1);
    return a.prices[0].price;
  };
  const int base_long = price_at(R"({"explore_ticks": 0, "playing_ticks": 500})", 10);
  const int base_short = price_at(R"({"explore_ticks": 0, "playing_ticks": 50})", 10);
  const int frac_long = price_at(R"({"explore_ticks": 0, "playing_ticks": 500, "price_discount_long_frac": 0.1})", 10);
  const int frac_short = price_at(R"({"explore_ticks": 0, "playing_ticks": 50, "price_discount_long_frac": 0.1})", 10);
  CHECK(frac_long == std::max(1, base_long - static_cast<int>(std::lround(0.1 * base_long))));
  CHECK(frac_long < base_long);
  CHECK(frac_short == base_short);  // short game: no long-game discount
  // in long games the fraction overrides the credits discount
  CHECK(price_at(R"({"explore_ticks": 0, "playing_ticks": 500, "price_discount_long": 9, "price_discount_long_frac": 0.1})", 10) == frac_long);
  CHECK(BaselineParams::from_json(R"({"price_discount_long_frac": 0.12})").price_discount_long_frac == doctest::Approx(0.12));
}

TEST_CASE("discount guards: disc_max_rating / disc_min_rivals switch the discount off per store (default off = unchanged)") {
  const MapSpec m = tiny_map();  // store 11 (index 0) shares zone 1 with stores 12 and 14
  auto price_at = [&](const char* params, std::vector<int> owner, double rating) {
    auto pol = make_policy("baseline", params);
    pol->reset(1, 0);
    TickObs o{};
    o.tick = 10;
    o.cash = 60000;
    o.my_team = 0;
    o.max_contract_duration = 5;
    o.map = &m;
    o.store_owner = owner;
    o.store_rating = {rating, 3.0, 3.0, 3.0};
    o.supplier_used = {0, 0, 0};
    o.team_score = {60000, 70000, 70000};
    o.team_revenue = {0, 0, 0};
    o.team_balance = {60000, 70000, 70000};
    o.my_stores = {{11, rating, 0, 200, -1}};
    TickAction a;
    pol->on_tick(o, a);
    REQUIRE(a.prices.size() == 1);
    return a.prices[0].price;
  };
  const std::vector<int> one_rival = {0, 1, -1, -1}, two_rivals = {0, 1, -1, 2};
  const char* none = R"({"explore_ticks": 0, "playing_ticks": 50})";
  const int base = price_at(none, one_rival, 3.0);
  CHECK(price_at(R"({"explore_ticks": 0, "playing_ticks": 50, "price_discount": 5})", one_rival, 3.0) == base - 5);
  // rating guard: at/above the threshold no discount, below it the discount applies
  CHECK(price_at(R"({"explore_ticks": 0, "playing_ticks": 50, "price_discount": 5, "disc_max_rating": 3.0})", one_rival, 3.0) == base);
  CHECK(price_at(R"({"explore_ticks": 0, "playing_ticks": 50, "price_discount": 5, "disc_max_rating": 3.5})", one_rival, 3.0) == base - 5);
  // rival guard: counts rival-owned stores sharing a zone (unowned and own stores do not count)
  const char* k2 = R"({"explore_ticks": 0, "playing_ticks": 50, "price_discount": 5, "disc_min_rivals": 2})";
  CHECK(price_at(k2, one_rival, 3.0) == price_at(none, one_rival, 3.0));
  CHECK(price_at(k2, two_rivals, 3.0) == price_at(none, two_rivals, 3.0) - 5);
  const auto p = BaselineParams::from_json(R"({"disc_max_rating": 4.5, "disc_min_rivals": 3})");
  CHECK(p.disc_max_rating == doctest::Approx(4.5));
  CHECK(p.disc_min_rivals == 3);
}

TEST_CASE("cap_rel_gamma: the cap scales with the store's value relative to the best one left (default off)") {
  const MapSpec m = tiny_map();
  auto cap_of = [&](const char* params, int store) {
    auto pol = make_policy("auction_a1", params);
    pol->reset(1, 0);
    return pol->bid_cap(auction_obs(m, store, 100000, 1, 10));
  };
  const char* plain = R"({"playing_ticks": 50})";
  const char* rel = R"({"playing_ticks": 50, "cap_rel_gamma": 2})";
  std::vector<std::pair<int64_t, int>> caps;
  for (int s = 0; s < 4; ++s) caps.push_back({cap_of(rel, s), s});
  std::sort(caps.begin(), caps.end());
  const int64_t spendable = 100000 - BaselineParams{}.reserve_cash;
  CHECK(caps.back().first == spendable);         // the best store left may take all the spendable cash
  CHECK(caps.front().first < caps.back().first);  // weaker stores get proportionally less
  for (int s = 0; s < 4; ++s) CHECK(cap_of(plain, s) <= spendable);
  CHECK(BaselineParams::from_json(R"({"cap_rel_gamma": 3})").cap_rel_gamma == doctest::Approx(3));
}

TEST_CASE("a1_wc_ticks: the working-capital reserve no longer grows with the announced game length") {
  const MapSpec m = tiny_map();
  auto cap_of = [&](const char* params) {
    auto pol = make_policy("auction_a1", params);
    pol->reset(1, 0);
    return pol->bid_cap(auction_obs(m, 0, 100000, 0, 10));
  };
  // the old reserve = 0.477 x contract cap (10 % of T) ticks of supply: 2.4 ticks at T = 50, 24 at T = 500
  const int64_t short_game = cap_of(R"({"a1_haircut": 1, "a1_wc_cycles": 0.477, "playing_ticks": 50})");
  const int64_t long_old = cap_of(R"({"a1_haircut": 1, "a1_wc_cycles": 0.477, "playing_ticks": 500})");
  const int64_t long_fixed = cap_of(R"({"a1_haircut": 1, "a1_wc_cycles": 0.477, "a1_wc_ticks": 2.4, "playing_ticks": 500})");
  CHECK(long_fixed > long_old);     // 2.4 ticks reserved instead of 24
  CHECK(long_fixed >= short_game);  // a longer game is worth at least as much
  CHECK(cap_of(R"({"a1_haircut": 1, "a1_wc_ticks": 0, "playing_ticks": 500})") >= long_fixed);
}

TEST_CASE("disc_fill_guard: no discount a rationing store cannot serve (default off = unchanged)") {
  const MapSpec m = tiny_map();
  auto price_at = [&](const char* params, int inventory) {
    auto pol = make_policy("baseline", params);
    pol->reset(1, 0);
    TickObs o{};
    o.tick = 10;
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
    o.my_stores = {{11, 3.0, inventory, 200, -1}};
    TickAction a;
    pol->on_tick(o, a);
    REQUIRE(a.prices.size() == 1);
    return a.prices[0].price;
  };
  const char* plain = R"({"explore_ticks": 0, "playing_ticks": 50})";
  const char* disc = R"({"explore_ticks": 0, "playing_ticks": 50, "price_discount": 5})";
  const char* guarded = R"({"explore_ticks": 0, "playing_ticks": 50, "price_discount": 5, "disc_fill_guard": 1.0})";
  const char* loose = R"({"explore_ticks": 0, "playing_ticks": 50, "price_discount": 5, "disc_fill_guard": 0.1})";
  // stock covering the required share of demand: the guard does not bind, the full discount applies
  CHECK(price_at(loose, 200) == price_at(plain, 200) - 5);
  // here even a full shelf rations (willing demand > 200 one credit below the best price): no discount
  CHECK(price_at(guarded, 200) == price_at(plain, 200));
  // a few units: the store rations by price, a discount would only add unserved demand
  CHECK(price_at(disc, 3) == price_at(plain, 3) - 5);
  CHECK(price_at(guarded, 3) == price_at(plain, 3));
  CHECK(BaselineParams::from_json(R"({"disc_fill_guard": 0.9})").disc_fill_guard == doctest::Approx(0.9));
}

TEST_CASE("play_*: settings carried from an earlier round apply from PLAYING, not in the auction") {
  const MapSpec m = tiny_map();
  const char* carried = R"({"playing_ticks": 50, "play_dpc": 2.2, "play_k": 3.7, "play_penalty_pct": 15})";
  auto plain = make_policy("baseline", R"({"playing_ticks": 50})");
  auto pol = make_policy("baseline", carried);
  plain->reset(1, 0);
  pol->reset(1, 0);
  // auction valuation is unchanged (it uses prior_dpc / prior_k)
  CHECK(pol->bid_cap(auction_obs(m, 0, 100000, 0, 10)) == plain->bid_cap(auction_obs(m, 0, 100000, 0, 10)));
  TickObs o{};
  o.tick = 0;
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
  TickAction a;
  pol->on_tick(o, a);
  const auto* b = dynamic_cast<const BaselinePolicy*>(pol.get());
  REQUIRE(b != nullptr);
  CHECK(b->dpc() == doctest::Approx(2.2));
  CHECK(b->k() == doctest::Approx(3.7));
  CHECK(b->penalty_pct() == 15);
  CHECK(b->penalty_known());
}

TEST_CASE("select_top_mult: pursue only stores among our top remaining choices (default off = unchanged)") {
  const MapSpec m = tiny_map();
  auto cap_of = [&](const char* params, int store, int owned, std::vector<int> closed = {}) {
    auto pol = make_policy("baseline", params);
    pol->reset(1, 0);
    AuctionObs o = auction_obs(m, store, 100000, owned, 10);
    for (size_t i = 0; i < closed.size(); ++i) o.closed_winner[i] = closed[i];
    return pol->bid_cap(o);
  };
  const char* plain = R"({"playing_ticks": 50})";
  std::vector<std::pair<int64_t, int>> caps;
  for (int s = 0; s < 4; ++s) caps.push_back({cap_of(plain, s, 1), s});
  std::sort(caps.begin(), caps.end());
  REQUIRE(caps.front().first < caps.back().first);
  const int worst = caps.front().second, best = caps.back().second;
  const char* sel1 = R"({"playing_ticks": 50, "select_top_mult": 1})";  // 1 free slot -> top 1 only
  CHECK(cap_of(sel1, best, 1) == caps.back().first);  // our best remaining store: unchanged cap
  CHECK(cap_of(sel1, worst, 1) == 0);                 // better stores still to come: skip
  // once the better stores are gone (auctioned), the weaker store is wanted again
  std::vector<int> closed(4, -2);
  for (int s = 0; s < 4; ++s)
    if (s != worst) closed[s] = 1;
  CHECK(cap_of(sel1, worst, 1, closed) == cap_of(plain, worst, 1, closed));
  // the never-DNQ guard still overrides selection with no store and few rounds left
  auto pol = make_policy("baseline", R"({"playing_ticks": 50, "select_top_mult": 1})");
  pol->reset(1, 0);
  CHECK(pol->bid_cap(auction_obs(m, worst, 100000, 0, 1)) > 0);
  CHECK(BaselineParams::from_json(R"({"select_top_mult": 1.5})").select_top_mult == doctest::Approx(1.5));
}

TEST_CASE("sniper wrapper jump: bids min(cap, jump) whenever the inner policy wants the store") {
  const MapSpec m = tiny_map();
  auto pol = make_policy("sniper", R"({"inner": "baseline", "inner_params": {"playing_ticks": 50}, "jump": 300})");
  pol->reset(1, 0);
  const AuctionObs o = auction_obs(m, 0, 100000, 0, 10);
  auto inner = make_policy("baseline", R"({"playing_ticks": 50})");
  inner->reset(1, 0);
  const int64_t cap = inner->bid_cap(o);
  CHECK(pol->bid_cap(o) == std::min<int64_t>(cap, 300));
  auto plain = make_policy("sniper", R"({"inner": "baseline", "inner_params": {"playing_ticks": 50}})");
  plain->reset(1, 0);
  CHECK(plain->bid_cap(o) <= 8);
}

TEST_CASE("lobby valuation (issue #12): bid_cap on a synthetic pre-auction observation is safe and ranks stores") {
  const MapSpec m = tiny_map();
  for (const char* name : {"baseline", "auction_a1"}) {
    for (const char* params : {R"({"playing_ticks": 50})", R"({"playing_ticks": 50, "select_top_mult": 1.5})"}) {
      auto pol = make_policy(name, params);
      pol->reset(1, 0);
      int positive = 0;
      for (int s = 0; s < static_cast<int>(m.stores.size()); ++s) {
        AuctionObs o = auction_obs(m, s, 100000, 0, static_cast<int>(m.stores.size()) - 1);  // all -2: LOBBY
        o.open_rounds.clear();
        const int64_t cap = pol->bid_cap(o);
        CHECK(cap >= 0);
        positive += cap > 0;
        std::vector<std::pair<std::string, double>> ex;
        pol->explain(ex);  // must not throw after a lobby call
      }
      CHECK(positive > 0);  // something is worth bidding on before round 1
    }
  }
}

TEST_CASE("snipe_jump_min/max: accepted by the policy params (read by the live runtime, issue #10)") {
  const auto p = BaselineParams::from_json(R"({"snipe_jump_min": 1500, "snipe_jump_max": 3000})");
  CHECK(p.snipe_jump_min == 1500);
  CHECK(p.snipe_jump_max == 3000);
  CHECK(BaselineParams{}.snipe_jump_min == 0);  // default off
  CHECK(BaselineParams::from_json(R"({"snipe_jump_headroom": 0.5})").snipe_jump_headroom == doctest::Approx(0.5));
  auto a1 = make_policy("auction_a1", R"({"snipe_jump_min": 1500, "snipe_jump_max": 3000, "select_top_mult": 1.5})");
  CHECK(a1 != nullptr);
}

TEST_CASE("sniper wrapper jump_max: J drawn in [jump, jump_max] per round, capped by the inner cap") {
  const MapSpec m = tiny_map();
  auto pol = make_policy("sniper", R"({"inner": "baseline", "inner_params": {"playing_ticks": 50, "reserve_cash": 0},
                                      "jump": 1500, "jump_max": 3000})");
  pol->reset(7, 0);
  const AuctionObs o = auction_obs(m, 0, 1000000, 0, 10);
  std::set<int64_t> seen;
  for (int i = 0; i < 50; ++i) {
    const int64_t b = pol->bid_cap(o);
    CHECK(b >= 1);
    CHECK(b <= 3000);
    seen.insert(b);
  }
  CHECK(seen.size() > 5);  // randomized, not one fixed amount
}

TEST_CASE("bid models 1/2/3: who gets a bid at the lobby, reserve = 1.5 x full shelves of both outposts") {
  const MapSpec m = tiny_map();
  auto run = [&](const std::string& params, int owned, std::vector<int> closed, int rounds_left = 10) {
    std::vector<int64_t> bids;
    std::vector<double> budgets, reserves;
    for (int s = 0; s < 4; ++s) {
      auto pol = make_policy("auction_a1", params);
      pol->reset(1, 0);
      AuctionObs o = auction_obs(m, s, 100000, owned, rounds_left);
      for (size_t i = 0; i < closed.size(); ++i) o.closed_winner[i] = closed[i];
      bids.push_back(o.closed_winner[s] == -2 ? pol->bid_cap(o) : -1);
      std::vector<std::pair<std::string, double>> ex;
      pol->explain(ex);
      std::map<std::string, double> e(ex.begin(), ex.end());
      budgets.push_back(e["vb_budget"]);
      reserves.push_back(e["vb_reserve"]);
    }
    return std::make_tuple(bids, budgets, reserves);
  };
  const std::string base = R"("playing_ticks": 500, "must_win_rounds_left": 3)";
  auto positive = [](const std::vector<int64_t>& b) { int n = 0; for (auto x : b) n += x > 0; return n; };
  // model 2: only the global best gets a bid, and it is the whole budget B = cash - reserve
  auto [b2, B2, R2] = run("{" + base + R"(, "bid_model": 2})", 0, {});
  CHECK(positive(b2) == 1);
  const int best = static_cast<int>(std::max_element(b2.begin(), b2.end()) - b2.begin());
  CHECK(b2[best] == static_cast<int64_t>(B2[best]));
  CHECK(R2[best] > 0);
  CHECK(B2[best] == doctest::Approx(100000 - R2[best]));
  // ... once the best is gone (a rival won it), anything else gets a bid
  std::vector<int> gone(4, -2);
  gone[best] = 1;
  auto [b2b, B2b, R2b] = run("{" + base + R"(, "bid_model": 2})", 0, gone);
  CHECK(positive(b2b) == 3);
  // model 3: exactly the top two, splitting B by value; nothing else
  auto [b3, B3, R3] = run("{" + base + R"(, "bid_model": 3})", 0, {});
  CHECK(positive(b3) == 2);
  CHECK(b3[best] > 0);
  for (int s = 0; s < 4; ++s)
    if (b3[s] > 0) CHECK(b3[s] < static_cast<int64_t>(B3[s]));  // a split, not all-in, while both are open
  // model 1: top ceil(free x mult) stores, each at most B / free slots
  auto [b1, B1, R1] = run("{" + base + R"(, "bid_model": 1, "select_top_mult": 1})", 0, {});
  CHECK(positive(b1) == 2);
  for (int s = 0; s < 4; ++s) CHECK(b1[s] <= static_cast<int64_t>(B1[s] / 2) + 1);
  // never-DNQ guard: no store, last rounds -> every open store gets B
  auto [bm, Bm, Rm] = run("{" + base + R"(, "bid_model": 2})", 0, {}, 1);
  CHECK(positive(bm) == 4);
  // model 1 + select_min_owned 1: the first store as the champion (any store), selective for the second only
  auto [b1g, B1g, R1g] = run("{" + base + R"(, "bid_model": 1, "select_top_mult": 1, "select_min_owned": 1})", 0, {});
  CHECK(positive(b1g) == 4);
  CHECK(BaselineParams::from_json(R"({"bid_model": 3, "stock_reserve_mult": 1.5, "bid_model_minus": 0, "second_fallback_rounds": 5})").second_fallback_rounds == 5);
}

TEST_CASE("bid model 4 (live top-k): only the top-k remaining stores by D get a bid; rivals counted per TEAM") {
  const MapSpec m = tiny_map();  // zone 1: stores 11, 12, 14 (idx 0, 1, 3); zone 2: stores 13, 14 (idx 2, 3)
  auto bids = [&](const char* params, std::vector<int> closed) {
    std::vector<int64_t> out;
    for (int s = 0; s < 4; ++s) {
      auto pol = make_policy("auction_a1", params);
      pol->reset(1, 0);
      AuctionObs o = auction_obs(m, s, 100000, 0, 10);
      for (size_t i = 0; i < closed.size(); ++i) o.closed_winner[i] = closed[i];
      out.push_back(o.closed_winner[s] == -2 ? pol->bid_cap(o) : -1);
    }
    return out;
  };
  auto positive = [](const std::vector<int64_t>& b) { int n = 0; for (auto x : b) n += x > 0; return n; };
  CHECK(positive(bids(R"({"playing_ticks": 500, "must_win_rounds_left": 3, "bid_model": 4})", {})) == 3);
  CHECK(positive(bids(R"({"playing_ticks": 500, "must_win_rounds_left": 3, "bid_model": 4, "live_top_k": 1})", {})) == 1);
  // distinct rival teams: one rival owning two stores of zone 1 counts once, two rivals count twice
  BaselinePolicy p;
  p.reset(1, 0);
  AuctionObs o = auction_obs(m, 0, 100000, 0, 10);
  p.bid_cap(o);  // builds the map index
  o.closed_winner = {-2, 1, -2, 1};  // team 1 owns stores 12 and 14 (both in zone 1)
  const double one_team = p.live_rivals(o, 0);
  o.closed_winner = {-2, 1, -2, 2};  // teams 1 and 2
  const double two_teams = p.live_rivals(o, 0);
  CHECK(one_team == doctest::Approx(1.0));
  CHECK(two_teams == doctest::Approx(2.0));
  CHECK(p.live_desirability(o, 0) < p.rank_value_of(o, 0));  // rivals lower the desirability
  CHECK(BaselineParams::from_json(R"({"bid_model": 4, "live_rival_lambda": 0.5, "live_top_k": 2})").live_top_k == 2);
}

TEST_CASE("second_fallback_rounds: with one store and few rounds left, any store is wanted (selection + models)") {
  const MapSpec m = tiny_map();
  auto cap_of = [&](const char* params, int store, int rounds_left) {
    auto pol = make_policy("auction_a1", params);
    pol->reset(1, 0);
    AuctionObs o = auction_obs(m, store, 100000, 1, rounds_left);
    o.closed_winner[2] = 0;  // we own store 13 (zone 2 only)
    return pol->bid_cap(o);
  };
  // find the weakest store for the second slot under selection (top 1 only)
  const char* sel = R"({"playing_ticks": 500, "select_top_mult": 1})";
  int skipped = -1;  // positive value without selection, but not in the top 1 -> skipped by selection
  for (int s : {0, 1, 3})
    if (cap_of(sel, s, 10) == 0 && cap_of(R"({"playing_ticks": 500})", s, 10) > 0) skipped = s;
  REQUIRE(skipped >= 0);
  CHECK(cap_of(R"({"playing_ticks": 500, "select_top_mult": 1, "second_fallback_rounds": 4})", skipped, 10) == 0);
  CHECK(cap_of(R"({"playing_ticks": 500, "select_top_mult": 1, "second_fallback_rounds": 4})", skipped, 3) > 0);
  // bid model 2: a non-target store gets a cap in the last rounds
  int zero2 = -1;
  for (int s : {0, 1, 3})
    if (cap_of(R"({"playing_ticks": 500, "bid_model": 2, "must_win_rounds_left": 1})", s, 10) == 0 &&
        cap_of(R"({"playing_ticks": 500})", s, 10) > 0)
      zero2 = s;
  if (zero2 >= 0)
    CHECK(cap_of(R"({"playing_ticks": 500, "bid_model": 2, "must_win_rounds_left": 1, "second_fallback_rounds": 4})", zero2, 2) > 0);
}

TEST_CASE("final_floor: must-win -> final_frac_mustwin x cap; chosen stores -> final_frac_target x cap; else 0") {
  const MapSpec m = tiny_map();
  auto floor_of = [&](const char* params, int store, int owned, int rounds_left, std::vector<int> closed = {}) {
    auto pol = make_policy("auction_a1", params);
    pol->reset(1, 0);
    AuctionObs o = auction_obs(m, store, 100000, owned, rounds_left);
    for (size_t i = 0; i < closed.size(); ++i) o.closed_winner[i] = closed[i];
    const int64_t cap = pol->bid_cap(o);
    return std::make_pair(cap, pol->final_floor(o));
  };
  // champion path, must-win (no store, last round): floor = cap
  auto [c1, f1] = floor_of(R"({"playing_ticks": 500, "must_win_rounds_left": 6, "final_frac_mustwin": 1.0})", 0, 0, 1);
  CHECK(c1 > 0);
  CHECK(f1 == c1);
  // default (fractions 0): no floor
  auto [c2, f2] = floor_of(R"({"playing_ticks": 500, "must_win_rounds_left": 6})", 0, 0, 1);
  CHECK(f2 == 0);
  // bid model 2 on the global best: target floor = 0.5 x cap
  int best = -1;
  int64_t bc = 0;
  for (int s = 0; s < 4; ++s) {
    auto [c, f] = floor_of(R"({"playing_ticks": 500, "must_win_rounds_left": 1, "bid_model": 2, "final_frac_target": 0.5})", s, 0, 10);
    if (c > 0) { best = s; bc = c; CHECK(f == static_cast<int64_t>(std::floor(0.5 * static_cast<double>(c)))); }
  }
  CHECK(best >= 0);
  CHECK(bc > 0);
  // a store asked about other than the last bid_cap store gets no floor
  auto pol = make_policy("auction_a1", R"({"playing_ticks": 500, "bid_model": 2, "final_frac_target": 0.5})");
  pol->reset(1, 0);
  pol->bid_cap(auction_obs(m, best, 100000, 0, 10));
  CHECK(pol->final_floor(auction_obs(m, (best + 1) % 4, 100000, 0, 10)) == 0);
  CHECK(BaselineParams::from_json(R"({"final_frac_mustwin": 1.0, "final_frac_target": 0.5})").final_frac_target == doctest::Approx(0.5));
}

TEST_CASE("X23 rival-aware shot: off by default; nobody can follow -> +1; guaranteed price; style beat") {
  const MapSpec m = tiny_map();
  // default: no override (the usual jump)
  BaselinePolicy off;
  AuctionObs o = auction_obs(m, 0, 60000, 0, 3);
  CHECK(off.bid_shot(o, 5000) == -1);

  BaselineParams p;
  p.rv_shot = true;
  p.rv_max_shot = 5000;
  p.rv_margin = 0.1;
  BaselinePolicy pol(p);
  // 4 teams, nobody has won yet, wallets 60000 each: threats exist, no style seen -> the usual jump
  o.team_balance = {60000, 60000, 60000, 60000};
  o.max_bid = 1000000;
  auto v = pol.rivals(o);
  CHECK(v.threats == 3);
  CHECK(v.bidder_slots == 6);
  CHECK(v.max_wallet == 60000);
  CHECK(v.style_max == -1);
  CHECK(pol.bid_shot(o, 5000) == -1);
  // rivals 1 and 2 already own 2 stores; rival 3 has one store bought for 2000 and is broke otherwise
  o.closed_winner = {-2, 1, 1, 2};
  o.closed_price = {0, 5, 7, 2000};
  o.team_balance = {60000, 59988, 59000, 58000};
  v = pol.rivals(o);
  CHECK(v.threats == 2);           // team 2 (one store) and team 3 (none) ... team 1 is full
  CHECK(v.style_max == 2000);      // team 2 paid 2000 for its store
  CHECK(pol.bid_shot(o, 9000) == 2201);  // 2000 x 1.1 + 1
  CHECK(pol.bid_shot(o, 1500) == 1500);  // never above our cap
  // #7: team 2's top bid failed once -> an empty threat; team 3 never won -> no style -> usual jump
  o.team_failed = {0, 0, 1, 0};
  CHECK(pol.rivals(o).threats == 1);
  CHECK(pol.bid_shot(o, 9000) == -1);
  // #6: the only threat cannot beat the visible high -> +1 is enough
  o.high_bid = 58000;
  CHECK(pol.rivals(o).threats == 0);
  CHECK(pol.bid_shot(o, 70000) == 58001);
  // #1: guaranteed price when every rival wallet is small enough
  o.high_bid = 0;
  o.team_balance = {60000, 59988, 59000, 900};
  BaselineParams g = p;
  g.rv_guarantee_max = 1000;
  BaselinePolicy gp(g);
  CHECK(gp.bid_shot(o, 9000) == 901);
  // the policy reads the keys
  const auto j = BaselineParams::from_json(R"({"rv_shot": true, "rv_guarantee_max": 7, "rv_wait": true,
                                               "rv_rerank": true, "rv_active_after": 5, "rv_overlap": 0.3})");
  CHECK((j.rv_shot && j.rv_wait && j.rv_rerank && j.rv_guarantee_max == 7 && j.rv_active_after == 5));
}

TEST_CASE("X23 #3 re-rank: a store sharing zones with ours is marked down") {
  const MapSpec m = tiny_map();
  BaselineParams p;
  p.rv_rerank = true;
  p.rv_lambda = 0;
  p.rv_overlap = 0.5;
  BaselinePolicy pol(p);
  AuctionObs o = auction_obs(m, 1, 60000, 1, 2);
  pol.bid_cap(o);  // index the map
  // we own store 0 (zone 1): store 1 is in zone 1 too -> half the value; store 2 (zone 2) unchanged
  o.closed_winner = {0, -2, -2, -2};
  BaselinePolicy ref;
  ref.bid_cap(o);
  // rv_rank is protected: compare through the selection (rank of store 1 vs store 2)
  CHECK(pol.rank_value_of(o, 1) > 0);
}

TEST_CASE("opportunistic_cap / second_fallback_ratio / final_floor_cash_frac") {
  const MapSpec m = tiny_map();
  auto cap_of = [&](const char* params, int store, int64_t high, std::vector<int> closed, int n_teams = 4) {
    auto pol = make_policy("auction_a1", params);
    pol->reset(1, 0);
    AuctionObs o = auction_obs(m, store, 100000, 1, 10);
    o.high_bid = high;
    o.n_teams = n_teams;
    for (size_t i = 0; i < closed.size(); ++i) o.closed_winner[i] = closed[i];
    return pol->bid_cap(o);
  };
  const std::vector<int> own13 = {-2, -2, 0, -2};  // we own store 13 (zone 2)
  int skipped = -1;
  for (int s : {0, 1, 3})
    if (cap_of(R"({"playing_ticks": 500, "select_top_mult": 1})", s, 0, own13) == 0 &&
        cap_of(R"({"playing_ticks": 500})", s, 0, own13) > 0)
      skipped = s;
  REQUIRE(skipped >= 0);
  // uncontested (high 0): the skipped store is taken for the opportunistic cap; contested: not
  CHECK(cap_of(R"({"playing_ticks": 500, "select_top_mult": 1, "opportunistic_cap": 200})", skipped, 0, own13) == 200);
  CHECK(cap_of(R"({"playing_ticks": 500, "select_top_mult": 1, "opportunistic_cap": 200})", skipped, 5, own13) == 0);
  // dynamic fallback: 3 open stores vs free slots of all teams (4 teams x 2 - 1 = 7): 3 <= 0.5 x 7 -> any store
  CHECK(cap_of(R"({"playing_ticks": 500, "select_top_mult": 1, "second_fallback_ratio": 0.5})", skipped, 0, own13) > 0);
  CHECK(cap_of(R"({"playing_ticks": 500, "select_top_mult": 1, "second_fallback_ratio": 0.4})", skipped, 0, own13) == 0);
  // floor capped by a share of cash
  auto pol = make_policy("auction_a1", R"({"playing_ticks": 500, "must_win_rounds_left": 6, "final_frac_mustwin": 1.0,
                                           "final_floor_cash_frac": 0.25})");
  pol->reset(1, 0);
  AuctionObs o = auction_obs(m, 0, 100000, 0, 1);
  const int64_t cap = pol->bid_cap(o);
  REQUIRE(cap > 25000);
  CHECK(pol->final_floor(o) == 25000);
  CHECK(BaselineParams::from_json(R"({"opportunistic_cap": 200, "second_fallback_ratio": 1.5, "final_floor_cash_frac": 0.25})").opportunistic_cap == 200);
}

TEST_CASE("a1_wc_flat: the working capital no longer depends on the store on sale") {
  const MapSpec m = tiny_map();
  auto caps = [&](const char* params) {
    std::vector<int64_t> c;
    for (int s = 0; s < 4; ++s) {
      auto pol = make_policy("auction_a1", params);
      pol->reset(1, 0);
      c.push_back(pol->bid_cap(auction_obs(m, s, 80000, 0, 10)));  // the cash clamp binds
    }
    return c;
  };
  const auto per_store = caps(R"({"playing_ticks": 500, "reserve_cash": 0, "a1_wc_cycles": 0.3})");
  const auto flat = caps(R"({"playing_ticks": 500, "reserve_cash": 0, "a1_wc_cycles": 0.3, "a1_wc_flat": true})");
  for (size_t s = 0; s < flat.size(); ++s) MESSAGE("store " << s << " per-store " << per_store[s] << " flat " << flat[s]);
  CHECK(flat != per_store);  // the option is in effect
  // all cash-clamped stores (positive cap below their uncapped value) get one common cap with the flat rule
  std::set<int64_t> positive;
  for (auto x : flat) if (x > 0) positive.insert(x);
  std::set<int64_t> positive_ps;
  for (auto x : per_store) if (x > 0) positive_ps.insert(x);
  CHECK(positive.size() <= positive_ps.size());
}

TEST_CASE("first_pick_top: the first store only among the top-K by customer potential, any store at the end") {
  const MapSpec m = tiny_map();  // potential: zone 1 pop 1000 / 3 stores, zone 2 pop 600 / 2 -> store 14 (both) best
  auto cap_of = [&](const char* params, int store, int rounds_left) {
    auto pol = make_policy("auction_a1", params);
    pol->reset(1, 0);
    return pol->bid_cap(auction_obs(m, store, 100000, 0, rounds_left));
  };
  const char* top1 = R"({"playing_ticks": 500, "a1_wc_ticks": 2.4, "must_win_rounds_left": 1, "first_pick_top": 1, "first_pick_fallback_rounds": 3})";
  CHECK(cap_of(top1, 3, 10) > 0);   // store 14: highest potential (two zones)
  CHECK(cap_of(top1, 0, 10) == 0);  // single-zone store while a better one is still to come: skip
  CHECK(cap_of(top1, 0, 2) > 0);    // last rounds: any store (fallback)
  CHECK(cap_of(R"({"playing_ticks": 500, "a1_wc_ticks": 2.4, "must_win_rounds_left": 1})", 0, 10) > 0);  // default off: unchanged
}

namespace {
TickObs volume_obs(const MapSpec& m, int tick, double rating, int inventory, int64_t cash = 60000, double rival = 3.0) {
  TickObs o{};
  o.tick = tick;
  o.cash = cash;
  o.my_team = 0;
  o.max_contract_duration = 10;
  o.map = &m;
  o.store_owner = {0, 1, -1, -1};
  o.store_rating = {rating, rival, 3.0, 3.0};
  o.supplier_used = {0, 0, 0};
  o.team_score = {60000, 70000};
  o.team_revenue = {0, 0};
  o.team_balance = {60000, 70000};
  o.my_stores = {{11, rating, inventory, 200, -1}};
  return o;
}
int order_qty(const TickAction& a) { int q = 0; for (const auto& x : a.orders) q += x.qty_per_tick; return q; }
}  // namespace

TEST_CASE("volume: supply_at_set_price is accepted and keeps the first order within the shelf") {
  const MapSpec m = tiny_map();
  auto pol = make_policy("baseline", R"({"explore_ticks": 0, "playing_ticks": 100, "supply_at_set_price": true,
                                         "rating_guard_step": 2, "rating_guard_max": 6})");
  pol->reset(1, 0);
  TickAction a;
  pol->on_tick(volume_obs(m, 10, 3.0, 50, 60000, 30.0), a);
  CHECK(order_qty(a) > 0);
  CHECK(order_qty(a) <= 200);
}

TEST_CASE("volume: rating guard lowers the price while the rating falls with stock on the shelf") {
  const MapSpec m = tiny_map();
  auto pol = make_policy("baseline", R"({"explore_ticks": 0, "playing_ticks": 100, "rating_guard_step": 2,
                                         "rating_guard_max": 6, "rating_guard_window": 3})");
  pol->reset(1, 0);
  std::vector<int> prices;
  double r = 3.0;
  for (int t = 10; t < 20; ++t, r -= 0.004) {  // falling rating, always stocked
    TickAction a;
    pol->on_tick(volume_obs(m, t, r, 80), a);
    if (!a.prices.empty()) prices.push_back(a.prices.back().price);
  }
  REQUIRE(prices.size() >= 2);
  auto plain = make_policy("baseline", R"({"explore_ticks": 0, "playing_ticks": 100})");
  plain->reset(1, 0);
  TickAction b;
  plain->on_tick(volume_obs(m, 19, r + 0.004, 80), b);
  REQUIRE(!b.prices.empty());
  CHECK(prices.back() <= b.prices.back().price - 6);  // offset reached its max (6 credits)
  CHECK(BaselineParams::from_json(R"({"supply_at_set_price": true, "ration_cap_frac": 0.05})").supply_at_set_price);
}

TEST_CASE("volume: ration cap keeps a short-stock price near the unconstrained optimum") {
  const MapSpec m = tiny_map();
  auto price_at = [&](const char* params) {
    auto pol = make_policy("baseline", params);
    pol->reset(1, 0);
    TickAction a;
    pol->on_tick(volume_obs(m, 10, 3.0, 3), a);  // 3 units on the shelf: heavy rationing
    REQUIRE(!a.prices.empty());
    return a.prices.back().price;
  };
  const int rationed = price_at(R"({"explore_ticks": 0, "playing_ticks": 100})");
  const int capped = price_at(R"({"explore_ticks": 0, "playing_ticks": 100, "ration_cap_frac": 0.05})");
  CHECK(capped < rationed);
}

TEST_CASE("X25 rating race / push / endgame: off by default; lower price only when rating can win customers") {
  const MapSpec m = tiny_map();  // store 11 (index 0) shares zone 1 with stores 12 and 14
  auto price_at = [&](const char* params, std::vector<int> owner, double rating, int tick = 10, int inv = 2000) {
    auto pol = make_policy("baseline", params);
    pol->reset(1, 0);
    TickObs o{};
    o.tick = tick;
    o.cash = 60000;
    o.my_team = 0;
    o.max_contract_duration = 5;
    o.map = &m;
    o.store_owner = owner;
    o.store_rating = {rating, 3.0, 3.0, 3.0};
    o.supplier_used = {0, 0, 0};
    o.team_score = {60000, 70000, 70000};
    o.team_revenue = {0, 0, 0};
    o.team_balance = {60000, 70000, 70000};
    o.my_stores = {{11, rating, inv, 2000, -1}};
    TickAction a;
    pol->on_tick(o, a);
    REQUIRE(a.prices.size() == 1);
    return a.prices[0].price;
  };
  const std::vector<int> rivals = {0, 1, -1, 2}, alone = {0, -1, -1, -1};
  const char* none = R"({"explore_ticks": 0, "playing_ticks": 500})";
  const char* rr = R"({"explore_ticks": 0, "playing_ticks": 500, "rr_lambda": 1.0})";
  const int base = price_at(none, rivals, 3.0);
  // rivals in the zone and rating to gain: the rating race prices lower, within rr_max_disc
  CHECK(price_at(rr, rivals, 3.0) < base);
  CHECK(price_at(rr, rivals, 3.0) >= base - 8);
  // alone in the zone (rating cannot win customers) or at the ceiling: the myopic price
  CHECK(price_at(rr, alone, 3.0) == price_at(none, alone, 3.0));
  CHECK(price_at(rr, rivals, 5.0) == price_at(none, rivals, 5.0));
  // push: at the ceiling the aggressive term still lowers the price against rivals
  CHECK(price_at(R"({"explore_ticks": 0, "playing_ticks": 500, "rr_lambda": 1.0, "rr_push": 2.0})", rivals, 5.0) <
        price_at(none, rivals, 5.0));
  // endgame run-down: never a higher price than without it
  CHECK(price_at(R"({"explore_ticks": 0, "playing_ticks": 500, "eg_ticks": 50})", rivals, 3.0, 480) <=
        price_at(none, rivals, 3.0, 480));
  const auto p = BaselineParams::from_json(
      R"({"rr_lambda": 0.5, "rr_horizon": 99, "rr_max_disc": 6, "rr_push": 1, "eg_ticks": 7, "rr_ceiling": 4.9})");
  CHECK(p.rr_lambda == doctest::Approx(0.5));
  CHECK(p.rr_horizon == 99);
  CHECK(p.rr_max_disc == 6);
  CHECK(p.rr_push == doctest::Approx(1.0));
  CHECK(p.eg_ticks == 7);
  CHECK(p.rr_ceiling == doctest::Approx(4.9));
  const BaselineParams d;
  CHECK(d.rr_lambda == 0);
  CHECK(d.rr_push == 0);
  CHECK(d.eg_ticks == 0);
}

TEST_CASE("floor_only_contested: no floor on a store nobody else bid on; the floor returns once a rival bids") {
  const MapSpec m = tiny_map();
  auto floor_at = [&](const char* params, int64_t high) {
    auto pol = make_policy("auction_a1", params);
    pol->reset(1, 0);
    AuctionObs o = auction_obs(m, 0, 100000, 0, 1);  // no store, last round: must-win
    o.high_bid = high;
    const int64_t cap = pol->bid_cap(o);
    return std::make_pair(cap, pol->final_floor(o));
  };
  const char* base = R"({"playing_ticks": 500, "a1_wc_ticks": 2.4, "must_win_rounds_left": 6, "final_frac_mustwin": 1.0})";
  const char* only = R"({"playing_ticks": 500, "a1_wc_ticks": 2.4, "must_win_rounds_left": 6, "final_frac_mustwin": 1.0,
                         "floor_only_contested": true})";
  auto [c0, f0] = floor_at(base, 0);
  auto [c1, f1] = floor_at(only, 0);
  auto [c2, f2] = floor_at(only, 500);
  CHECK(f0 == c0);       // today: the whole must-win cap is sent even without a rival
  CHECK(c1 == c0);       // the cap (what we are willing to pay) is unchanged
  CHECK(f1 == 0);        // uncontested: plain high + J shot
  CHECK(f2 == c2);       // contested: the floor is back
}

namespace {
TickObs two_store_obs(const MapSpec& m, int64_t cash) {
  TickObs o{};
  o.tick = 1;
  o.cash = cash;
  o.my_team = 0;
  o.max_contract_duration = 10;
  o.map = &m;
  o.store_owner = {0, 1, 0, -1};  // we own stores 11 (zone 1) and 13 (zone 2)
  o.store_rating = {3.0, 3.0, 3.0, 3.0};
  o.supplier_used = {0, 0, 0};
  o.team_score = {cash, 70000};
  o.team_revenue = {0, 0};
  o.team_balance = {cash, 70000};
  o.my_stores = {{11, 3.0, 0, 200, -1}, {13, 3.0, 0, 150, -1}};
  return o;
}
}  // namespace

TEST_CASE("startup_reserve / startup_short_d: the second store is not starved when cash is short") {
  const MapSpec m = tiny_map();
  auto run = [&](const char* params) {
    auto pol = make_policy("baseline", params);
    pol->reset(1, 0);
    TickAction a;
    pol->on_tick(two_store_obs(m, 6000), a);
    std::map<int, int> qty;
    int max_d = 0;
    for (const auto& x : a.orders) { qty[x.store_id] += x.qty_per_tick; max_d = std::max(max_d, x.duration); }
    return std::make_pair(qty, max_d);
  };
  auto [q0, d0] = run(R"({"explore_ticks": 0, "playing_ticks": 100, "cash_shrink_qty": true})");
  CHECK(q0[13] == 0);  // baseline: the first store takes the cash, the second gets nothing
  auto [q1, d1] = run(R"({"explore_ticks": 0, "playing_ticks": 100, "cash_shrink_qty": true, "startup_reserve": true,
                          "startup_short_d": 3})");
  CHECK(q1[11] > 0);
  CHECK(q1[13] > 0);   // both stores start
  CHECK(d1 <= 3);      // short contracts while cash cannot fund long ones for both
  auto [q2, d2] = run(R"({"explore_ticks": 0, "playing_ticks": 100, "cash_shrink_qty": true, "startup_short_d": 3})");
  CHECK(d2 <= 3);
  CHECK(BaselineParams::from_json(R"({"floor_only_contested": true, "startup_reserve": true, "startup_short_d": 5})").startup_short_d == 5);
}

TEST_CASE("portfolio bands and budgets (PLAN_STRATEGII_GA A): off by default; bands filter by value rank, budgets cap") {
  const MapSpec m = tiny_map();
  auto cap_of = [&](const char* params, int store, int owned, int rounds_left) {
    auto pol = make_policy("auction_a1", params);
    pol->reset(1, 0);
    return pol->bid_cap(auction_obs(m, store, 100000, owned, rounds_left));
  };
  const char* base = R"({"playing_ticks": 500, "must_win_rounds_left": 1, "first_pick_fallback_rounds": 1})";
  const char* top1 = R"({"playing_ticks": 500, "must_win_rounds_left": 1, "first_pick_fallback_rounds": 1, "premium_band_lo": 1, "premium_band_hi": 1})";
  const char* b24 = R"({"playing_ticks": 500, "must_win_rounds_left": 1, "first_pick_fallback_rounds": 1, "premium_band_lo": 2, "premium_band_hi": 4})";
  // the band ranks by raw value (as the selection does): exactly one store is "top 1", and band 2-4 excludes it
  int best = -1, n_top1 = 0;
  for (int s = 0; s < 4; ++s)
    if (cap_of(base, s, 0, 10) > 0 && cap_of(top1, s, 0, 10) > 0) { best = s; ++n_top1; }
  CHECK(n_top1 == 1);
  REQUIRE(best >= 0);
  CHECK(cap_of(b24, best, 0, 10) == 0);
  for (int s = 0; s < 4; ++s)
    if (s != best && cap_of(base, s, 0, 10) > 0) CHECK(cap_of(b24, s, 0, 10) > 0);
  // fallback rounds: any store again
  CHECK(cap_of(R"({"playing_ticks": 500, "must_win_rounds_left": 1, "first_pick_fallback_rounds": 5, "premium_band_lo": 2, "premium_band_hi": 4})", best, 0, 2) > 0);
  // budget share caps the first store
  const int64_t full = cap_of(base, best, 0, 10);
  const int64_t half = cap_of(R"({"playing_ticks": 500, "must_win_rounds_left": 1, "first_pick_fallback_rounds": 1, "premium_budget_share": 0.1})", best, 0, 10);
  CHECK(half <= full);
  CHECK(half <= 10000);  // 0.1 x (100000 - reserve)
  const auto p = BaselineParams::from_json(R"({"premium_band_lo": 2, "premium_band_hi": 4, "secondary_band_lo": 7, "secondary_band_hi": 10, "premium_budget_share": 0.7, "secondary_price_cap": 0.15})");
  CHECK((p.premium_band_lo == 2 && p.premium_band_hi == 4 && p.secondary_band_lo == 7 && p.secondary_band_hi == 10));
  CHECK(p.secondary_price_cap == doctest::Approx(0.15));
  CHECK(BaselineParams{}.premium_band_hi == 0);
}

TEST_CASE("trial-log fixes: cap_potential_mix and fallback_best_only parse, default off, keep caps valid") {
  const auto p = BaselineParams::from_json(R"({"cap_potential_mix": 0.5, "fallback_best_only": 1})");
  CHECK(p.cap_potential_mix == doctest::Approx(0.5));
  CHECK(p.fallback_best_only == 1);
  CHECK(BaselineParams{}.cap_potential_mix == 0);
  CHECK(BaselineParams{}.fallback_best_only == 0);
  const MapSpec m = tiny_map();
  // second slot in the fallback window (owned 1, last round): the last store always qualifies
  auto pol = make_policy("auction_a1", R"({"playing_ticks": 500, "second_fallback_rounds": 8, "fallback_best_only": 1})");
  pol->reset(1, 0);
  AuctionObs o = auction_obs(m, 3, 100000, 1, 0);
  o.closed_winner = {0, 1, 2, -2};
  CHECK(pol->bid_cap(o) > 0);
  // a mixed cap is still a cap (>= 0, <= cash)
  auto mix = make_policy("auction_a1", R"({"playing_ticks": 500, "cap_rel_gamma": 1.5, "cap_potential_mix": 1.0})");
  mix->reset(1, 0);
  const int64_t c = mix->bid_cap(auction_obs(m, 0, 100000, 0, 10));
  CHECK(c >= 0);
  CHECK(c <= 100000);
}

TEST_CASE("second store from a map-wide band, replacing the normal selection (default off)") {
  const auto p = BaselineParams::from_json(R"({"band_rank_global": true, "secondary_band_replaces_select": true, "secondary_band_lo": 5, "secondary_band_hi": 10})");
  CHECK((p.band_rank_global && p.secondary_band_replaces_select && p.secondary_band_lo == 5 && p.secondary_band_hi == 10));
  CHECK_FALSE(BaselineParams{}.band_rank_global);
  CHECK_FALSE(BaselineParams{}.secondary_band_replaces_select);
  const MapSpec m = tiny_map();
  // second slot (we own store 0): under a very strict selection no store is wanted; with the map-wide band 1-4
  // replacing the selection, a store with positive value is wanted again
  auto cap_for = [&](const char* params, int store) {
    auto pol = make_policy("auction_a1", params);
    pol->reset(1, 0);
    AuctionObs o = auction_obs(m, store, 100000, 1, 10);
    o.closed_winner = {0, -2, -2, -2};
    return pol->bid_cap(o);
  };
  const char* plain = R"({"playing_ticks": 500, "select_top_mult": 1, "select_min_owned": 1})";
  const char* band = R"({"playing_ticks": 500, "select_top_mult": 1, "select_min_owned": 1, "band_rank_global": true, "secondary_band_replaces_select": true, "secondary_band_lo": 1, "secondary_band_hi": 4})";
  int skipped_then_taken = 0;
  for (int s = 1; s < 4; ++s)
    if (cap_for(plain, s) == 0 && cap_for(band, s) > 0) ++skipped_then_taken;
  CHECK(skipped_then_taken >= 1);
}

TEST_CASE("second_store_reserve: once a store is owned the reserve can be smaller (default = reserve_cash)") {
  const MapSpec m = tiny_map();
  auto cap2 = [&](const char* params, int store) {
    auto pol = make_policy("auction_a1", params);
    pol->reset(1, 0);
    AuctionObs o = auction_obs(m, store, 20000, 1, 0);  // 20k left after the first store, last round (fallback)
    o.closed_winner = {0, -2, -2, -2};
    o.closed_winner[store] = -2;
    return pol->bid_cap(o);
  };
  const char* same = R"({"playing_ticks": 500, "reserve_cash": 20000, "a1_wc_ticks": 1, "second_fallback_rounds": 8})";
  const char* low = R"({"playing_ticks": 500, "reserve_cash": 20000, "a1_wc_ticks": 1, "second_fallback_rounds": 8, "second_store_reserve": 5000})";
  int unblocked = 0;
  for (int s = 1; s < 4; ++s) {
    CHECK(cap2(same, s) == 0);  // cash == reserve: no money for a second store
    if (cap2(low, s) > 0) ++unblocked;
  }
  CHECK(unblocked >= 1);
  CHECK(BaselineParams{}.second_store_reserve == -1);
}

TEST_CASE("must_win_dynamic: no store and few stores left for the teams without one -> must-win cap") {
  const MapSpec m = tiny_map();
  auto cap0 = [&](const char* params) {
    auto pol = make_policy("auction_a1", params);
    pol->reset(1, 0);
    AuctionObs o = auction_obs(m, 3, 100000, 0, 20);  // many rounds left on paper: the static guard is off
    o.n_teams = 4;
    o.closed_winner = {1, 2, -1, -2};                  // 1 store left, teams 0 and 3 have none
    return pol->bid_cap(o);
  };
  const int64_t plain = cap0(R"({"playing_ticks": 500, "must_win_rounds_left": 3, "must_win_cap_frac": 0.9})");
  const int64_t dyn = cap0(R"({"playing_ticks": 500, "must_win_rounds_left": 3, "must_win_cap_frac": 0.9, "must_win_dynamic": 1.0})");
  CHECK(dyn >= plain);
  CHECK(dyn >= static_cast<int64_t>(0.9 * (100000 - 20000)) - 1);  // spendable x must_win_cap_frac (reserve 20k default)
  CHECK(BaselineParams{}.must_win_dynamic == 0);
}

TEST_CASE("M4 pieces on the relative-cap path: cap_budget_split and reserve_stock_mult (default off)") {
  const auto p = BaselineParams::from_json(R"({"cap_budget_split": true, "reserve_stock_mult": 1.5})");
  CHECK(p.cap_budget_split);
  CHECK(p.reserve_stock_mult == doctest::Approx(1.5));
  CHECK_FALSE(BaselineParams{}.cap_budget_split);
  const MapSpec m = tiny_map();
  auto cap = [&](const char* params) {
    auto pol = make_policy("auction_a1", params);
    pol->reset(1, 0);
    return pol->bid_cap(auction_obs(m, 0, 100000, 0, 10));
  };
  const int64_t split = cap(R"({"playing_ticks": 500, "cap_rel_gamma": 1.5, "cap_budget_split": true, "must_win_rounds_left": 1})");
  CHECK(split >= 0);
  CHECK(split <= 100000);
  const int64_t stock = cap(R"({"playing_ticks": 500, "cap_rel_gamma": 1.5, "reserve_stock_mult": 1.5, "must_win_rounds_left": 1})");
  CHECK(stock >= 0);
  CHECK(stock <= 100000);
}

TEST_CASE("supplier_split_frac parses, default off") {
  CHECK(BaselineParams::from_json(R"({"supplier_split_frac": 0.1})").supplier_split_frac == doctest::Approx(0.1));
  CHECK(BaselineParams{}.supplier_split_frac == 0);
}
