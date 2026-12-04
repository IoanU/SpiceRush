// Internal map helpers (X owns).
#pragma once
#include <string>

#include "spice/api.hpp"

namespace spice::detail {
// Parses the server's zones/stores/suppliers YAML subset. Ids are 1-based in file order (the
// server's insertion order); each store's zones are sorted by id.
MapSpec parse_map_yaml(const std::string& zones_yaml, const std::string& stores_yaml,
                       const std::string& suppliers_yaml);
}  // namespace spice::detail
