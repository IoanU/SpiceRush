// X2: live world state -> TickObs / AuctionObs mapping (indices per MapSpec order) + policy round trip.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include "doctest.h"
#include "obs.hpp"
#include "registry.hpp"
#include "runtime.hpp"

using namespace spicebot;

namespace {
WorldState world() {
  WorldState s;
  s.team_name = "Team Beta";
  s.apply_game_state(json::parse(R"({
    "phase": "LOBBY", "tick": 0,
    "auctionSettings": {"maxStoresPerTeam": 2, "minBid": 1},
    "lobbyTeams": [{"name": "Team Alpha"}, {"name": "Team Beta"}, {"name": "Team Gamma"}],
    "stores": [{"id": 30, "name": "S30", "rating": 3.0, "owner": null},
               {"id": 10, "name": "S10", "rating": 3.0, "owner": null},
               {"id": 20, "name": "S20", "rating": 3.0, "owner": null}],
    "zones": [{"id": 7, "name": "North", "population": 900}, {"id": 3, "name": "South", "population": 400}]})"));
  s.apply_suppliers(json::parse(R"([
    {"id": 5, "name": "x", "pricePerUnit": 21, "capacityPerTick": 500, "usedCapacity": 40},
    {"id": 2, "name": "y", "pricePerUnit": 18, "capacityPerTick": 800, "usedCapacity": 0}])"));
  s.apply_store_detail(json::parse(R"({"id": 30, "name": "S30", "shelfCapacity": 300, "rating": 3.0})"));
  s.apply_store_detail(json::parse(R"({"id": 10, "name": "S10", "shelfCapacity": 100, "rating": 3.0})"));
  s.apply_store_detail(json::parse(R"({"id": 20, "name": "S20", "shelfCapacity": 200, "rating": 3.0})"));
  return s;
}
}  // namespace

TEST_CASE("MapSpec follows server order; topology learned from auction events") {
  WorldState s = world();
  s.apply_event("auction", json::parse(R"({"roundId":1,"storeName":"S10","shelfCapacity":100,"currentHighBid":0,
      "currentLeader":null,"endsAtEpochMs":5000,"status":"OPEN","zoneNames":["South","North"]})"));
  ObsMapper m;
  m.sync(s);
  REQUIRE(m.map.zones.size() == 2);
  CHECK(m.map.zones[0].id == 7);
  CHECK(m.map.zones[0].population == 900);
  REQUIRE(m.map.stores.size() == 3);
  CHECK(m.map.stores[0].id == 30);
  CHECK(m.map.stores[1].id == 10);
  CHECK(m.map.stores[1].shelf_capacity == 100);
  CHECK(m.map.stores[1].zones == std::vector<int>{7, 3});  // zone ids in MapSpec zone order
  CHECK(m.map.stores[0].zones.empty());                     // not yet known
  REQUIRE(m.map.suppliers.size() == 2);
  CHECK(m.map.suppliers[0].id == 5);
  CHECK(m.map.suppliers[1].price == 18);
  CHECK(m.teams == std::vector<std::string>{"Team Alpha", "Team Beta", "Team Gamma"});
  const spice::MapSpec* addr = &m.map;
  m.sync(s);
  CHECK(addr == &m.map);  // stable pointer for policies
}

TEST_CASE("AuctionObs") {
  WorldState s = world();
  s.balance = 100000;
  s.apply_event("auction", json::parse(R"({"roundId":1,"storeName":"S30","shelfCapacity":300,"currentHighBid":900,
      "currentLeader":"Team Alpha","endsAtEpochMs":5000,"status":"CLOSED","zoneNames":["North"],"winOutcome":"HIGH_BIDDER"})"));
  s.stores[30].owner = "Team Alpha";  // /game/state refresh after CLOSED
  s.apply_event("auction", json::parse(R"({"roundId":2,"storeName":"S20","shelfCapacity":200,"currentHighBid":40,
      "currentLeader":"Team Gamma","endsAtEpochMs":9000,"status":"OPEN","zoneNames":["South"]})"));
  ObsMapper m;
  auto o = m.auction_obs(s, s.auctions.at(2), 8500);
  CHECK(o.round_id == 2);
  CHECK(o.store_index == 2);
  CHECK(o.high_bid == 40);
  CHECK(o.leader == 2);
  CHECK(o.my_team == 1);
  CHECK(o.n_teams == 3);
  CHECK(o.cash == 100000);
  CHECK(o.owned == 0);
  CHECK(o.rounds_left == 1);  // 3 stores, 1 closed, 1 open -> 1 still to come (engine convention)
  CHECK(o.max_stores_per_team == 2);
  CHECK(o.ends_at_ms == 9000);
  CHECK(o.now_ms == 8500);
  CHECK(o.open_rounds.empty());  // one open round = sequential
  CHECK(o.map == &m.map);
  CHECK(o.closed_winner == std::vector<int>{0, -2, -2});
  CHECK(o.closed_price == std::vector<int64_t>{900, 0, 0});
}

