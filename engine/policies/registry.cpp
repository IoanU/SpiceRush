#include "registry.hpp"

#include <stdexcept>

#include "baseline.hpp"
#include "record.hpp"

namespace spice {
namespace {
// Placeholder kept for X's engine tests: constant price, no orders, bids a fixed cap.
class FixedPolicy final : public Policy {
 public:
  const char* name() const override { return "fixed"; }
  void reset(uint64_t, int) override {}
  int64_t bid_cap(const AuctionObs& o) override { return o.owned < 1 ? 5000 : 0; }
  void on_tick(const TickObs& o, TickAction& out) override {
    for (const auto& s : o.my_stores)
      if (s.price != 30) out.prices.push_back({s.store_id, 30});
  }
};
}  // namespace

std::unique_ptr<Policy> make_policy(const std::string& name, const std::string& params_json) {
  if (name == "fixed") return std::make_unique<FixedPolicy>();
  if (name == "baseline") return std::make_unique<BaselinePolicy>(BaselineParams::from_json(params_json));
  if (name == "record") return make_record_policy(params_json);
  throw std::invalid_argument("unknown policy: " + name);
}
std::vector<std::string> policy_names() { return {"fixed", "baseline", "record"}; }
}  // namespace spice
