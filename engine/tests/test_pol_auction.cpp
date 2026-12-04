// M3a: auction A1 — portfolio overlap, scarcity, working capital, never-DNQ guard in ZONE_PARALLEL.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include "doctest.h"

#include "registry.hpp"

using namespace spice;

namespace {
MapSpec zmap() {  // two zones, three stores in zone 1, one in zone 2
  MapSpec m;
  m.zones = {{1, 1200}, {2, 1200}};
  m.stores = {{11, 400, {1}}, {12, 400, {1}}, {13, 400, {1}}, {14, 400, {2}}};
  m.suppliers = {{1, 10, 2000}, {2, 12, 2000}, {3, 14, 2000}};
  return m;
}
AuctionObs aobs(const MapSpec& m, int store, int owned, int rounds_left, int64_t cash = 1000000) {
  AuctionObs o{};
  o.store_index = store;
  o.leader = -1;
  o.cash = cash;
  o.owned = owned;
  o.rounds_left = rounds_left;
  o.my_team = 0;
  o.n_teams = 2;
  o.max_stores_per_team = 2;
  o.map = &m;
  o.closed_winner.assign(m.stores.size(), -2);
  o.closed_price.assign(m.stores.size(), 0);
  return o;
}
}  // namespace

TEST_CASE("A1: a second store in a zone we already serve is worth less (portfolio overlap)") {
  const MapSpec m = zmap();
  auto p = make_policy("auction_a1", R"({"a1_wc_cycles": 0})");
  p->reset(1, 0);
  AuctionObs first = aobs(m, 1, 0, 10);  // many rounds left: no never-DNQ escalation
  first.closed_winner[0] = 1;  // a rival owns store 11
  const int64_t v_first = p->bid_cap(first);
  AuctionObs same_zone = aobs(m, 2, 1, 10);
  same_zone.closed_winner[0] = 1;
  same_zone.closed_winner[1] = 0;  // we own store 12, same zone as 13
  const int64_t v_same = p->bid_cap(same_zone);
  AuctionObs other_zone = aobs(m, 3, 1, 10);
  other_zone.closed_winner[0] = 1;
  other_zone.closed_winner[1] = 0;
  other_zone.closed_winner[2] = -1;
  const int64_t v_other = p->bid_cap(other_zone);
  CHECK(v_first > 0);
  CHECK(v_same < v_first);
  CHECK(v_other > v_same);
}

TEST_CASE("A1: scarcity — unsold competitors make a store worth more") {
  MapSpec m = zmap();
  m.zones = {{1, 300}, {2, 300}};  // demand below the shelf, so the competitor count matters
  auto p = make_policy("auction_a1", R"({"a1_wc_cycles": 0})");
  p->reset(1, 0);
  AuctionObs crowded = aobs(m, 2, 0, 10);
  crowded.closed_winner[0] = 1;
  crowded.closed_winner[1] = 1;
  AuctionObs empty = aobs(m, 2, 0, 10);
  empty.closed_winner[0] = -1;
  empty.closed_winner[1] = -1;
  CHECK(p->bid_cap(empty) > p->bid_cap(crowded));
}

TEST_CASE("A1: never bids into the store's working capital, but the never-DNQ guard still fires") {
  const MapSpec m = zmap();
  auto wc = make_policy("auction_a1");
  auto nowc = make_policy("auction_a1", R"({"a1_wc_cycles": 0})");
  wc->reset(1, 0);
  nowc->reset(1, 0);
  const AuctionObs poor = aobs(m, 3, 0, 10, 60000);
  CHECK(wc->bid_cap(poor) < nowc->bid_cap(poor));
  const AuctionObs last = aobs(m, 3, 0, 0, 60000);  // last round, no store yet
  CHECK(wc->bid_cap(last) >= static_cast<int64_t>(0.6 * (60000 - 20000)));
}

TEST_CASE("must_win_batch_aware: the guard fires in the final ZONE_PARALLEL batch") {
  const MapSpec m = zmap();
  AuctionObs o = aobs(m, 3, 0, 3, 60000);  // final batch of 4 open rounds: rounds_left = 3
  o.open_rounds = {0, 1, 2, 3};
  auto plain = make_policy("baseline", R"({"value_haircut": 0.0001})");
  auto aware = make_policy("baseline", R"({"value_haircut": 0.0001, "must_win_batch_aware": true})");
  plain->reset(1, 0);
  aware->reset(1, 0);
  int64_t best_plain = 0, best_aware = 0;
  for (int si = 0; si < 4; ++si) {
    o.store_index = si;
    best_plain = std::max(best_plain, plain->bid_cap(o));
    best_aware = std::max(best_aware, aware->bid_cap(o));
  }
  CHECK(best_plain < 1000);                               // Python behaviour: 4 rounds "left" > 3
  CHECK(best_aware >= static_cast<int64_t>(0.6 * 40000));  // fixed: escalates
}

TEST_CASE("must_win_spread: in the final ZONE_PARALLEL batch with no store, bid on every open round") {
  const MapSpec m = zmap();
  AuctionObs o = aobs(m, 0, 0, 3, 60000);  // final batch of 4 open rounds, 1 slot per team
  o.max_stores_per_team = 1;
  o.open_rounds = {0, 1, 2, 3};
  auto one = make_policy("baseline", R"({"must_win_batch_aware": true})");
  auto all = make_policy("baseline", R"({"must_win_batch_aware": true, "must_win_spread": true})");
  one->reset(1, 0);
  all->reset(1, 0);
  int n_one = 0, n_all = 0;
  for (int si = 0; si < 4; ++si) {
    o.store_index = si;
    n_one += one->bid_cap(o) > 0;
    n_all += all->bid_cap(o) > 0;
  }
  CHECK(n_one == 1);
  CHECK(n_all == 4);
}

TEST_CASE("sniper wrapper: interested -> small random bid, uninterested -> 0, play unchanged") {
  const MapSpec m = zmap();
  auto w = make_policy("sniper", R"({"inner": "baseline", "max_bid": 8})");
  w->reset(3, 0);
  for (int k = 0; k < 20; ++k) {
    const int64_t b = w->bid_cap(aobs(m, 0, 0, 10));
    CHECK(b >= 1);
    CHECK(b <= 8);
  }
  CHECK(w->bid_cap(aobs(m, 0, 2, 10)) == 0);  // store limit: inner says 0
}

TEST_CASE("A2: rollouts value a store >= 0, deterministic per seed; no topology -> A1's value") {
  const MapSpec m = zmap();
  auto a = make_policy("auction_a2", R"({"a2_rollouts": 4})");
  auto b = make_policy("auction_a2", R"({"a2_rollouts": 4})");
  a->reset(9, 0);
  b->reset(9, 0);
  const int64_t va = a->bid_cap(aobs(m, 3, 0, 10)), vb = b->bid_cap(aobs(m, 3, 0, 10));
  CHECK(va >= 0);
  CHECK(va == vb);
  MapSpec blind = zmap();
  for (auto& s : blind.stores) s.zones.clear();
  auto a2 = make_policy("auction_a2", R"({"a2_rollouts": 4})");
  auto a1 = make_policy("auction_a1");
  a2->reset(1, 0);
  a1->reset(1, 0);
  CHECK(a2->bid_cap(aobs(blind, 3, 0, 10)) == a1->bid_cap(aobs(blind, 3, 0, 10)));
}
