#pragma once
#include <memory>
#include <string>
#include <vector>

#include "spice/api.hpp"

namespace spice {
// nullptr when `name` is not a zoo policy
std::unique_ptr<Policy> make_zoo_policy(const std::string& name, const std::string& params_json);
std::vector<std::string> zoo_policy_names();
}  // namespace spice
