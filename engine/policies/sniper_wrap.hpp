#pragma once
#include <memory>
#include <string>

#include "spice/api.hpp"

namespace spice {
std::unique_ptr<Policy> make_sniper_wrap(const std::string& params_json);  // "sniper"
}
