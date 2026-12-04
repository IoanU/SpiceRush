// Policy registry (MATEI owns this file and policies/**). The engine and the batch runner create
// policies only by name through make_policy(); they never include a concrete policy header.
#pragma once
#include <memory>
#include <string>
#include <vector>
#include "spice/api.hpp"

namespace spice {
// name: "fixed", "baseline", "zoo_aggressive", ... ; params_json: "{}" or a JSON object
std::unique_ptr<Policy> make_policy(const std::string& name, const std::string& params_json = "{}");
std::vector<std::string> policy_names();
}  // namespace spice
