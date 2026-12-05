// X2: SSE parser on recorded frames (Spring SseEmitter format) + world-state updates.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include "doctest.h"
#include "sse.hpp"
#include "state.hpp"

using namespace spicebot;

namespace {
// Frames as the server writes them (Spring: "event:name" / "data:json", no space), from a local match.
const char* kRecorded =
    "event:tick\ndata:{\"tick\":0,\"phase\":\"AUCTION\",\"leaderboard\":[]}\n\n"
    ":keep-alive comment\n\n"
    "event:auction\ndata:{\"roundId\":7,\"storeName\":\"B\",\"shelfCapacity\":300,\"currentHighBid\":5,"
    "\"currentLeader\":\"Team Beta\",\"endsAtEpochMs\":1796390401000,\"restricted\":false,\"status\":\"OPEN\","
    "\"zoneNames\":[\"Z1\",\"Z2\"],\"winOutcome\":null}\n\n"
    "event:heartbeat\ndata:{}\n\n"
    "event:contracts\ndata:{\"contracts\":[{\"contractId\":5,\"supplierId\":2,\"supplierName\":\"x\",\"storeId\":1,"
    "\"quantityPerTick\":10,\"offeredPrice\":18,\"durationTicks\":5,\"startTick\":null,\"endTick\":8,"
    "\"status\":\"QUEUED\"}],\"expired\":[],\"cancelled\":[]}\n\n";

std::vector<std::pair<std::string, std::string>> parse_all(const std::string& raw, size_t chunk) {
  SseParser p;
  std::vector<std::pair<std::string, std::string>> out;
  for (size_t i = 0; i < raw.size(); i += chunk)
    p.feed(std::string_view(raw).substr(i, chunk), [&](const std::string& e, const std::string& d) { out.emplace_back(e, d); });
  return out;
}

WorldState base_state() {
  WorldState s;
  s.team_name = "Team Alpha";
  s.apply_game_state(json::parse(R"({
    "phase": "LOBBY", "tick": 0,
    "auctionSettings": {"maxStoresPerTeam": 2, "bidCooldownMs": 500},
    "lobbyTeams": [{"name": "Team Alpha"}, {"name": "Team Beta"}],
    "stores": [{"id": 1, "name": "A", "rating": 3.0, "owner": null},
               {"id": 2, "name": "B", "rating": 3.0, "owner": null}],
    "zones": [{"id": 10, "name": "Z1", "population": 100}, {"id": 11, "name": "Z2", "population": 50}]})"));
  return s;
}
}  // namespace

TEST_CASE("frame parsing, both spacing styles") {
  auto a = parse_sse_lines({"event:tick", R"(data:{"tick":1})"});
  REQUIRE(a);
  CHECK(a->first == "tick");
  CHECK(a->second == R"({"tick":1})");
  auto b = parse_sse_lines({"event: tick", "data: {}"});
  CHECK(b->first == "tick");
  CHECK(b->second == "{}");
  CHECK_FALSE(parse_sse_lines({":comment"}));
  auto c = parse_sse_lines({"data:a", "data:b"});
  CHECK(c->first == "message");
  CHECK(c->second == "a\nb");
}

TEST_CASE("recorded stream parses identically for every chunking and CRLF") {
  std::string raw = kRecorded;
  auto ref = parse_all(raw, raw.size());
  REQUIRE(ref.size() == 4);  // the comment frame is dropped
  CHECK(ref[0].first == "tick");
  CHECK(ref[1].first == "auction");
  CHECK(ref[2].first == "heartbeat");
  CHECK(ref[3].first == "contracts");
  for (size_t chunk : {1u, 2u, 7u, 64u}) CHECK(parse_all(raw, chunk) == ref);
  std::string crlf;
  for (char ch : raw) {
    if (ch == '\n') crlf += "\r\n";
    else crlf += ch;
  }
  CHECK(parse_all(crlf, 5) == ref);
  // an incomplete trailing frame is held back until its blank line arrives
  SseParser p;
  int n = 0;
  p.feed("event:tick\ndata:{}\n", [&](const std::string&, const std::string&) { ++n; });
  CHECK(n == 0);
  p.feed("\n", [&](const std::string&, const std::string&) { ++n; });
  CHECK(n == 1);
}

