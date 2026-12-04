// Las Vegas generator diagnostics (X4): attempts per map and why rejected attempts failed.
#pragma once
#include "spice/api.hpp"

namespace spice::detail {
// rejected[0] zone assignment stuck, [1] monopoly zone (< 2 stores), [2] unused (was: zone too crowded), [3] no price spread
struct GenStats { int attempts = 0; int rejected[4] = {0, 0, 0, 0}; };
MapSpec generate_map_stats(uint64_t seed, int players, GenStats& st, int stores_per_player = 3);
}  // namespace spice::detail
