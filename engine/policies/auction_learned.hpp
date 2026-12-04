#pragma once
#include <memory>
#include <string>

#include "spice/api.hpp"

namespace spice {
// "auction_a3": GBDT store valuation (M5). Params = baseline keys + a1_* + a3_enabled, a3_haircut.
std::unique_ptr<Policy> make_auction_a3(const std::string& params_json);
}
