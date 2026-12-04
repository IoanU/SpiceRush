// X3 batch runner — see batch.hpp for the config. One std::thread per core pulls game indices from an
// atomic counter; results are stored by game index, so shard bytes do not depend on scheduling.
#include "batch.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <thread>
#include <vector>

#include "json_io.hpp"
#include "spice/api.hpp"

namespace spice {
namespace {
using nlohmann::json;
namespace fs = std::filesystem;

struct Variant { std::string label; json spec; };

json settings_to_json(const GameSettings& g) {
  return {{"playing_ticks", g.playing_ticks}, {"max_stores_per_team", g.max_stores_per_team},
          {"demand_per_customer", g.demand_per_customer}, {"elasticity_k", g.elasticity_k},
          {"cancel_penalty_pct", g.cancel_penalty_pct}, {"initial_rating", g.initial_rating},
          {"auction", g.auction == AuctionStrategy::Sequential ? "SEQUENTIAL" : "ZONE_PARALLEL"}};
}

Variant variant_from(const json& p) {
  if (p.is_string()) return {p.get<std::string>(), p};
  json spec = {{"name", p.at("name")}};
  if (p.contains("params")) spec["params"] = p["params"];
  return {p.value("label", p.at("name").get<std::string>()), spec};
}

struct Row {
  int seat; std::string label; int64_t score; int stores; int rank;
};
struct GameOut {
  uint64_t seed = 0, map_seed = 0; int players = 0, n_stores = 0;
  GameSettings settings;
  std::vector<Row> rows;
  std::string error;
};

struct Plan {
  int64_t games = 0, shard_size = 1000;
  uint64_t seed0 = 1, map_seed0 = 1;
  int threads = 0;
  json map = "default";
  std::vector<int> gen_players;
  bool sample = false;
  json overrides = json::object();
  std::vector<Variant> variants, zoo;
  int seats = 0, zoo_seats = 0;
  bool rotate = true;
};

Plan parse(const json& c) {
  Plan p;
  p.games = c.at("games").get<int64_t>();
  if (p.games <= 0) throw std::invalid_argument("games must be > 0");
  p.seed0 = c.value("seed0", uint64_t{1});
  p.map_seed0 = c.value("map_seed0", p.seed0);
  p.shard_size = std::max<int64_t>(1, c.value("shard_size", int64_t{1000}));
  p.threads = c.value("threads", 0);
  p.map = c.value("map", json("default"));
  if (p.map.is_object() && p.map.contains("generate_players"))
    p.gen_players = p.map["generate_players"].get<std::vector<int>>();
  p.sample = c.value("sample_settings", false);
  p.overrides = c.value("settings", json::object());
  for (const auto& v : c.at("policies")) p.variants.push_back(variant_from(v));
  if (p.variants.empty()) throw std::invalid_argument("policies must not be empty");
  p.seats = c.value("seats", static_cast<int>(p.variants.size()));
  p.rotate = c.value("rotate", true);
  for (const auto& z : c.value("zoo", json::array())) p.zoo.push_back(variant_from(z));
  p.zoo_seats = p.zoo.empty() ? 0 : c.value("zoo_seats", 0);
  if (p.seats + p.zoo_seats < 2) throw std::invalid_argument("need at least 2 seats");
  return p;
}

GameOut play(const Plan& p, int64_t g, const MapSpec* fixed_map) {
  GameOut o;
  o.seed = p.seed0 + static_cast<uint64_t>(g);
  MapSpec map;
  if (!p.gen_players.empty()) {
    o.map_seed = p.map_seed0 + static_cast<uint64_t>(g);
    o.players = p.gen_players[static_cast<size_t>(g) % p.gen_players.size()];
    map = generate_map(o.map_seed, o.players);
  } else {
    map = *fixed_map;
  }
  o.n_stores = static_cast<int>(map.stores.size());
  json sj = p.sample ? settings_to_json(sample_settings(o.seed)) : json::object();
  for (auto it = p.overrides.begin(); it != p.overrides.end(); ++it) sj[it.key()] = it.value();
  o.settings = detail::settings_from_json(sj);
  std::vector<std::unique_ptr<Policy>> owned;
  std::vector<Policy*> teams;
  std::vector<std::string> labels;
  const int V = static_cast<int>(p.variants.size());
  for (int i = 0; i < p.seats; ++i) {
    const Variant& v = p.variants[static_cast<size_t>(p.rotate ? (i + g) % V : i % V)];
    owned.push_back(detail::policy_from_json(v.spec));
    labels.push_back(v.label);
  }
  for (int k = 0; k < p.zoo_seats; ++k) {
    const Variant& v = p.zoo[static_cast<size_t>((g + k) % static_cast<int64_t>(p.zoo.size()))];
    owned.push_back(detail::policy_from_json(v.spec));
    labels.push_back(v.label);
  }
  for (auto& x : owned) teams.push_back(x.get());
  o.settings.n_teams = static_cast<int>(teams.size());
  GameResult r = run_game(map, o.settings, teams, o.seed, false);
  const int n = static_cast<int>(teams.size());
  for (int i = 0; i < n; ++i) {
    int rank = 1;
    for (int j = 0; j < n; ++j) rank += r.scores[static_cast<size_t>(j)] > r.scores[static_cast<size_t>(i)];
    o.rows.push_back({i, labels[static_cast<size_t>(i)], r.scores[static_cast<size_t>(i)],
                      r.stores_won[static_cast<size_t>(i)], rank});
  }
  return o;
}

void replace_file(const fs::path& tmp, const fs::path& f) {
  std::error_code ec;
  fs::rename(tmp, f, ec);  // POSIX: atomic replace
  if (ec) {                // Windows (MinGW): rename fails if the target exists
    fs::remove(f);
    fs::rename(tmp, f);
  }
}

std::string csv_escape(const std::string& s) {
  if (s.find_first_of(",\"\n") == std::string::npos) return s;
  std::string q = "\"";
  for (char ch : s) q += ch == '"' ? std::string("\"\"") : std::string(1, ch);
  return q + "\"";
}

void write_shard(const fs::path& f, const std::vector<GameOut>& outs, int64_t g0) {
  std::ostringstream os;
  os.setf(std::ios::fixed);
  os << "game,seed,map_seed,players,n_stores,seat,label,score,stores_won,rank,playing_ticks,n_teams,"
        "max_stores_per_team,auction,demand_per_customer,elasticity_k,cancel_penalty_pct,initial_rating\n";
  char buf[160];
  for (size_t k = 0; k < outs.size(); ++k) {
    const GameOut& o = outs[k];
    const GameSettings& s = o.settings;
    std::snprintf(buf, sizeof buf, "%d,%d,%d,%s,%.4f,%.4f,%d,%.4f", s.playing_ticks, s.n_teams,
                  s.max_stores_per_team, s.auction == AuctionStrategy::Sequential ? "SEQUENTIAL" : "ZONE_PARALLEL",
                  s.demand_per_customer, s.elasticity_k, s.cancel_penalty_pct, s.initial_rating);
    for (const Row& r : o.rows)
      os << (g0 + static_cast<int64_t>(k)) << ',' << o.seed << ',' << o.map_seed << ',' << o.players << ','
         << o.n_stores << ',' << r.seat << ',' << csv_escape(r.label) << ',' << r.score << ',' << r.stores << ','
         << r.rank << ',' << buf << '\n';
  }
  fs::path tmp = f;
  tmp += ".tmp";
  {
    std::ofstream out(tmp, std::ios::binary);
    out << os.str();
    if (!out) throw std::runtime_error("cannot write " + tmp.string());
  }
  replace_file(tmp, f);
}

}  // namespace

int run_batch(const json& config, const std::string& out_dir, std::string* err) {
  try {
    const Plan p = parse(config);
    const fs::path dir(out_dir);
    fs::create_directories(dir);
    const fs::path mf = dir / "manifest.json";
    json manifest = {{"config", config}, {"shards", json::array()}, {"abi", 3}};
    if (fs::exists(mf)) {
      std::ifstream in(mf);
      json old = json::parse(in);
      if (old.at("config") != config) throw std::runtime_error("manifest.json in " + out_dir + " has a different config");
      manifest = old;
    }
    std::vector<int64_t> done;
    for (const auto& s : manifest["shards"]) done.push_back(s.at("shard").get<int64_t>());
    MapSpec fixed;
    if (p.gen_players.empty()) fixed = detail::map_from_json(p.map);
    int threads = p.threads > 0 ? p.threads : static_cast<int>(std::max(1u, std::thread::hardware_concurrency()));
    const int64_t n_shards = (p.games + p.shard_size - 1) / p.shard_size;
    for (int64_t sh = 0; sh < n_shards; ++sh) {
      if (std::find(done.begin(), done.end(), sh) != done.end()) continue;
      const int64_t g0 = sh * p.shard_size, g1 = std::min(p.games, g0 + p.shard_size);
      std::vector<GameOut> outs(static_cast<size_t>(g1 - g0));
      std::atomic<int64_t> next{g0};
      auto t0 = std::chrono::steady_clock::now();
      auto worker = [&] {
        for (int64_t g; (g = next.fetch_add(1)) < g1;) {
          try {
            outs[static_cast<size_t>(g - g0)] = play(p, g, &fixed);
          } catch (const std::exception& e) {
            outs[static_cast<size_t>(g - g0)].error = e.what();
          }
        }
      };
      const int nt = static_cast<int>(std::min<int64_t>(threads, g1 - g0));
      std::vector<std::thread> pool;
      for (int t = 0; t < nt; ++t) pool.emplace_back(worker);
      for (auto& t : pool) t.join();
      for (size_t k = 0; k < outs.size(); ++k)
        if (!outs[k].error.empty())
          throw std::runtime_error("game " + std::to_string(g0 + static_cast<int64_t>(k)) + ": " + outs[k].error);
      const double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
      char name[32];
      std::snprintf(name, sizeof name, "shard-%05lld.csv", static_cast<long long>(sh));
      write_shard(dir / name, outs, g0);
      manifest["shards"].push_back({{"shard", sh}, {"file", name}, {"games", g1 - g0}, {"threads", nt},
                                    {"seconds", sec}, {"games_per_s", sec > 0 ? (g1 - g0) / sec : 0.0}});
      fs::path tmp = mf;
      tmp += ".tmp";
      {
        std::ofstream out(tmp, std::ios::binary);
        out << manifest.dump(1);
      }
      replace_file(tmp, mf);
    }
    return 0;
  } catch (const std::exception& e) {
    if (err) *err = e.what();
    return -1;
  }
}

}  // namespace spice
