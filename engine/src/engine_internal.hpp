// Internal engine helpers shared with capi.cpp and the tests (X owns).
#pragma once
#include <cstdint>
#include <vector>

#include "spice/api.hpp"

namespace spice::detail {
inline uint64_t splitmix64(uint64_t x) {
  x += 0x9e3779b97f4a7c15ULL;
  x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
  x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
  return x ^ (x >> 31);
}
// ZONE_PARALLEL auction batches (store indices), as GameService.calculateBatches.
std::vector<std::vector<int>> zone_parallel_batches(const MapSpec& m);
}  // namespace spice::detail
