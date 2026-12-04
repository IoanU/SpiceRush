// C ABI for Python (ctypes) and any other language. Same code on Windows (.dll) and Linux (.so).
// X owns this file. Every function: plain C types, returns 0 on success / negative on error,
// writes JSON into caller-provided buffers (no memory crosses the boundary).
#include <cstring>
#include <exception>
#include <string>

#include "json.hpp"
#include "registry.hpp"
#include "spice/api.hpp"

#if defined(_WIN32)
#define SPICE_EXPORT extern "C" __declspec(dllexport)
#else
#define SPICE_EXPORT extern "C" __attribute__((visibility("default")))
#endif

namespace {
int write_out(const std::string& s, char* out, int cap) {
  if (!out || cap <= 0) return -2;
  if (static_cast<int>(s.size()) + 1 > cap) return -3;  // buffer too small
  std::memcpy(out, s.c_str(), s.size() + 1);
  return 0;
}
}  // namespace

SPICE_EXPORT int spice_abi_version() { return 1; }

// {"policies": [...]} — smoke test of the binding and the registry
SPICE_EXPORT int spice_policy_names(char* out, int cap) {
  try {
    nlohmann::json j;
    j["policies"] = spice::policy_names();
    return write_out(j.dump(), out, cap);
  } catch (const std::exception&) {
    return -1;
  }
}

// Planned (signatures fixed in api.hpp): spice_run_one(config_json, out, cap),
// spice_run_batch(config_json, out_dir).