TEST_CASE("payloads become JSON; recorded frames update the world state") {
  WorldState s = base_state();
  CHECK(s.n_teams == 2);
  for (auto& [ev, data] : parse_all(kRecorded, 13)) s.apply_event(ev, sse_payload(data));
  CHECK(s.phase == "AUCTION");
  REQUIRE(s.auctions.count(7));
  CHECK(s.auctions[7].high_bid == 5);
  CHECK(s.auctions[7].leader == "Team Beta");
  CHECK(s.stores[2].shelf_capacity == 300);
  CHECK(s.stores[2].zones == std::set<std::string>{"Z1", "Z2"});
  CHECK(s.zones["Z1"].store_ids == std::set<int64_t>{2});
  REQUIRE(s.contracts.count(5));
  CHECK(s.contracts[5].start_tick == -1);
  CHECK(s.contracts[5].end_tick == 8);
  CHECK(sse_payload("").is_null());
  CHECK(sse_payload("not json") == "not json");
}

TEST_CASE("auction close, playing events, terminal-id dedupe") {
  WorldState s = base_state();
  s.apply_event("auction", json::parse(R"({"roundId":7,"storeName":"B","shelfCapacity":300,"currentHighBid":9,
      "currentLeader":"Team Alpha","endsAtEpochMs":1,"status":"CLOSED","zoneNames":["Z1","Z2"],"winOutcome":"HIGH_BIDDER"})"));
  CHECK(s.auctions.empty());
  CHECK(s.closed_auctions[7].win_outcome == "HIGH_BIDDER");
  s.apply_event("tick", json::parse(R"({"tick":3,"phase":"PLAYING","leaderboard":[
      {"teamName":"Team Alpha","score":101,"balance":90,"totalRevenue":5},
      {"teamName":"Team Beta","score":99,"balance":99,"totalRevenue":0}]})"));
  CHECK(s.tick == 3);
  CHECK(s.balance == 90);
  CHECK(s.n_teams == 2);
  CHECK(s.my_score().value() == 101);
  s.apply_event("market", json::parse(R"({"stores":[{"storeId":1,"storeName":"A","rating":3.1,"shelfCapacity":400,
      "usedShelfSpace":12,"inventory":[]}]})"));
  REQUIRE(s.my_stores().size() == 1);
  CHECK(s.stores[1].inventory == 12);
  s.apply_event("contracts", json::parse(R"({"contracts":[{"contractId":5,"supplierId":2,"storeId":1,
      "quantityPerTick":10,"offeredPrice":18,"durationTicks":5,"startTick":4,"endTick":8,"status":"ACTIVE"}]})"));
  CHECK(s.contracts[5].start_tick == 4);
  s.apply_event("contracts", json::parse(R"({"contracts":[],"cancelled":[5],"expired":[3]})"));
  CHECK(s.contracts.empty());
  CHECK(s.new_cancelled == std::vector<int64_t>{5});
  CHECK(s.new_expired == std::vector<int64_t>{3});
  s.new_cancelled.clear();
  s.new_expired.clear();
  // replayed on reconnect: not reported again
  s.apply_event("contracts", json::parse(R"({"contracts":[],"cancelled":[5],"expired":[3,4]})"));
  CHECK(s.new_cancelled.empty());
  CHECK(s.new_expired == std::vector<int64_t>{4});
  s.apply_event("zone-stats", json::parse(R"({"zones":[{"zoneId":10,"zoneName":"Z1","population":100,"stores":[
      {"storeId":1,"storeName":"A","rating":3.1,"ownerTeam":"Team Alpha"},
      {"storeId":2,"storeName":"B","rating":2.9,"ownerTeam":"Team Beta"}]}]})"));
  CHECK(s.topology_complete);
  CHECK(s.zones["Z1"].store_ids == std::set<int64_t>{1, 2});
  CHECK(s.stores[2].owner == "Team Beta");
}

