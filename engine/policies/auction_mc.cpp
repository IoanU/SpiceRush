// M3b — auction A2: Monte Carlo store valuation with engine rollouts.
//
// For the store s on sale, K paired rollouts of the PLAYING game (spice::run_game) on the real map:
//   ownership = closed rounds as they ended; every store not yet auctioned goes to a random rival
//   with probability q = remaining slots / remaining stores (scarcity, as in A1); our team owns its
//   current stores plus s ("with") or not ("without": s goes to a rival with probability q).
//   Hidden settings (dpc, k, penalty, rating, GAME LENGTH) are sampled from the Monte Carlo prior
//   (spice::sample_settings) — the bot cannot know them at auction time.
//   Every team plays the baseline with learning off (cheap); each pair shares its seed (CRN).
// Gain_k = (our net-worth gain with - without) / playing_ticks_k. Value = quantile_a2(gain) x
// (planned T - 2) x a2_haircut, then A1's working-capital cap. Falls back to A1 when the map's
// topology is incomplete (live Default map before the auction events) or K = 0.
// Params: baseline keys + a1_* + a2_rollouts (8), a2_quantile (0.3), a2_haircut (0.5), a2_enabled.
#include <algorithm>
#include <cmath>
#include <memory>
#include <random>
#include <string>
#include <vector>

#include "auction_analytic.hpp"
#include "auction_mc.hpp"
#include "json.hpp"

namespace spice {
namespace {

// Rollout player: wins exactly its assigned stores (bids 1e6 on them, 0 elsewhere) and then plays
// the baseline. All other teams bid 0 on those stores, so the assignment is exact.
class ForcedOwner final : public BaselinePolicy {
 public:
  ForcedOwner(BaselineParams p, std::vector<int> stores) : BaselinePolicy(p), stores_(std::move(stores)) {}
  const char* name() const override { return "forced_owner"; }
  int64_t bid_cap(const AuctionObs& o) override {
    return std::find(stores_.begin(), stores_.end(), o.store_index) != stores_.end() ? 1000000 : 0;
  }

 private:
  std::vector<int> stores_;
};

struct A2Params {
  bool enabled = true;
  int rollouts = 8;
  double quantile = 0.3;
  double haircut = 0.5;
};

class AuctionA2Policy final : public AuctionA1Policy {
 public:
  AuctionA2Policy(BaselineParams bp, A1Params a, A2Params q) : AuctionA1Policy(bp, a), q_(q) {}
  const char* name() const override { return "auction_a2"; }
  void reset(uint64_t seed, int team) override {
    AuctionA1Policy::reset(seed, team);
    seed_ = seed * 0x9E3779B97F4A7C15ULL + static_cast<uint64_t>(team) * 131 + 17;
    n_rollouts_ = 0;
  }
  void explain(std::vector<std::pair<std::string, double>>& out) const override {
    AuctionA1Policy::explain(out);
    out.push_back({"a2_rollouts", static_cast<double>(n_rollouts_)});
    out.push_back({"a2_gain_q", last_q_});
    out.push_back({"a2_gain_mean", last_mean_});
    out.push_back({"a2_value", last_v_});
  }

