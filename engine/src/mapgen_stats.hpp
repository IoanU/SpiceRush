// Las Vegas generator diagnostics (X4): attempts per map and why rejected attempts failed.
#pragma once
#include "spice/api.hpp"

namespace spice::detail {
// rejected[0] zone assignment stuck, [1] monopoly zone (< 2 stores), [2] unused (was: zone too crowded), [3] no price spread
struct GenStats {
  int attempts = 0;
  int rejected[4] = {0, 0, 0, 0};
  // the generator parameters drawn for this map (hidden from players; for valuation research)
  double population_per_player = 0, population_variation_pct = 0, target_stores_per_zone = 0;
  double zones_per_store[4] = {0, 0, 0, 0};  // P(1), P(2), P(3), P(4 zones)
  int supplier_count = 0;
  double supplier_variation_pct = 0, supplier_capacity_multiplier = 0, base_price = 0;
  double gen_demand_per_customer = 0, shelf_factor = 0;
};
MapSpec generate_map_stats(uint64_t seed, int players, GenStats& st, int stores_per_player = 3);
}  // namespace spice::detail
