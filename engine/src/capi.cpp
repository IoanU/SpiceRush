// C ABI for Python (ctypes) and any other language. Same code on Windows (.dll) and Linux (.so).
// X owns this file. Every function: plain C types, returns 0 on success / negative on error,
// writes JSON into caller-provided buffers (no memory crosses the boundary).
//   -1 bad input / exception (the message is written to `out` as {"error": ...} when it fits)
//   -2 no buffer   -3 buffer too small (retry with a bigger one)
// ABI history: 1 = spice_abi_version, spice_policy_names; 2 = + spice_run_one, spice_eval;
// 3 = + spice_run_batch.
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <exception>
#include <memory>
#include <string>
#include <vector>

#include "batch.hpp"
#include "econ.hpp"
#include "engine_internal.hpp"
#include "json.hpp"
#include "json_io.hpp"
#include "mapgen_stats.hpp"
#include "registry.hpp"
#include "spice/api.hpp"

#if defined(_WIN32)
#define SPICE_EXPORT extern "C" __declspec(dllexport)
#else
#define SPICE_EXPORT extern "C" __attribute__((visibility("default")))
#endif

namespace {
using nlohmann::json;

int write_out(const std::string& s, char* out, int cap) {
  if (!out || cap <= 0) return -2;
  if (static_cast<int>(s.size()) + 1 > cap) return -3;  // buffer too small
  std::memcpy(out, s.c_str(), s.size() + 1);
  return 0;
}
int write_error(const char* what, char* out, int cap) {
  write_out(json{{"error", what}}.dump(), out, cap);
  return -1;
}

// Engine kernels exposed one by one, so tests can compare them with spicebot.econ.
json eval(const json& req) {
  using namespace spice::detail;
  const std::string op = req.at("op").get<std::string>();
  if (op == "refund") {
    int64_t start = req.contains("start_tick") && !req["start_tick"].is_null() ? req["start_tick"].get<int64_t>() : -1;
    return {{"refund", contract_refund(req.at("offered_price"), req.at("qty"), req.at("duration"), req.at("end_tick"),
                                       start, req.at("current_tick"), req.value("penalty_pct", int64_t{20}))}};
  }
  if (op == "allocate") {
    auto demand = req.at("demand").get<std::vector<int>>();
    if (demand.size() > 16) throw std::invalid_argument("allocate: at most 16 zones");
    std::vector<int> out(demand.size());
    allocate_stock(req.at("stock").get<int64_t>(), demand.data(), static_cast<int>(demand.size()), out.data());
    return {{"allocated", out}};
  }
  if (op == "max_duration") {
    return {{"max_duration", max_contract_duration(req.at("playing_ticks"), req.value("fraction", 0.1))}};
  }
  if (op == "default_map") return map_to_json(spice::default_map());
  if (op == "generate_map_stats") {  // {"seeds": n, "players": p} -> attempts histogram + rejection reasons
    std::vector<int> attempts; int rej[4] = {0, 0, 0, 0};
    for (int i = 1; i <= req.value("seeds", 1000); ++i) {
      spice::detail::GenStats st;
      spice::detail::generate_map_stats(static_cast<uint64_t>(i), req.value("players", 8), st);
      attempts.push_back(st.attempts);
      for (int k = 0; k < 4; ++k) rej[k] += st.rejected[k];
    }
    return {{"attempts", attempts}, {"rejected", {rej[0], rej[1], rej[2], rej[3]}},
            {"reasons", {"zone assignment stuck", "monopoly zone", "zone too crowded", "no price spread"}}};
  }
  if (op == "generate_map") return map_to_json(spice::generate_map(req.at("seed").get<uint64_t>(), req.value("players", 8), req.value("stores_per_player", 3)));
  if (op == "generate_map_gen") {  // the same map as generate_map + the hidden generator parameters drawn for it
    spice::detail::GenStats st;
    const auto m = spice::detail::generate_map_stats(req.at("seed").get<uint64_t>(), req.value("players", 8), st,
                                                     req.value("stores_per_player", 3));
    return {{"map", map_to_json(m)},
            {"gen", {{"population_per_player", st.population_per_player}, {"population_variation_pct", st.population_variation_pct},
                     {"target_stores_per_zone", st.target_stores_per_zone},
                     {"zones_per_store", {st.zones_per_store[0], st.zones_per_store[1], st.zones_per_store[2], st.zones_per_store[3]}},
                     {"supplier_count", st.supplier_count}, {"supplier_variation_pct", st.supplier_variation_pct},
                     {"supplier_capacity_multiplier", st.supplier_capacity_multiplier}, {"base_price", st.base_price},
                     {"gen_demand_per_customer", st.gen_demand_per_customer}, {"shelf_factor", st.shelf_factor}}}};
  }
  if (op == "sample_settings") { auto g = spice::sample_settings(req.at("seed").get<uint64_t>()); return {{"playing_ticks", g.playing_ticks}, {"n_teams", g.n_teams}, {"max_stores_per_team", g.max_stores_per_team}, {"demand_per_customer", g.demand_per_customer}, {"elasticity_k", g.elasticity_k}, {"cancel_penalty_pct", g.cancel_penalty_pct}, {"initial_rating", g.initial_rating}, {"zone_parallel", g.auction == spice::AuctionStrategy::ZoneParallel}}; }
  if (op == "batches") return {{"batches", zone_parallel_batches(map_from_json(req.at("map")))}};
  if (op == "bid_cap") {  // debugging: what a policy wants for one auction state (a fresh policy per call)
    // {"map", "policy": {"name", "params"}, "team", "seed", "obs": {store_index, cash, owned, rounds_left, n_teams,
    //  max_stores_per_team, high_bid, closed_winner[], closed_price[]}} -> {"cap", "floor", "explain"}
    const spice::MapSpec m = map_from_json(req.at("map"));
    const json& pj = req.at("policy");
    auto pol = spice::make_policy(pj.at("name").get<std::string>(), pj.value("params", json::object()).dump());
    const int team = req.value("team", 0);
    pol->reset(req.value("seed", uint64_t{1}), team);
    const json& oj = req.at("obs");
    spice::AuctionObs o{};
    o.round_id = 1;
    o.store_index = oj.at("store_index");
    o.high_bid = oj.value("high_bid", int64_t{0});
    o.leader = -1;
    o.cash = oj.at("cash");
    o.owned = oj.at("owned");
    o.rounds_left = oj.at("rounds_left");
    o.my_team = team;
    o.n_teams = oj.at("n_teams");
    o.max_stores_per_team = oj.value("max_stores_per_team", 2);
    o.map = &m;
    o.closed_winner = oj.at("closed_winner").get<std::vector<int>>();
    o.closed_price = oj.value("closed_price", std::vector<int64_t>(m.stores.size(), 0));
    const int64_t cap = pol->bid_cap(o);
    const int64_t floor = pol->final_floor(o);
    std::vector<std::pair<std::string, double>> ex;
    pol->explain(ex);
    json e = json::object();
    for (const auto& [k, v] : ex) e[k] = v;
    return {{"cap", cap}, {"floor", floor}, {"explain", e}};
  }
  if (op == "shop") {
    // {"zones":[{id,population}], "stores":[{id, zones, owned, rating, price, stock}], "avg_wholesale", "settings"}
    spice::MapSpec m;
    for (const auto& z : req.at("zones")) m.zones.push_back({z.at("id"), z.at("population")});
    for (const auto& s : req.at("stores")) m.stores.push_back({s.at("id"), 0, s.at("zones").get<std::vector<int>>()});
    ShopWorld w;
    w.build(m);
    const auto& st = req.at("stores");
    for (size_t i = 0; i < st.size(); ++i) {
      w.owned[i] = st[i].value("owned", true);
      w.rating[i] = st[i].at("rating");
      w.price[i] = st[i].at("price");
      w.stock[i] = st[i].at("stock");
    }
    auto p = EconParams::from(settings_from_json(req.value("settings", json::object())));
    w.shop(req.at("avg_wholesale").get<double>(), p);
    std::vector<int> zone_ids;  // slot_zone indexes the zones sorted by id
    for (const auto& z : m.zones) zone_ids.push_back(z.id);
    std::sort(zone_ids.begin(), zone_ids.end());
    json out = json::array();
    for (size_t i = 0; i < st.size(); ++i) {
      json r{{"store_id", m.stores[i].id}, {"shopped", static_cast<bool>(w.shopped[i])}};
      if (w.shopped[i]) {
        json cust, pool, will, sold;
        for (int k = w.slot_off[i]; k < w.slot_off[i + 1]; ++k) {
          const std::string zid = std::to_string(zone_ids[w.slot_zone[k]]);
          cust[zid] = w.slot_cust[k];
          pool[zid] = w.slot_pool[k];
          will[zid] = w.slot_will[k];
          sold[zid] = w.slot_sold[k];
        }
        r["customers"] = cust;
        r["pool"] = pool;
        r["willing"] = will;
        r["sold"] = sold;
        r["revenue"] = w.revenue[i];
        r["stock_after"] = w.stock[i];
        r["new_rating"] = w.rating[i];
      }
      out.push_back(r);
    }
    return {{"stores", out}};
  }
  throw std::invalid_argument("unknown op: " + op);
}
}  // namespace

