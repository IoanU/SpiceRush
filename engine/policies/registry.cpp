#include "registry.hpp"

#include <stdexcept>

#include "auction_analytic.hpp"
#include "auction_learned.hpp"
#include "auction_mc.hpp"
#include "baseline.hpp"
#include "control_rst.hpp"
#include "pricing_mpc.hpp"
#include "record.hpp"
#include "sniper_wrap.hpp"
#include "valuation_probe.hpp"
#include "zoo.hpp"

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
  if (name == "auction_a1") return make_auction_a1(params_json);
  if (name == "auction_a2") return make_auction_a2(params_json);
  if (name == "auction_a3") return make_auction_a3(params_json);
  if (name == "pricing_p2") return make_pricing_p2(params_json);
  if (name == "pricing_p3") return make_pricing_p3(params_json);
  if (name == "record") return make_record_policy(params_json);
  if (name == "sniper") return make_sniper_wrap(params_json);
  if (name == "valuation_probe") return make_valuation_probe(params_json);
  if (auto z = make_zoo_policy(name, params_json)) return z;
  throw std::invalid_argument("unknown policy: " + name);
}
std::vector<std::string> policy_names() {
  std::vector<std::string> v{"fixed", "baseline", "record", "auction_a1", "auction_a2", "auction_a3", "pricing_p2", "pricing_p3", "sniper", "valuation_probe"};
  for (auto& z : zoo_policy_names()) v.push_back(z);
  return v;
}
}  // namespace spice