TEST_CASE("zone-stats with {} store entries never creates a phantom store") {
  // defensive: shape seen in flight records of bots hit by the httplib thread_local heap corruption
  WorldState s;
  s.apply_game_state(json::parse(R"({"phase":"AUCTION","stores":[{"id":1,"name":"A"},{"id":3,"name":"C"}]})"));
  s.apply_event("auction", json::parse(R"({"roundId":7,"status":"CLOSED","storeName":"C","zoneNames":["Z1","Z2"],
      "currentHighBid":0,"currentLeader":null,"endsAtEpochMs":1,"shelfCapacity":390})"));
  s.apply_event("zone-stats", json::parse(R"({"zones":[
      {"zoneId":10,"zoneName":"Z1","population":100,"stores":[{},{"storeId":1,"storeName":"A","rating":3.1,"ownerTeam":"Team Alpha"}]},
      {"zoneId":11,"zoneName":"Z2","population":200,"stores":[{"storeId":1,"storeName":"A","rating":3.1,"ownerTeam":"Team Alpha"},{}]}]})"));
  CHECK(s.stores.count(0) == 0);
  CHECK(s.zones["Z1"].store_ids == std::set<int64_t>{1, 3});  // C kept via its auction zoneNames
  CHECK(s.zones["Z2"].store_ids == std::set<int64_t>{1, 3});
  s.apply_event("market", json::parse(R"({"stores":[{},{"storeId":1,"storeName":"A","rating":3.0}]})"));
  CHECK(s.stores.count(0) == 0);
  s.apply_game_state(json::parse(R"({"phase":"PLAYING","stores":[{},{"id":1,"name":"A"}]})"));
  CHECK(s.stores.count(0) == 0);
  s.apply_store_detail(json::parse("{}"));
  CHECK(s.stores.count(0) == 0);
}

TEST_CASE("zones[].storeIds give the full topology from GET /game/state") {
  // organizers' API change 2026-12-04; a store may serve several zones; unknown ids are ignored
  WorldState s;
  s.apply_game_state(json::parse(R"({"phase":"AUCTION","stores":[{"id":1,"name":"A"},{"id":2,"name":"B"},{"id":3,"name":"C"}],
      "zones":[{"id":10,"name":"Z1","population":100,"storeIds":[1,2]},{"id":11,"name":"Z2","population":50,"storeIds":[2,3,99]}]})"));
  CHECK(s.zones["Z1"].store_ids == std::set<int64_t>{1, 2});
  CHECK(s.zones["Z2"].store_ids == std::set<int64_t>{2, 3});
  CHECK(s.stores[2].zones == std::set<std::string>{"Z1", "Z2"});
  CHECK(s.topology_complete);
  WorldState old;  // older server: no storeIds -> topology unknown until events
  old.apply_game_state(json::parse(R"({"phase":"AUCTION","stores":[{"id":1,"name":"A"}],"zones":[{"id":10,"name":"Z1","population":100}]})"));
  CHECK_FALSE(old.topology_complete);
}

TEST_CASE("event queue and backoff") {
  EventQueue q;
  CHECK_FALSE(q.pop(1));
  q.push({"tick", json{{"tick", 1}}, 5.0});
  auto e = q.pop(1);
  REQUIRE(e);
  CHECK(e->name == "tick");
  BackoffPolicy b;
  CHECK(b.next() == 500);
  CHECK(b.next() == 1000);
  for (int i = 0; i < 10; ++i) b.next();
  CHECK(b.next() == 10000);
  b.reset();
  CHECK(b.next() == 500);
}
