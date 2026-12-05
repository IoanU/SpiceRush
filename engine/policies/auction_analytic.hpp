// M3a auction A1 (see auction_analytic.cpp). Exposed so pricing/supply variants can stack on it:
// every A1-derived policy accepts a1_enabled (false = the baseline valuation).
#pragma once
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "baseline.hpp"
#include "json.hpp"

namespace spice {

struct A1Params {
  bool enabled = true;
  double haircut = 0.5;
  double wait = 0.0;
  double wc_cycles = 1.0;  // keep cash to prepay this many full contract cycles for the store
  // true: the working capital is that of an AVERAGE store of the map (population / stores x dpc x the optimal
  // fill), not of the store on sale. Per-store working capital lowered the cap of the best (highest-volume)
  // stores: colleagues' game 2026-12-05, every two-zone store ranked last (caps 17-28k vs 40-51k) while the
  // winners bought them for 24-29k. Default false (champion unchanged).
  bool wc_flat = false;
  // removes the a1_* keys from j (the rest are baseline params); A1 on -> batch-aware guard on
  static A1Params take(nlohmann::json& j);
};

class AuctionA1Policy : public BaselinePolicy {
 public:
  AuctionA1Policy(BaselineParams bp, A1Params a) : BaselinePolicy(bp), a_(a) {}
  const char* name() const override { return "auction_a1"; }
  void explain(std::vector<std::pair<std::string, double>>& out) const override;

 protected:
  double store_value(const AuctionObs& o, int si) const override;
  double rank_value(const AuctionObs& o, int si) const override;
  A1Params a_;

 private:
  mutable double last_gain_ = 0, last_own_ = 0, last_q_ = 0, last_val_ = 0, last_raw_ = 0, last_units_ = -1;
};

// "auction_a1": params = baseline keys + a1_enabled, a1_haircut, a1_wait, a1_wc_cycles
std::unique_ptr<Policy> make_auction_a1(const std::string& params_json);

}  // namespace spice
