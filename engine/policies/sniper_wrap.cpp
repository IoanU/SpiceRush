// "sniper" wrapper — emulates the live last-second sniping regime inside the sim's cap auction
// (sim/live gap, docs/results/M7/live_check.json). Live, every bot bids only `visible high +
// increment` just before the deadline, so sniper-vs-sniper rounds clear at ~2 and the winner is
// whoever's bid lands first. Here: a team that wants the store (inner cap > 0) bids a small random
// amount in [1, max_bid]; the engine's "winner pays second + 1" then yields ~2..max_bid, and the
// winner is random among the interested teams. Approximation: no early/visible bidders.
// Params: {"inner": name, "inner_params": {...}, "max_bid": 8, "jump": 0, "jump_max": 0, "jump_frac": 0}
// "jump" > 0 (MATEI bidding system): emulates a last-second JUMP bid (high + J instead of +1) — this
// team bids min(cap, jump) whenever it wants the store, so it beats every plain sniper (bids <= max_bid).
// NOTE (2026-12-05): the live auction is ascending with re-bids allowed, so "winner pays second + 1" is the
// right model of a well-played live round; this wrapper only emulates bots that do NOT climb (snipers).
#include <memory>
#include <random>
#include <string>

#include "json.hpp"
#include "registry.hpp"
#include "sniper_wrap.hpp"

namespace spice {
namespace {
class SniperWrap final : public Policy {
 public:
  explicit SniperWrap(const std::string& params_json) {
    const auto p = nlohmann::json::parse(params_json.empty() ? "{}" : params_json);
    inner_ = make_policy(p.at("inner").get<std::string>(), p.value("inner_params", nlohmann::json::object()).dump());
    max_bid_ = p.value("max_bid", 8);
    jump_ = p.value("jump", int64_t{0});
    jump_frac_ = p.value("jump_frac", 0.0);
    jump_max_ = p.value("jump_max", int64_t{0});  // > jump: J ~ U[jump, jump_max] per round (randomized style)
  }
  const char* name() const override { return "sniper"; }
  void reset(uint64_t seed, int team) override {
    inner_->reset(seed, team);
    rng_.seed(seed * 0xD1B54A32D192ED03ULL + static_cast<uint64_t>(team) + 11);
  }
  int64_t bid_cap(const AuctionObs& o) override {
    const int64_t cap = inner_->bid_cap(o);
    if (cap <= 0) return 0;
    // X23 rival-aware shot (inner policy's bid_shot >= 0): sent instead of the jump (nobody sees bids here,
    // so the visible high is 0 and the shot is the whole bid)
    if (const int64_t shot = inner_->bid_shot(o, cap); shot >= 0) return std::min(cap, shot);
    if (jump_ > 0 || jump_frac_ > 0) {
      int64_t j = jump_;
      if (jump_max_ > jump_) j = std::uniform_int_distribution<int64_t>(jump_, jump_max_)(rng_);
      return std::min(cap, std::max(j, static_cast<int64_t>(jump_frac_ * static_cast<double>(cap))));
    }
    std::uniform_int_distribution<int64_t> d(1, std::max<int64_t>(1, std::min<int64_t>(cap, max_bid_)));
    return d(rng_);
  }
  void on_tick(const TickObs& o, TickAction& out) override { inner_->on_tick(o, out); }
  void explain(std::vector<std::pair<std::string, double>>& out) const override { inner_->explain(out); }

 private:
  std::unique_ptr<Policy> inner_;
  int64_t max_bid_ = 8;
  int64_t jump_ = 0;
  double jump_frac_ = 0;  // jump = max(jump, jump_frac x cap): a bigger jump for stores we value more
  int64_t jump_max_ = 0;
  std::mt19937_64 rng_;
};
}  // namespace

std::unique_ptr<Policy> make_sniper_wrap(const std::string& params_json) {
  return std::make_unique<SniperWrap>(params_json);
}
}  // namespace spice
