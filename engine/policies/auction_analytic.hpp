#pragma once
#include <memory>
#include <string>

#include "spice/api.hpp"

namespace spice {
// "auction_a1": baseline + analytic/portfolio/scarcity store valuation (M3a). Params = baseline
// keys + a1_haircut (default 0.5), a1_wait (default 0).
std::unique_ptr<Policy> make_auction_a1(const std::string& params_json);
}
