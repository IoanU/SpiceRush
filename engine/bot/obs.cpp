#include "obs.hpp"

#include <algorithm>

namespace spicebot {

int ObsMapper::find_team(const std::string& name) const {
  if (name.empty()) return -1;
  auto it = std::find(teams.begin(), teams.end(), name);
  return it == teams.end() ? -1 : static_cast<int>(it - teams.begin());
}

int ObsMapper::team_index(const std::string& name) {
  if (name.empty()) return -1;
  int i = find_team(name);
  if (i >= 0) return i;
  teams.push_back(name);
  return static_cast<int>(teams.size()) - 1;
}

int ObsMapper::store_index(int64_t store_id) const {
  for (size_t i = 0; i < map.stores.size(); ++i)
    if (map.stores[i].id == store_id) return static_cast<int>(i);
  return -1;
}

int ObsMapper::store_index_by_name(const WorldState& ws, const std::string& name) const {
  for (const auto& [id, s] : ws.stores)
    if (s.name == name) return store_index(id);
  return -1;
}

int ObsMapper::supplier_index(int64_t supplier_id) const {
  for (size_t i = 0; i < map.suppliers.size(); ++i)
    if (map.suppliers[i].id == supplier_id) return static_cast<int>(i);
  return -1;
}

void ObsMapper::sync(const WorldState& ws) {
  for (const auto& n : ws.lobby_teams) team_index(n);
  team_index(ws.team_name);
  for (const auto& e : ws.leaderboard) team_index(get_str(e, "teamName"));
  for (int64_t id : ws.store_order) {
    auto it = ws.stores.find(id);
    if (it != ws.stores.end()) team_index(it->second.owner);
  }
  for (const auto& [id, r] : ws.auctions) team_index(r.leader);
  for (const auto& [id, r] : ws.closed_auctions) team_index(r.leader);

  // map, rebuilt in place (same MapSpec object)
  map.zones.clear();
  for (const auto& zn : ws.zone_order) {
    auto it = ws.zones.find(zn);
    if (it != ws.zones.end())
      map.zones.push_back({static_cast<int>(it->second.id), it->second.population});
  }
  map.stores.clear();
  for (int64_t id : ws.store_order) {
    auto it = ws.stores.find(id);
    if (it == ws.stores.end()) continue;
    const Store& s = it->second;
    spice::StoreSpec spec{static_cast<int>(id), std::max(0, s.shelf_capacity), {}};
    for (const auto& zn : ws.zone_order)  // zone ids in MapSpec zone order
      if (s.zones.count(zn)) spec.zones.push_back(static_cast<int>(ws.zones.at(zn).id));
    map.stores.push_back(std::move(spec));
  }
  map.suppliers.clear();
  for (int64_t id : ws.supplier_order) {
    const Supplier& sp = ws.suppliers.at(id);
    map.suppliers.push_back({static_cast<int>(id), sp.price, sp.capacity});
  }
  map.seed = 0;
}

spice::TickObs ObsMapper::tick_obs(const WorldState& ws, int tick, int max_contract_duration,
                                   std::vector<int64_t> expired_ids, std::vector<int64_t> cancelled_ids) {
  sync(ws);
  spice::TickObs o{};
  o.tick = tick;
  o.cash = ws.balance;
  o.my_team = find_team(ws.team_name);
  o.max_contract_duration = max_contract_duration;
  o.map = &map;
  for (const Store* s : ws.my_stores())
    o.my_stores.push_back({static_cast<int>(s->id), s->rating, s->inventory, std::max(0, s->shelf_capacity), s->price});
  for (const auto& spec : map.stores) {
    const Store& s = ws.stores.at(spec.id);
    o.store_owner.push_back(find_team(s.owner));
    o.store_rating.push_back(s.rating);
  }
  for (const auto& sp : map.suppliers) o.supplier_used.push_back(ws.suppliers.at(sp.id).used);
  for (const auto& [id, c] : ws.contracts) {
    spice::Contract k{};
    k.id = c.id;
    k.supplier_id = static_cast<int>(c.supplier_id);
    k.store_id = static_cast<int>(c.store_id);
    k.qty_per_tick = c.qty;
    k.offered_price = c.offered_price;
    k.duration = c.duration;
    k.submitted_tick = c.end_tick - c.duration;  // endTick = submittedTick + durationTicks
    k.start_tick = c.start_tick;
    k.active = c.status == "ACTIVE";
    o.my_contracts.push_back(k);
  }
  size_t n = teams.size();
  o.team_score.assign(n, 0);
  o.team_revenue.assign(n, 0);
  o.team_balance.assign(n, 0);
  for (const auto& e : ws.leaderboard) {
    int i = find_team(get_str(e, "teamName"));
    if (i < 0) continue;
    o.team_score[i] = get_i64(e, "score");
    o.team_revenue[i] = get_i64(e, "totalRevenue");
    o.team_balance[i] = get_i64(e, "balance");
  }
  o.expired_ids = std::move(expired_ids);
  o.cancelled_ids = std::move(cancelled_ids);
  return o;
}

spice::AuctionObs ObsMapper::auction_obs(const WorldState& ws, const AuctionRound& r, int64_t server_now_ms) {
  sync(ws);
  spice::AuctionObs o{};
  o.round_id = static_cast<int>(r.round_id);
  o.store_index = store_index_by_name(ws, r.store_name);
  o.high_bid = r.high_bid;
  o.leader = find_team(r.leader);
  o.cash = ws.balance;
  o.owned = ws.owned_count();
  // rounds still to close EXCLUDING the open one (as the engine does); policies add 1 like spicebot
  o.rounds_left = std::max(0, static_cast<int>(ws.stores.size()) - static_cast<int>(ws.closed_auctions.size()) - 1);
  o.my_team = find_team(ws.team_name);
  o.n_teams = std::max(ws.n_teams, static_cast<int>(teams.size()));
  o.max_stores_per_team = ws.max_stores();
  o.ends_at_ms = r.ends_at_ms;
  o.now_ms = server_now_ms;
  if (ws.auctions.size() > 1)
    for (const auto& [id, rr] : ws.auctions) o.open_rounds.push_back(store_index_by_name(ws, rr.store_name));
  o.map = &map;
  o.closed_winner.assign(map.stores.size(), -2);
  o.closed_price.assign(map.stores.size(), 0);
  for (const auto& [id, cr] : ws.closed_auctions) {
    int si = store_index_by_name(ws, cr.store_name);
    if (si < 0) continue;
    // ownership is authoritative in /game/state (ZONE_PARALLEL fallback awards)
    const std::string& owner = ws.stores.at(map.stores[si].id).owner;
    o.closed_winner[si] = find_team(owner);
    o.closed_price[si] = (!owner.empty() && owner == cr.leader) ? cr.high_bid : 0;
    // the leader at close did not get the store: its payment failed / it was full -> fallback award (X23 #7)
    if (!cr.leader.empty() && owner != cr.leader) {
      const int lt = find_team(cr.leader);
      if (lt >= 0) {
        if (o.team_failed.size() < teams.size()) o.team_failed.resize(teams.size(), 0);
        o.team_failed[lt] = 1;
      }
    }
  }
  // rivals' balances: GET /leaderboard and the per-tick stream list every team (X23 #1); -1 = not listed
  if (!ws.leaderboard.empty()) {
    o.team_balance.assign(teams.size(), -1);
    for (const auto& e : ws.leaderboard) {
      const int i = find_team(get_str(e, "teamName"));
      if (i >= 0 && i < static_cast<int>(o.team_balance.size())) o.team_balance[i] = get_i64(e, "balance");
    }
  }
  o.min_bid = get_i64(ws.auction_settings, "minBid", 1);
  o.max_bid = get_i64(ws.auction_settings, "maxBid", 0);
  return o;
}

}  // namespace spicebot
