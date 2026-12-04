#pragma once
#include <memory>
#include <string>

#include "spice/api.hpp"

namespace spice {
std::unique_ptr<Policy> make_valuation_probe(const std::string& params_json);  // "valuation_probe" (M6)
}
