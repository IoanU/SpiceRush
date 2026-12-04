// X3 batch runner: N games on all cores -> resumable CSV shards + manifest.json.
//
// Config (JSON):
//   {"games": 5000, "seed0": 1, "shard_size": 1000, "threads": 0,            // 0 = hardware threads
//    "map": "default" | {"generate_players": [13, 14]} | {zones, stores, suppliers},
//    "map_seed0": <seed0>,                                                    // generated map g = map_seed0 + g
//    "sample_settings": true, "settings": {...overrides applied after sampling...},
//    "policies": [{"label": "A", "name": "auction_a1", "params": {...}}, "baseline", ...],
//    "seats": 15, "rotate": true,                                             // seat i -> policies[(i + g) % P]
//    "zoo": ["zoo_aggressive", ...], "zoo_seats": 5}                         // seat k -> zoo[(g + k) % Z]
// Common random numbers: game g always uses map seed map_seed0 + g, settings sampled from seed0 + g
// and game seed seed0 + g, whatever the thread count, so compared variants see the same worlds.
// Output: out_dir/shard-00000.csv (one row per team per game) and out_dir/manifest.json; shards
// already listed in the manifest are skipped (resume); a manifest with a different config is an error.
#pragma once
#include <string>

#include "json.hpp"

namespace spice {
// Returns 0 on success; on error returns -1 and sets *err.
int run_batch(const nlohmann::json& config, const std::string& out_dir, std::string* err);
}  // namespace spice
