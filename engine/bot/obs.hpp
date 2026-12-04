// Live world state -> the engine's policy observations (spice::TickObs / spice::AuctionObs).
// Convention (api.hpp): *_id fields are server ids; vectors "by X index" follow MapSpec order:
//   zones   = /game/state zone order (+ zones first seen in zone-stats),
//   stores  = /game/state store order, suppliers = /suppliers order.
// Team indices: an append-only registry of team names — LOBBY roster order (lobbyTeams) first,
// then every other name as first seen (own team, owners, auction leaders, leaderboard). Indices
// never change during a run, so a policy can keep per-team state across the auction and PLAYING.
#pragma once
#include <string>
#include <vector>

#include "spice/api.hpp"
#include "state.hpp"

namespace spicebot {

class ObsMapper {
 public:
  spice::MapSpec map;              // address stays stable (policies keep obs.map pointers)
  std::vector<std::string> teams;  // index -> team name

  int team_index(const std::string& name);  // registers new names; "" -> -1
  int find_team(const std::string& name) const;
  int store_index(int64_t store_id) const;
  int store_index_by_name(const WorldState& ws, const std::string& name) const;
  int supplier_index(int64_t supplier_id) const;

  void sync(const WorldState& ws);  // teams + map (in place)

  spice::TickObs tick_obs(const WorldState& ws, int tick, int max_contract_duration,
                          std::vector<int64_t> expired_ids, std::vector<int64_t> cancelled_ids);
  spice::AuctionObs auction_obs(const WorldState& ws, const AuctionRound& r, int64_t server_now_ms);
};

}  // namespace spicebot