SPICE_EXPORT int spice_abi_version() { return 3; }

// {"policies": [...]} — smoke test of the binding and the registry
SPICE_EXPORT int spice_policy_names(char* out, int cap) {
  try {
    json j;
    j["policies"] = spice::policy_names();
    return write_out(j.dump(), out, cap);
  } catch (const std::exception&) {
    return -1;
  }
}

// One game. config: {"map": "default" | {zones, stores, suppliers}, "settings": {...},
//   "policies": ["fixed", {"name": ..., "params": {...}}, ...], "seed": 1, "trace": false}
// Team count = number of policies. Result: GameResult as JSON (json_io.hpp result_to_json).
SPICE_EXPORT int spice_run_one(const char* config_json, char* out, int cap) {
  try {
    json cfg = json::parse(config_json);
    spice::MapSpec map = spice::detail::map_from_json(cfg.value("map", json("default")));
    spice::GameSettings settings = spice::detail::settings_from_json(cfg.value("settings", json::object()));
    std::vector<std::unique_ptr<spice::Policy>> owned;
    std::vector<spice::Policy*> teams;
    for (const auto& p : cfg.at("policies")) {
      owned.push_back(spice::detail::policy_from_json(p));
      teams.push_back(owned.back().get());
    }
    settings.n_teams = static_cast<int>(teams.size());
    auto res = spice::run_game(map, settings, teams, cfg.value("seed", uint64_t{1}), cfg.value("trace", false));
    return write_out(spice::detail::result_to_json(res, map).dump(), out, cap);
  } catch (const std::exception& e) {
    return write_error(e.what(), out, cap);
  }
}

// Kernel entry point for parity tests: {"op": "refund" | "allocate" | "shop" | "max_duration" |
// "default_map" | "batches", ...}. See eval() above for each op's fields.
SPICE_EXPORT int spice_eval(const char* request_json, char* out, int cap) {
  try {
    return write_out(eval(json::parse(request_json)).dump(), out, cap);
  } catch (const std::exception& e) {
    return write_error(e.what(), out, cap);
  }
}

// X3 (ABI 3): N games on all cores -> out_dir/shard-*.csv + manifest.json (see batch.hpp).
// Returns 0 on success, -1 on error (message on stderr). Resumes from an existing manifest.
SPICE_EXPORT int spice_run_batch(const char* config_json, const char* out_dir) {
  try {
    std::string err;
    int rc = spice::run_batch(json::parse(config_json), out_dir, &err);
    if (rc != 0) std::fprintf(stderr, "spice_run_batch: %s\n", err.c_str());
    return rc;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "spice_run_batch: %s\n", e.what());
    return -1;
  }
}
