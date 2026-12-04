#pragma once
#include <memory>
#include <string>

#include "spice/api.hpp"

namespace spice {
std::unique_ptr<Policy> make_record_policy(const std::string& params_json);
}
