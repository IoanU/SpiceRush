#pragma once
#include <memory>
#include <string>

#include "spice/api.hpp"

namespace spice {
// "pricing_p2": MPC pricing with rating dynamics (M3c). Params = baseline keys + a1_* (a1_enabled
// defaults to false here) + p2_enabled, p2_horizon, p2_down, p2_up, p2_belief_rate.
std::unique_ptr<Policy> make_pricing_p2(const std::string& params_json);
}
