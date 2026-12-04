// World model assembled from REST reads and SSE events — port of bots/spicebot/state.py.
// Where each fact comes from:
//   phase, tick, auctionSettings, stores (id/name/rating/owner), zones: GET /game/state
//   shelfCapacity: GET /stores/{id} (also `auction` and `market` events)
//   store -> zones: GET /game/map (uploaded maps only), `auction` events (zoneNames), `zone-stats`
//   suppliers (price, capacity, usedCapacity of ACTIVE contracts): GET /suppliers
//   my contracts: ONLY the `contracts` SSE event; my stores' inventory/rating: `market`
//   leaderboard (score, balance, revenue of every team): `tick`
#pragma once
#include <cstdint>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <vector>

#include "util.hpp"

namespace spicebot {

struct Store {
  int64_t id = 0;
  std::string name;
  double rating = 3.0;
  std::string owner;              // "" = unowned
  int shelf_capacity = -1;        // -1 = unknown
  std::set<std::string> zones;    // zone names
  int inventory = 0;              // my stores only (or public visibility)
  int price = -1;                 // my last confirmed price, -1 = unset
};

struct Zone {
  int64_t id = -1;
  std::string name;
  int population = 0;
  std::set<int64_t> store_ids;
};

struct Supplier {
  int64_t id = 0;
  std::string name;
  int price = 0;
  int capacity = 0;
  int used = 0;
  int queued = -1;  // -1 = hidden
};

struct LiveContract {
  int64_t id = 0, supplier_id = 0, store_id = 0;
  int qty = 0, offered_price = 0, duration = 0;
  int start_tick = -1;  // -1 = null (QUEUED)
  int end_tick = 0;
  std::string status;
  static LiveContract from_event(const json& d);
};

struct AuctionRound {
  int64_t round_id = 0;
  std::string store_name;
  int shelf_capacity = 0;
  int64_t high_bid = 0;
  std::string leader;  // "" = none
  int64_t ends_at_ms = 0;
  std::string status;
  std::vector<std::string> zone_names;
  std::string win_outcome;
  static AuctionRound from_event(const json& d);
};

class WorldState {
 public:
  std::string team_name;
  std::string phase = "UNKNOWN";
  int tick = 0;
  int64_t balance = 0;
  json auction_settings = json::object();
  std::map<int64_t, Store> stores;
  std::vector<int64_t> store_order;    // /game/state order (MapSpec order)
  std::map<std::string, Zone> zones;   // by name
  std::vector<std::string> zone_order; // /game/state order, then first-seen
  std::map<int64_t, Supplier> suppliers;
  std::vector<int64_t> supplier_order; // /suppliers order
  std::map<int64_t, LiveContract> contracts;  // live (QUEUED/ACTIVE)
  std::set<int64_t> terminal_contract_ids;
  std::vector<int64_t> new_expired, new_cancelled;  // first seen since the last take_terminal()
  std::map<int64_t, AuctionRound> auctions;         // OPEN
  std::map<int64_t, AuctionRound> closed_auctions;
  json leaderboard = json::array();
  std::vector<std::string> lobby_teams;  // LOBBY roster candidates (may exceed the game roster)
  bool topology_complete = false;
  int n_teams = 0;
  double last_event_recv_ms = 0;

  // helpers
  Store* store_by_name(const std::string& name);
  std::vector<const Store*> my_stores() const;
  int owned_count() const { return static_cast<int>(my_stores().size()); }
  std::optional<int64_t> my_score() const;
  int max_stores() const { return static_cast<int>(get_i64(auction_settings, "maxStoresPerTeam", 2)); }

  // REST
  void apply_game_state(const json& gs);
  void apply_store_detail(const json& d);
  void apply_suppliers(const json& lst);
  void apply_map(const json& m);
  // SSE (tick, market, contracts, auction, zone-stats)
  void apply_event(const std::string& name, const json& d);
  void reset_game();  // clear contract history (game reset / new game)

 private:
  void rebuild_zone_membership();
  void add_store(int64_t id, const std::string& name);
};

}  // namespace spicebot
