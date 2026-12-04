#pragma once
#include <memory>
#include <string>

#include "spice/api.hpp"

namespace spice {
// "pricing_p3": RLS/Kalman demand estimator + Thompson sampling + RST (or PI) fill-ratio
// controller (M3d). Params = baseline keys + a1_* (a1_enabled default false) + p3_*.
std::unique_ptr<Policy> make_pricing_p3(const std::string& params_json);
}
