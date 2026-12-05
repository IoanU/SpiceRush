#include "state.hpp"

#include <algorithm>

namespace spicebot {

LiveContract LiveContract::from_event(const json& d) {
  LiveContract c;
  c.id = get_i64(d, "contractId");
  c.supplier_id = get_i64(d, "supplierId");
  c.store_id = get_i64(d, "storeId");
  c.qty = static_cast<int>(get_i64(d, "quantityPerTick"));
  c.offered_price = static_cast<int>(get_i64(d, "offeredPrice"));
  c.duration = static_cast<int>(get_i64(d, "durationTicks"));
  c.start_tick = has(d, "startTick") ? static_cast<int>(get_i64(d, "startTick")) : -1;
  c.end_tick = static_cast<int>(get_i64(d, "endTick"));
  c.status = get_str(d, "status");
  return c;
}

AuctionRound AuctionRound::from_event(const json& d) {
  AuctionRound r;
  r.round_id = get_i64(d, "roundId");
  r.store_name = get_str(d, "storeName");
  r.shelf_capacity = static_cast<int>(get_i64(d, "shelfCapacity"));
  r.high_bid = get_i64(d, "currentHighBid");
  r.leader = get_str(d, "currentLeader");
  r.ends_at_ms = get_i64(d, "endsAtEpochMs");
  r.status = get_str(d, "status");
  for (const auto& z : field(d, "zoneNames"))
    if (z.is_string()) r.zone_names.push_back(z.get<std::string>());
  r.win_outcome = get_str(d, "winOutcome");
  return r;
}

Store* WorldState::store_by_name(const std::string& name) {
  for (auto& [id, s] : stores)
    if (s.name == name) return &s;
  return nullptr;
}

std::vector<const Store*> WorldState::my_stores() const {
  std::vector<const Store*> out;
  if (team_name.empty()) return out;
  for (int64_t id : store_order) {
    auto it = stores.find(id);
    if (it != stores.end() && it->second.owner == team_name) out.push_back(&it->second);
  }
  for (const auto& [id, s] : stores)  // stores not (yet) in the ordered list
    if (s.owner == team_name && std::find(store_order.begin(), store_order.end(), id) == store_order.end())
      out.push_back(&s);
  return out;
}

std::optional<int64_t> WorldState::my_score() const {
  for (const auto& e : leaderboard)
    if (get_str(e, "teamName") == team_name) return get_i64(e, "score");
  return std::nullopt;
}

void WorldState::add_store(int64_t id, const std::string& name) {
  if (id <= 0) return;  // server ids start at 1; never create phantom stores
  auto [it, inserted] = stores.try_emplace(id);
  if (inserted) {
    it->second.id = id;
    it->second.name = name;
  }
  if (std::find(store_order.begin(), store_order.end(), id) == store_order.end()) store_order.push_back(id);
}

void WorldState::apply_game_state(const json& gs) {
  if (has(gs, "phase")) phase = get_str(gs, "phase");
  if (has(gs, "tick")) tick = static_cast<int>(get_i64(gs, "tick"));
  if (field(gs, "auctionSettings").is_object()) auction_settings = gs["auctionSettings"];
  const json& lobby = field(gs, "lobbyTeams");
  if (lobby.is_array() && !lobby.empty()) {
    // NOTE: lists every registered player team, which may exceed the game roster.
    n_teams = static_cast<int>(lobby.size());
    lobby_teams.clear();
    for (const auto& t : lobby) lobby_teams.push_back(get_str(t, "name"));
  }
  const json& sts = field(gs, "stores");
  if (sts.is_array()) {
    std::vector<int64_t> order;
    for (const auto& s : sts) {
      int64_t sid = get_i64(s, "id", -1);
      if (sid <= 0) continue;  // {} entries (see zone-stats)
      order.push_back(sid);
      add_store(sid, get_str(s, "name"));
      Store& st = stores[sid];
      st.name = get_str(s, "name", st.name);
      double r = get_f64(s, "rating", 0.0);
      if (r != 0.0) st.rating = r;  // Python: float(s.get("rating") or st.rating)
      st.owner = get_str(s, "owner");
    }
    for (auto it = stores.begin(); it != stores.end();) {  // map changed (game reset / new game)
      if (std::find(order.begin(), order.end(), it->first) == order.end()) it = stores.erase(it);
      else ++it;
    }
    store_order = order;
  }
  const json& zs = field(gs, "zones");
  if (zs.is_array() && !zs.empty()) {
    std::map<std::string, Zone> nz;
    std::vector<std::string> order;
    for (const auto& z : zs) {
      Zone zone;
      zone.name = get_str(z, "name");
      zone.id = get_i64(z, "id", -1);
      zone.population = static_cast<int>(get_i64(z, "population"));
      auto old = zones.find(zone.name);
      if (old != zones.end()) zone.store_ids = old->second.store_ids;
      order.push_back(zone.name);
      nz[zone.name] = std::move(zone);
    }
    zones = std::move(nz);
    zone_order = std::move(order);
    // zones[].storeIds (organizers' API change 2026-12-04): the full store->zone topology from the first
    // GET /game/state, before any auction or zone-stats event. Older servers omit it -> old path unchanged.
    bool any_ids = false;
    for (const auto& z : zs) any_ids = any_ids || field(z, "storeIds").is_array();
    if (any_ids) {
      for (auto& [id, s] : stores) s.zones.clear();
      for (const auto& z : zs) {
        const std::string zn = get_str(z, "name");
        for (const auto& v : field(z, "storeIds")) {
          if (!v.is_number_integer()) continue;
          const int64_t sid = v.get<int64_t>();
          auto it = stores.find(sid);
          if (sid > 0 && it != stores.end()) it->second.zones.insert(zn);
        }
      }
      rebuild_zone_membership();
      topology_complete = !stores.empty();
      for (const auto& [id, s] : stores)
        if (s.zones.empty()) topology_complete = false;
    }
  }
}

void WorldState::apply_store_detail(const json& d) {
  int64_t sid = get_i64(d, "id", -1);
  if (sid <= 0) return;
  add_store(sid, get_str(d, "name"));
  Store& st = stores[sid];
  if (has(d, "shelfCapacity")) st.shelf_capacity = static_cast<int>(get_i64(d, "shelfCapacity"));
  double r = get_f64(d, "rating", 0.0);
  if (r != 0.0) st.rating = r;
  st.owner = get_str(d, "owner");
  const json& inv = field(d, "inventory");
  if (inv.is_array()) {
    int total = 0;
    for (const auto& i : inv) total += static_cast<int>(get_i64(i, "quantity"));
    st.inventory = total;
  }
  for (const auto& p : field(d, "pricing")) st.price = static_cast<int>(get_i64(p, "price"));
}

void WorldState::apply_suppliers(const json& lst) {
  if (!lst.is_array()) return;
  suppliers.clear();
  supplier_order.clear();
  for (const auto& s : lst) {
    Supplier sp;
    sp.id = get_i64(s, "id");
    sp.name = get_str(s, "name");
    sp.price = static_cast<int>(get_i64(s, "pricePerUnit"));
    sp.capacity = static_cast<int>(get_i64(s, "capacityPerTick"));
    sp.used = static_cast<int>(get_i64(s, "usedCapacity", 0));
    sp.queued = has(s, "queuedQuantity") ? static_cast<int>(get_i64(s, "queuedQuantity")) : -1;
    supplier_order.push_back(sp.id);
    suppliers[sp.id] = sp;
  }
}

void WorldState::apply_map(const json& m) {
  const json& data = field(m, "data");
  if (!data.is_object()) return;
  for (const auto& gs : field(data, "stores")) {
    Store* st = store_by_name(get_str(gs, "name"));
    if (!st) continue;
    if (has(gs, "shelfCapacity")) st->shelf_capacity = static_cast<int>(get_i64(gs, "shelfCapacity"));
    st->zones.clear();
    for (const auto& z : field(gs, "zones"))
      if (z.is_string()) st->zones.insert(z.get<std::string>());
  }
  rebuild_zone_membership();
  topology_complete = !stores.empty();
  for (const auto& [id, s] : stores)
    if (s.zones.empty()) topology_complete = false;
}

void WorldState::rebuild_zone_membership() {
  for (auto& [n, z] : zones) z.store_ids.clear();
  for (const auto& [id, s] : stores)
    for (const auto& zn : s.zones) {
      auto it = zones.find(zn);
      if (it != zones.end()) it->second.store_ids.insert(id);
    }
}

void WorldState::reset_game() {
  contracts.clear();
  terminal_contract_ids.clear();
  new_expired.clear();
  new_cancelled.clear();
  auctions.clear();
  closed_auctions.clear();
}

void WorldState::apply_event(const std::string& name, const json& d) {
  if (name == "tick") {
    tick = static_cast<int>(get_i64(d, "tick", tick));
    phase = get_str(d, "phase", phase);
    const json& lb = field(d, "leaderboard");
    leaderboard = lb.is_array() ? lb : json::array();
    if (!leaderboard.empty()) n_teams = static_cast<int>(leaderboard.size());  // exact roster
    for (const auto& e : leaderboard)
      if (get_str(e, "teamName") == team_name) balance = get_i64(e, "balance", balance);
  } else if (name == "market") {
    for (const auto& s : field(d, "stores")) {
      int64_t sid = get_i64(s, "storeId", -1);
      if (sid <= 0) continue;  // {} entries (see zone-stats)
      add_store(sid, get_str(s, "storeName"));
      Store& st = stores[sid];
      st.rating = get_f64(s, "rating", st.rating);
      st.shelf_capacity = static_cast<int>(get_i64(s, "shelfCapacity", st.shelf_capacity));
      st.inventory = static_cast<int>(get_i64(s, "usedShelfSpace", st.inventory));
      if (!team_name.empty()) st.owner = team_name;
    }
  } else if (name == "contracts") {
    std::map<int64_t, LiveContract> live;
    for (const auto& c : field(d, "contracts")) {
      LiveContract ct = LiveContract::from_event(c);
      live[ct.id] = ct;
    }
    contracts = std::move(live);
    for (const char* key : {"expired", "cancelled"}) {
      for (const auto& cid_j : field(d, key)) {
        int64_t cid = as_i64(cid_j);
        // ids are sent once per connection and replayed from history on reconnect: dedupe
        if (terminal_contract_ids.insert(cid).second)
          (key[0] == 'e' ? new_expired : new_cancelled).push_back(cid);
        contracts.erase(cid);
      }
    }
  } else if (name == "auction") {
    AuctionRound r = AuctionRound::from_event(d);
    if (Store* st = store_by_name(r.store_name)) {
      st->shelf_capacity = r.shelf_capacity;
      if (!r.zone_names.empty()) {
        st->zones = std::set<std::string>(r.zone_names.begin(), r.zone_names.end());
        rebuild_zone_membership();
      }
    }
    if (r.status == "OPEN") {
      auctions[r.round_id] = r;
    } else {
      auctions.erase(r.round_id);
      closed_auctions[r.round_id] = r;
    }
  } else if (name == "zone-stats") {
    for (const auto& z : field(d, "zones")) {
      std::string zn = get_str(z, "zoneName");
      auto [it, inserted] = zones.try_emplace(zn);
      Zone& zone = it->second;
      if (inserted) {
        zone.name = zn;
        zone_order.push_back(zn);
      }
      zone.id = get_i64(z, "zoneId", zone.id);
      zone.population = static_cast<int>(get_i64(z, "population", zone.population));
      zone.store_ids.clear();
      for (const auto& s : field(z, "stores")) {
        // Defensive: an entry without a storeId ({}) must never become a phantom store id 0. ({} entries
        // were seen in the flight records of bots whose heap was being corrupted by the httplib
        // thread_local bug, see third_party/httplib.h; membership then comes from auction zoneNames.)
        int64_t sid = get_i64(s, "storeId", -1);
        if (sid <= 0) continue;
        add_store(sid, get_str(s, "storeName"));
        Store& st = stores[sid];
        st.rating = get_f64(s, "rating", st.rating);
        st.owner = get_str(s, "ownerTeam");
        st.zones.insert(zn);
        zone.store_ids.insert(sid);
      }
    }
    rebuild_zone_membership();  // keeps stores whose entry was {} in every zone they belong to
    topology_complete = true;
  }
}

}  // namespace spicebot