 protected:
  double store_value(const AuctionObs& o, int si) const override {
    if (!q_.enabled || q_.rollouts <= 0 || !topology_complete_) return AuctionA1Policy::store_value(o, si);
    const MapSpec& m = *o.map;
    const int ns = static_cast<int>(m.stores.size());
    const int nt = std::max(2, o.n_teams);
    // scarcity as in A1
    std::vector<int> owned_by(nt, 0);
    int remaining = 0;
    for (int j = 0; j < ns; ++j) {
      const int w = j < static_cast<int>(o.closed_winner.size()) ? o.closed_winner[j] : -2;
      if (w >= 0 && w < nt) ++owned_by[w];
      if (w == -2 && !m.stores[j].zones.empty()) ++remaining;
    }
    int slots = 0;
    for (int t = 0; t < nt; ++t) slots += std::max(0, o.max_stores_per_team - owned_by[t]);
    const double q = remaining > 0 ? std::min(1.0, static_cast<double>(slots) / remaining) : 1.0;
    BaselineParams rp;  // rollout players: baseline, no learning (cheap), no exploration
    rp.learn = false;
    rp.explore_ticks = 0;
    std::vector<double> gains;
    const int me = o.my_team;
    for (int k = 0; k < q_.rollouts; ++k) {
      std::mt19937_64 rng(seed_ ^ (static_cast<uint64_t>(o.round_id) * 1000003ULL + static_cast<uint64_t>(k) * 7919ULL));
      std::uniform_real_distribution<double> u(0.0, 1.0);
      std::uniform_int_distribution<int> rival(0, nt - 2);
      // ownership draw shared by both arms (CRN)
      std::vector<int> owner(ns, -1);
      for (int j = 0; j < ns; ++j) {
        const int w = j < static_cast<int>(o.closed_winner.size()) ? o.closed_winner[j] : -2;
        if (w >= 0) owner[j] = w;
        else if (w == -2 && j != si && !m.stores[j].zones.empty() && u(rng) < q) {
          int r = rival(rng);
          owner[j] = r >= me ? r + 1 : r;  // a team other than us
        }
      }
      int s_rival = rival(rng);
      s_rival = s_rival >= me ? s_rival + 1 : s_rival;
      const bool s_to_rival = u(rng) < q;
      GameSettings g = sample_settings(rng());
      g.n_teams = nt;
      g.max_stores_per_team = ns;
      g.auction = AuctionStrategy::Sequential;
      const uint64_t game_seed = rng();
      double res[2] = {0, 0};
      for (int arm = 0; arm < 2; ++arm) {  // 0 = with s, 1 = without
        std::vector<std::vector<int>> stores(nt);
        for (int j = 0; j < ns; ++j)
          if (owner[j] >= 0) stores[owner[j]].push_back(j);
        if (arm == 0) stores[me].push_back(si);
        else if (s_to_rival) stores[s_rival].push_back(si);
        std::vector<std::unique_ptr<Policy>> own;
        std::vector<Policy*> pols;
        for (int t = 0; t < nt; ++t) {
          own.push_back(std::make_unique<ForcedOwner>(rp, stores[t]));
          pols.push_back(own.back().get());
        }
        const GameResult r = run_game(m, g, pols, game_seed, false);
        res[arm] = static_cast<double>(r.scores[me] - g.starting_cash);
        ++n_rollouts_;
      }
      gains.push_back((res[0] - res[1]) / std::max(1, g.playing_ticks));
    }
    std::sort(gains.begin(), gains.end());
    const size_t qi = std::min(gains.size() - 1, static_cast<size_t>(q_.quantile * gains.size()));
    last_q_ = gains[qi];
    last_mean_ = 0;
    for (double x : gains) last_mean_ += x / gains.size();
    double v = std::max(0.0, last_q_) * std::max(0, horizon_.plan_T() - 2) * q_.haircut;
    // A1's working-capital cap: never bid into the cash the store needs to prepay its supply
    const double R = pol::reservation_price(avg_w(m), k_);
    const double c = unit_cost(m);
    const double units = std::min<double>(m.stores[si].shelf_capacity, std::max(0.0, last_mean_) / std::max(1.0, R - c));
    v = std::min(v, static_cast<double>(o.cash - auction_reserve(o)) - a_.wc_cycles * c * units * contract_cap());
    last_v_ = v;
    return std::max(0.0, v);
  }

 private:
  A2Params q_;
  uint64_t seed_ = 0;
  mutable int n_rollouts_ = 0;
  mutable double last_q_ = 0, last_mean_ = 0, last_v_ = 0;
};
}  // namespace

std::unique_ptr<Policy> make_auction_a2(const std::string& params_json) {
  auto j = nlohmann::json::parse(params_json.empty() ? "{}" : params_json);
  A2Params q;
  auto take = [&](const char* k, auto& f) {
    if (j.contains(k)) {
      j[k].get_to(f);
      j.erase(k);
    }
  };
  take("a2_enabled", q.enabled);
  take("a2_rollouts", q.rollouts);
  take("a2_quantile", q.quantile);
  take("a2_haircut", q.haircut);
  const A1Params a = A1Params::take(j);
  return std::make_unique<AuctionA2Policy>(BaselineParams::from_json(j.dump()), a, q);
}
}  // namespace spice
