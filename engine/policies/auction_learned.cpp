// M5 — auction A3: learned store value. GBDT (M4 engine data, exported by M5) predicts the
// profit per tick a strong policy realises with this store; value = prediction x (planned T - 2)
// x a3_haircut, then A1's working-capital cap. Falls back to A1 without full topology (the
// features need zone memberships) or on any non-finite prediction (ADR: analytic fallback).
#include <algorithm>
#include <cmath>
#include <memory>
#include <string>

#include "auction_analytic.hpp"
#include "auction_learned.hpp"
#include "gbdt.hpp"
#include "json.hpp"

namespace spice {
namespace {
struct A3Params {
  bool enabled = true;
  double haircut = 0.5;
};

class AuctionA3Policy final : public AuctionA1Policy {
 public:
  AuctionA3Policy(BaselineParams bp, A1Params a, A3Params q) : AuctionA1Policy(bp, a), q_(q) {}
  const char* name() const override { return "auction_a3"; }
  void explain(std::vector<std::pair<std::string, double>>& out) const override {
    AuctionA1Policy::explain(out);
    out.push_back({"a3_profit_per_tick", last_ppt_});
    out.push_back({"a3_price_q50", last_q50_});
    out.push_back({"a3_price_q90", last_q90_});
    out.push_back({"a3_value", last_v_});
  }

 protected:
  double store_value(const AuctionObs& o, int si) const override {
    if (!q_.enabled || !topology_complete_) return AuctionA1Policy::store_value(o, si);
    const auto x = gbdt::store_features(o, si);
    const double ppt = gbdt::predict(gbdt::ModelId::profit_per_tick, x.data());
    last_q50_ = gbdt::predict(gbdt::ModelId::price_q50, x.data());
    last_q90_ = gbdt::predict(gbdt::ModelId::price_q90, x.data());
    if (!std::isfinite(ppt)) return AuctionA1Policy::store_value(o, si);
    last_ppt_ = ppt;
    const MapSpec& m = *o.map;
    double v = std::max(0.0, ppt) * std::max(0, horizon_.plan_T() - 2) * q_.haircut;
    const double R = pol::reservation_price(avg_w(m), k_);
    const double c = unit_cost(m);
    const double units = std::min<double>(m.stores[si].shelf_capacity, std::max(0.0, ppt) / std::max(1.0, (R - c) / 2));
    v = std::min(v, static_cast<double>(o.cash - auction_reserve(o)) - a_.wc_cycles * c * units * contract_cap());
    last_v_ = v;
    return std::max(0.0, v);
  }

 private:
  A3Params q_;
  mutable double last_ppt_ = 0, last_q50_ = 0, last_q90_ = 0, last_v_ = 0;
};
}  // namespace

std::unique_ptr<Policy> make_auction_a3(const std::string& params_json) {
  auto j = nlohmann::json::parse(params_json.empty() ? "{}" : params_json);
  A3Params q;
  if (j.contains("a3_enabled")) { q.enabled = j["a3_enabled"].get<bool>(); j.erase("a3_enabled"); }
  if (j.contains("a3_haircut")) { q.haircut = j["a3_haircut"].get<double>(); j.erase("a3_haircut"); }
  const A1Params a = A1Params::take(j);
  return std::make_unique<AuctionA3Policy>(BaselineParams::from_json(j.dump()), a, q);
}
}  // namespace spice
