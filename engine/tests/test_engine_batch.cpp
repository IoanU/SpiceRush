// X3 batch runner: determinism across thread counts, resume, config guard.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>

#include "batch.hpp"
#include "doctest.h"
#include "json.hpp"

namespace fs = std::filesystem;
using nlohmann::json;

static std::string slurp(const fs::path& f) {
  std::ifstream in(f, std::ios::binary);
  std::ostringstream os;
  os << in.rdbuf();
  return os.str();
}

static json config(int threads) {
  return {{"games", 12}, {"seed0", 100}, {"shard_size", 5}, {"threads", threads},
          {"map", {{"generate_players", {4, 6}}}}, {"sample_settings", true},
          {"settings", {{"playing_ticks", 25}, {"max_stores_per_team", 2}, {"auction", "SEQUENTIAL"}}},
          {"policies", {{{"label", "base"}, {"name", "baseline"}}, "fixed"}}, {"seats", 4}, {"rotate", true},
          {"zoo", {"zoo_passive", "zoo_premium"}}, {"zoo_seats", 1}};
}

TEST_CASE("same shards with 1 and 4 threads; resume skips finished shards") {
  const fs::path a = fs::temp_directory_path() / "spice_batch_t1";
  const fs::path b = fs::temp_directory_path() / "spice_batch_t4";
  fs::remove_all(a);
  fs::remove_all(b);
  std::string err;
  json c1 = config(1), c4 = config(4);
  REQUIRE(spice::run_batch(c1, a.string(), &err) == 0);
  REQUIRE(spice::run_batch(c4, b.string(), &err) == 0);
  for (const char* f : {"shard-00000.csv", "shard-00001.csv", "shard-00002.csv"}) {
    const std::string x = slurp(a / f), y = slurp(b / f);
    CHECK(!x.empty());
    CHECK(x == y);
  }
  // 12 games x 5 seats + header = 61 lines over 3 shards (5 + 5 + 2 games)
  const std::string last = slurp(a / "shard-00002.csv");
  CHECK(std::count(last.begin(), last.end(), '\n') == 1 + 2 * 5);
  const json m = json::parse(slurp(a / "manifest.json"));
  CHECK(m["shards"].size() == 3);

  // resume: delete one shard from the manifest + disk, rerun -> only that shard is recomputed, same bytes
  const std::string before = slurp(a / "shard-00001.csv");
  json m2 = m;
  json kept = json::array();
  for (const auto& s : m["shards"])
    if (s["shard"] != 1) kept.push_back(s);
  m2["shards"] = kept;
  { std::ofstream(a / "manifest.json") << m2.dump(); }
  fs::remove(a / "shard-00001.csv");
  const auto t0 = fs::last_write_time(a / "shard-00000.csv");
  REQUIRE(spice::run_batch(c1, a.string(), &err) == 0);
  CHECK(slurp(a / "shard-00001.csv") == before);
  CHECK(fs::last_write_time(a / "shard-00000.csv") == t0);  // untouched
  CHECK(json::parse(slurp(a / "manifest.json"))["shards"].size() == 3);

  // a different config in the same directory is refused
  json other = c1;
  other["seed0"] = 7;
  CHECK(spice::run_batch(other, a.string(), &err) == -1);
  CHECK(err.find("different config") != std::string::npos);
  fs::remove_all(a);
  fs::remove_all(b);
}

TEST_CASE("bad configs fail cleanly") {
  std::string err;
  CHECK(spice::run_batch(json{{"games", 0}, {"policies", {"fixed"}}}, "unused_dir_x3", &err) == -1);
  CHECK(spice::run_batch(json{{"games", 2}, {"policies", {"no_such_policy"}}, {"seats", 2}},
                         (fs::temp_directory_path() / "spice_batch_bad").string(), &err) == -1);
  fs::remove_all(fs::temp_directory_path() / "spice_batch_bad");
}
