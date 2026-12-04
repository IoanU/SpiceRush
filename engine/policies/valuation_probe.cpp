// M6 data collector: plays as `inner` (default: auction_a1), and at every auction round also
// asks A1, A2 and A3 for their RAW value of the store on sale (inner copies with haircut 1, no
// working-capital cap, unlimited cash, so the numbers are the algorithms' beliefs, not bids).
// The values are exposed through explain() as probe_<store index>_<signal> (the record policy
// logs explain() every tick), to be joined with the realized store profit offline.
// Params: {"inner": name, "inner_params": {...}}
#include <map>
#include <memory>
#include <string>

#include "json.hpp"
#include "registry.hpp"
#include "valuation_probe.hpp"

namespace spice {
namespace {
class ValuationProbe final : public Policy {
 public:
  explicit ValuationProbe(const std::string& params_json) {
    const auto p = nlohmann::json::parse(params_json.empty() ? "{}" : params_json);
    play_ = make_policy(p.value("inner", std::string("auction_a1")), p.value("inner_params", nlohmann::json::object()).dump());
    const std::string raw = R"({"a1_haircut": 1.0, "a1_wc_cycles": 0.0, "reserve_cash": 0, "must_win_rounds_left": 0)";
    a1_ = make_policy("auction_a1", raw + "}");
    a2_ = make_policy("auction_a2", raw + R"(, "a2_haircut": 1.0, "a2_rollouts": 8})");
    a3_ = make_policy("auction_a3", raw + R"(, "a3_haircut": 1.0})");
  }
  const char* name() const override { return "valuation_probe"; }
  void reset(uint64_t seed, int team) override {
    for (auto* p : {play_.get(), a1_.get(), a2_.get(), a3_.get()}) p->reset(seed, team);
    vals_.clear();
  }
  int64_t bid_cap(const AuctionObs& o) override {
    AuctionObs rich = o;
    rich.cash = 1000000000000LL;
    rich.owned = 0;
    rich.open_rounds.clear();
    auto grab = [&](Policy& p) {
      (void)p.bid_cap(rich);
      std::vector<std::pair<std::string, double>> ex;
      p.explain(ex);
      return ex;
    };
    auto& v = vals_[o.store_index];
    for (auto& [k, x] : grab(*a1_))
      if (k == "a1_value" || k == "plan_T") v["a1_" + k] = x;
    for (auto& [k, x] : grab(*a2_))
      if (k == "a2_gain_q" || k == "a2_gain_mean") v[k] = x;
    for (auto& [k, x] : grab(*a3_))
      if (k == "a3_profit_per_tick" || k == "a3_price_q50" || k == "a3_price_q90") v[k] = x;
    return play_->bid_cap(o);
  }
  void on_tick(const TickObs& o, TickAction& out) override { play_->on_tick(o, out); }
  void explain(std::vector<std::pair<std::string, double>>& out) const override {
    play_->explain(out);
    for (const auto& [si, m] : vals_)
      for (const auto& [k, x] : m) out.push_back({"probe_" + std::to_string(si) + "_" + k, x});
  }

 private:
  std::unique_ptr<Policy> play_, a1_, a2_, a3_;
  std::map<int, std::map<std::string, double>> vals_;
};
}  // namespace

std::unique_ptr<Policy> make_valuation_probe(const std::string& params_json) {
  return std::make_unique<ValuationProbe>(params_json);
}
}  // namespace spice