TEST_CASE("TickObs") {
  WorldState s = world();
  s.stores[10].owner = "Team Beta";
  s.stores[10].price = 33;
  s.stores[20].owner = "Team Delta";  // a team not in the lobby list gets the next index
  s.apply_event("tick", json::parse(R"({"tick":4,"phase":"PLAYING","leaderboard":[
      {"teamName":"Team Beta","score":101000,"balance":90000,"totalRevenue":700},
      {"teamName":"Team Alpha","score":99000,"balance":99000,"totalRevenue":0}]})"));
  s.apply_event("market", json::parse(R"({"stores":[{"storeId":10,"storeName":"S10","rating":3.2,"shelfCapacity":100,
      "usedShelfSpace":17}]})"));
  s.apply_event("contracts", json::parse(R"({"contracts":[
      {"contractId":8,"supplierId":2,"storeId":10,"quantityPerTick":12,"offeredPrice":18,"durationTicks":5,
       "startTick":3,"endTick":7,"status":"ACTIVE"},
      {"contractId":9,"supplierId":5,"storeId":10,"quantityPerTick":5,"offeredPrice":21,"durationTicks":5,
       "startTick":null,"endTick":9,"status":"QUEUED"}],"expired":[6]})"));
  ObsMapper m;
  auto o = m.tick_obs(s, 4, 5, s.new_expired, s.new_cancelled);
  CHECK(o.tick == 4);
  CHECK(o.cash == 90000);
  CHECK(o.my_team == 1);
  CHECK(o.max_contract_duration == 5);
  REQUIRE(o.my_stores.size() == 1);
  CHECK(o.my_stores[0].store_id == 10);
  CHECK(o.my_stores[0].inventory == 17);
  CHECK(o.my_stores[0].shelf_capacity == 100);
  CHECK(o.my_stores[0].price == 33);
  CHECK(o.my_stores[0].rating == doctest::Approx(3.2));
  CHECK(o.store_owner == std::vector<int>{-1, 1, 3});
  CHECK(o.store_rating[1] == doctest::Approx(3.2));
  CHECK(o.supplier_used == std::vector<int>{40, 0});
  REQUIRE(o.my_contracts.size() == 2);
  CHECK(o.my_contracts[0].id == 8);
  CHECK(o.my_contracts[0].active);
  CHECK(o.my_contracts[0].submitted_tick == 2);
  CHECK(o.my_contracts[0].start_tick == 3);
  CHECK_FALSE(o.my_contracts[1].active);
  CHECK(o.my_contracts[1].start_tick == -1);
  CHECK(o.team_score == std::vector<int64_t>{99000, 101000, 0, 0});
  CHECK(o.team_revenue[1] == 700);
  CHECK(o.team_balance[0] == 99000);
  CHECK(o.expired_ids == std::vector<int64_t>{6});
  CHECK(o.cancelled_ids.empty());
}

TEST_CASE("registry policy consumes the mapped observation") {
  WorldState s = world();
  s.stores[10].owner = "Team Beta";
  ObsMapper m;
  auto obs = m.tick_obs(s, 0, 5, {}, {});
  auto p = spice::make_policy("fixed");
  p->reset(1, obs.my_team);
  spice::TickAction act;
  p->on_tick(obs, act);
  REQUIRE(act.prices.size() == 1);
  CHECK(act.prices[0].store_id == 10);
  auto ao = m.auction_obs(s, AuctionRound{}, 0);
  CHECK(p->bid_cap(ao) >= 0);
}

TEST_CASE("contract duration cap formula") {
  CHECK(duration_cap_for(50, 0.1) == 5);
  CHECK(duration_cap_for(5, 0.1) == 1);
  CHECK(duration_cap_for(1000, 0.1) == 100);
  CHECK(duration_cap_for(3, 1.0) == 3);
}
