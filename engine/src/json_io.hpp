// JSON <-> engine structs (X owns). Shared by the C ABI and the batch runner.
// Keys mirror the C++ field names; settings.auction is "SEQUENTIAL" | "ZONE_PARALLEL".
#pragma once
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

#include "json.hpp"
#include "registry.hpp"
#include "script_policy.hpp"
#include "spice/api.hpp"

namespace spice::detail {
using nlohmann::json;

inline json map_to_json(const MapSpec& m) {
  json j;
  j["seed"] = m.seed;
  for (const auto& z : m.zones) j["zones"].push_back({{"id", z.id}, {"population", z.population}});
  for (const auto& s : m.stores)
    j["stores"].push_back({{"id", s.id}, {"shelf_capacity", s.shelf_capacity}, {"zones", s.zones}});
  for (const auto& k : m.suppliers)
    j["suppliers"].push_back({{"id", k.id}, {"price", k.price}, {"capacity", k.capacity}});
  return j;
}

inline MapSpec map_from_json(const json& j) {
  if (j.is_string()) {
    if (j.get<std::string>() == "default") return default_map();
    throw std::invalid_argument("unknown map name: " + j.get<std::string>());
  }
  if (j.contains("generate"))  // {"generate": seed, "players": n} -> Las Vegas generator (X4)
    return generate_map(j.at("generate").get<uint64_t>(), j.value("players", 8), j.value("stores_per_player", 3));
  MapSpec m;
  m.seed = j.value("seed", uint64_t{0});
  for (const auto& z : j.at("zones")) m.zones.push_back({z.at("id").get<int>(), z.at("population").get<int>()});
  for (const auto& s : j.at("stores"))
    m.stores.push_back({s.at("id").get<int>(), s.at("shelf_capacity").get<int>(), s.at("zones").get<std::vector<int>>()});
  for (const auto& k : j.at("suppliers"))
    m.suppliers.push_back({k.at("id").get<int>(), k.at("price").get<int>(), k.at("capacity").get<int>()});
  return m;
}

inline GameSettings settings_from_json(const json& j) {
  GameSettings g;
  if (j.is_null()) return g;
#define SPICE_F(name) if (j.contains(#name)) j.at(#name).get_to(g.name)
  SPICE_F(playing_ticks); SPICE_F(n_teams); SPICE_F(starting_cash); SPICE_F(max_stores_per_team);
  SPICE_F(demand_per_customer); SPICE_F(elasticity_k); SPICE_F(cancel_penalty_pct); SPICE_F(initial_rating);
  SPICE_F(max_contract_fraction); SPICE_F(fulfillment_target); SPICE_F(reward_scale); SPICE_F(penalty_scale);
  SPICE_F(rating_delta_scale); SPICE_F(rating_floor); SPICE_F(rating_ceiling); SPICE_F(bid_increment);
  SPICE_F(snipe_prob); SPICE_F(min_bid); SPICE_F(max_bid); SPICE_F(auction_order);
#undef SPICE_F
  if (j.contains("auction")) {
    auto a = j.at("auction").get<std::string>();
    if (a == "SEQUENTIAL") g.auction = AuctionStrategy::Sequential;
    else if (a == "ZONE_PARALLEL") g.auction = AuctionStrategy::ZoneParallel;
    else throw std::invalid_argument("unknown auction strategy: " + a);
  }
  return g;
}

// "name" | {"name": ..., "params": {...}}; "script" is the engine's replay fixture.
inline std::unique_ptr<Policy> policy_from_json(const json& j) {
  std::string name = j.is_string() ? j.get<std::string>() : j.at("name").get<std::string>();
  json params = j.is_object() && j.contains("params") ? j["params"] : json::object();
  if (name == "script") return std::make_unique<ScriptPolicy>(params);
  return make_policy(name, params.dump());
}

inline json result_to_json(const GameResult& r, const MapSpec& m) {
  json j;
  j["game_seed"] = r.game_seed;
  j["scores"] = r.scores;
  j["stores_won"] = r.stores_won;
  j["store_profit"] = r.store_profit;
  std::vector<int> ids;
  for (const auto& s : m.stores) ids.push_back(s.id);
  j["store_ids"] = ids;
  j["auction"] = json::array();
  for (const auto& a : r.auction)
    j["auction"].push_back({{"store_index", a.store_index}, {"store_id", m.stores[a.store_index].id},
                            {"winner", a.winner}, {"price", a.price}, {"order", a.order}});
  if (!r.ticks.empty()) {
    j["ticks"] = json::array();
    for (const auto& t : r.ticks)
      j["ticks"].push_back({{"tick", t.tick}, {"team", t.team}, {"store_index", t.store_index},
                            {"store_id", m.stores[t.store_index].id}, {"price", t.price},
                            {"customers", t.customers}, {"willing", t.willing}, {"sold", t.sold},
                            {"stock_before", t.stock_before}, {"rating_before", t.rating_before},
                            {"rating_after", t.rating_after}});
  }
  if (!r.bids.empty()) {
    j["bids"] = json::array();
    for (const auto& b : r.bids)
      j["bids"].push_back({{"order", b.order}, {"store_id", m.stores[b.store_index].id}, {"team", b.team}, {"amount", b.amount}});
  }
  if (!r.team_ticks.empty()) {
    j["team_ticks"] = json::array();
    for (const auto& t : r.team_ticks)
      j["team_ticks"].push_back({{"tick", t.tick}, {"team", t.team}, {"cash", t.cash}, {"score", t.score},
                                 {"revenue", t.revenue}});
  }
  return j;
}

}  // namespace spice::detail
