#pragma once
#include <memory>
#include <string>

#include "spice/api.hpp"

namespace spice {
// "auction_a2": Monte Carlo store valuation with engine rollouts (M3b). Params = baseline keys +
// a1_* + a2_enabled, a2_rollouts (8), a2_quantile (0.3), a2_haircut (0.5).
std::unique_ptr<Policy> make_auction_a2(const std::string& params_json);
}
