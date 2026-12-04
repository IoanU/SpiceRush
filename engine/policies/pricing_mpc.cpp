// M3c — pricing P2: receding-horizon (MPC) price choice with exact rating dynamics.
//
// The baseline (P1) maximises next-tick profit. But a store's rating sets its share of a zone's
// customers for the rest of the game, and the rating moves every tick by
//   fulfilment:  (f - 0.8) x 0.02 if f >= 0.8 else -(0.8 - f) x 0.05     (f = sold / willing)
//   price:       sum_z w_z x 0.05 x (avg_z - p) / avg_z    (zones where >= 2 stores sold;
//                avg_z = sales-weighted zone price, w_z = our share of our sales in z)
// (GAME_MANUAL "How Ratings Work"; rating constants are priors — players cannot read them.)
//
// Per store and tick, P2 simulates the remaining game (up to p2_horizon ticks, then a terminal
// value = last simulated tick's profit x ticks left) for a price p0 at the next shopping (where
// stock is what the pipeline delivers) followed by a steady price p (supply assumed to follow
// demand at p). Rivals keep their current ratings and an average price A per zone, inferred from
// our own rating changes (the price term inverts to avg = p / (1 - term/0.05)).
// The search is coordinate-wise: best steady p (with p0 = p), then best p0 given p.
// Falls back to the baseline (P1) where the rating cannot pay: no rival in the store's zones,
// during price exploration (the demand learners need it), or with an empty shelf.
#include <algorithm>
#include <cmath>
#include <map>
#include <memory>
#include <string>

#include "auction_analytic.hpp"
#include "json.hpp"
#include "pricing_mpc.hpp"

namespace spice {
namespace {
using namespace spice::pol;

struct P2Params {
  bool enabled = true;
  int horizon = 40;          // simulated ticks before the terminal value
  int down = 12, up = 4;     // candidate prices: ideal - down .. ideal + up
  double rating_scale = 0.05, fulfil_target = 0.8, reward = 0.02, penalty = 0.05;
  double r_min = 0.5, r_max = 5.0;
  double belief_rate = 0.5;  // EMA weight of a new zone-average observation
  double cash_cover = 2.0;   // act only if cash >= this x one supply cycle at the planned price
};

struct ZoneView {  // one zone the store serves, at decision time
  double pop;
  double rival_rating_sum;  // other owned stores (ratings fixed over the horizon)
};

class PricingP2Policy final : public AuctionA1Policy {
 public:
  PricingP2Policy(BaselineParams bp, A1Params a, P2Params q) : AuctionA1Policy(bp, a), q_(q) {}
  const char* name() const override { return "pricing_p2"; }
  void reset(uint64_t seed, int team) override {
    AuctionA1Policy::reset(seed, team);
    mem_.clear();
    n_mpc_ = n_fallback_ = 0;
  }
  void explain(std::vector<std::pair<std::string, double>>& out) const override {
    AuctionA1Policy::explain(out);
    out.push_back({"p2_mpc_decisions", static_cast<double>(n_mpc_)});
    out.push_back({"p2_fallbacks", static_cast<double>(n_fallback_)});
    out.push_back({"p2_last_A", last_A_});
    out.push_back({"p2_last_gain", last_gain_});
  }

 protected:
  struct Mem {
    int tick = -1000;
    double rating = 0;
    int price = 0;
    int64_t stock = 0;
    double A = -1;  // rival average price belief (-1 = unknown)
    int planned = 0;
  };

  // infer the zone average price from our own rating change over the last tick
  void on_observe(const TickObs& o) override {
    if (!q_.enabled) return;
    for (const auto& so : o.my_stores) {
      auto it = mem_.find(so.store_id);
      if (it == mem_.end() || it->second.tick != o.tick - 1) continue;
      Mem& mm = it->second;
      auto f = store_idx_.find(so.store_id);
      if (f == store_idx_.end()) continue;
      const double r = o.store_rating[f->second];
      const int64_t sold = mm.stock - so.inventory;
      if (sold <= 0 || so.inventory == 0 || r <= q_.r_min + 1e-9 || r >= q_.r_max - 1e-9) continue;
      // unconstrained tick: willing == sold -> f = 1
      const double fd = (1.0 - q_.fulfil_target) * q_.reward;
      const double term = r - mm.rating - fd;
      const double x = term / q_.rating_scale;
      if (x >= 0.95 || x <= -5) continue;
      if (!has_rival(o, f->second)) continue;
      const double avg = mm.price / (1.0 - x);
      mm.A = mm.A < 0 ? avg : (1 - q_.belief_rate) * mm.A + q_.belief_rate * avg;
    }
  }

  int tick_price(const PriceCtx& c) override {
    const int explored_before = explore_count_;
    const int base = BaselinePolicy::tick_price(c);
    Mem& mm = mem_[c.so->store_id];
    mm.planned = 0;
    const bool exploring = explore_count_ != explored_before;  // the learners need this probe
    if (!q_.enabled || c.stock_next <= 0 || c.final_tick || exploring || !has_rival(*c.o, c.si)) {
      ++n_fallback_;
      remember(c, base);
      return base;
    }
    const TickObs& o = *c.o;
    const MapSpec& m = *o.map;
    std::vector<ZoneView> zv;
    std::vector<int> zones = m.stores[c.si].zones;
    std::sort(zones.begin(), zones.end());
    for (int zid : zones) {
      auto zp = zone_pop_.find(zid);
      if (zp == zone_pop_.end()) continue;
      double rr = 0;
      auto zm = zone_members_.find(zid);
      if (zm != zone_members_.end())
        for (int j : zm->second)
          if (j != c.si && o.store_owner[j] >= 0) rr += o.store_rating[j];
      zv.push_back({static_cast<double>(zp->second), rr});
    }
    const double R = reservation_price(c.aw, k_);
    const double A = mm.A > 0 ? mm.A : static_cast<double>(c.ideal);
    const double r0 = o.store_rating[c.si];
    const int lo = std::max(1, static_cast<int>(std::ceil(c.unit_cost)) + 1);
    const int hi = std::max(lo, std::min(static_cast<int>(R) - 1, c.ideal + q_.up));
    const int from = std::max(lo, c.ideal - q_.down);
    const int ticks_left = std::max(1, c.T - c.o->tick);
    // 1) steady price p (p0 = p)
    int best_p = std::min(std::max(c.ideal, from), hi);
    double best_v = -kInf;
    for (int p = from; p <= hi; ++p) {
      const double v = rollout(zv, r0, A, R, c, p, p, ticks_left);
      if (v > best_v) { best_v = v; best_p = p; }
    }
    // 2) next-shopping price p0 given p (stock is fixed for that tick: rationing)
    int best_p0 = best_p;
    double best_v0 = best_v;
    const int hi0 = std::max(hi, base);
    for (int p0 = from; p0 <= hi0; ++p0) {
      const double v = rollout(zv, r0, A, R, c, p0, best_p, ticks_left);
      if (v > best_v0) { best_v0 = v; best_p0 = p0; }
    }
    // liquidity guard: a lower price means more prepaid supply; never trade into a cash squeeze
    // (game 180: thin margins + prepaid queues -> cash stuck at the buffer, no stock, no revenue)
    double units_p = 0;
    for (const auto& z : zv) {
      const double cust = std::floor(z.pop * r0 / (r0 + z.rival_rating_sum) + 0.5);
      units_p += std::floor(std::floor(cust * dpc_ + 0.5) * std::max(0.0, 1.0 - best_p / R) + 0.5);
    }
    const double cycle = std::min<double>(units_p, c.so->shelf_capacity) * c.unit_cost * contract_cap();
    if (best_p < c.ideal && static_cast<double>(o.cash) < q_.cash_cover * cycle) {
      ++n_fallback_;
      remember(c, base);
      return base;
    }
    const double v_base = rollout(zv, r0, A, R, c, base, c.ideal, ticks_left);
    last_A_ = A;
    last_gain_ = best_v0 - v_base;
    ++n_mpc_;
    mm.planned = best_p;
    remember(c, best_p0);
    return best_p0;
  }

  int supply_price(const PriceCtx& c, int price) const override {
    auto it = mem_.find(c.so->store_id);
    if (q_.enabled && it != mem_.end() && it->second.planned > 0) return it->second.planned;
    return BaselinePolicy::supply_price(c, price);
  }

 private:
  bool has_rival(const TickObs& o, int si) const {
    for (int zid : o.map->stores[si].zones) {
      auto zm = zone_members_.find(zid);
      if (zm == zone_members_.end()) continue;
      for (int j : zm->second)
        if (j != si && o.store_owner[j] >= 0 && o.store_owner[j] != o.my_team) return true;
    }
    return false;
  }

  void remember(const PriceCtx& c, int price) {
    Mem& mm = mem_[c.so->store_id];
    mm.tick = c.o->tick;
    mm.rating = c.o->store_rating[c.si];
    mm.price = price;
    mm.stock = c.stock_next;
  }

  // value of (p0 at the next shopping, then p) over the remaining game
  double rollout(const std::vector<ZoneView>& zv, double r, double A, double R, const PriceCtx& c, int p0, int p,
                 int ticks_left) const {
    const int n = std::min(ticks_left, q_.horizon);
    const double shelf = c.so->shelf_capacity;
    double total = 0, last = 0;
    std::vector<double> will(zv.size()), riv(zv.size());
    for (int k = 0; k < n; ++k) {
      const double price = k == 0 ? p0 : p;
      const double frac = std::max(0.0, 1.0 - price / R);
      double w_sum = 0;
      for (size_t z = 0; z < zv.size(); ++z) {
        const double share = r / (r + zv[z].rival_rating_sum);
        const double cust = std::floor(zv[z].pop * share + 0.5);
        const double pool = std::floor(cust * dpc_ + 0.5);
        will[z] = std::floor(pool * frac + 0.5);
        w_sum += will[z];
        riv[z] = std::floor(std::floor((zv[z].pop - cust) * dpc_ + 0.5) * std::max(0.0, 1.0 - A / R) + 0.5);
      }
      const double stock = k == 0 ? static_cast<double>(c.stock_next) : std::min(shelf, w_sum);
      const double sold = std::min(stock, w_sum);
      const double margin = price - (k == 0 ? c.unit_value : c.unit_cost);
      last = margin * sold;
      total += last;
      // rating update
      const double f = w_sum > 0 ? sold / w_sum : 1.0;
      double d = f >= q_.fulfil_target ? (f - q_.fulfil_target) * q_.reward : -(q_.fulfil_target - f) * q_.penalty;
      if (sold > 0) {
        for (size_t z = 0; z < zv.size(); ++z) {
          if (zv[z].rival_rating_sum <= 0 || riv[z] <= 0 || will[z] <= 0) continue;
          const double ours = sold * will[z] / w_sum;
          const double avg = (ours * price + riv[z] * A) / (ours + riv[z]);
          if (avg > 0) d += (ours / sold) * q_.rating_scale * (avg - price) / avg;
        }
      }
      r = std::min(q_.r_max, std::max(q_.r_min, r + d));
    }
    return total + last * std::max(0, ticks_left - n);
  }

  P2Params q_;
  std::map<int, Mem> mem_;
  int n_mpc_ = 0, n_fallback_ = 0;
  double last_A_ = 0, last_gain_ = 0;
};
}  // namespace

std::unique_ptr<Policy> make_pricing_p2(const std::string& params_json) {
  auto j = nlohmann::json::parse(params_json.empty() ? "{}" : params_json);
  if (!j.contains("a1_enabled")) j["a1_enabled"] = false;  // pure P2 unless combined explicitly
  P2Params q;
  auto take = [&](const char* k, auto& f) {
    if (j.contains(k)) {
      j[k].get_to(f);
      j.erase(k);
    }
  };
  take("p2_enabled", q.enabled);
  take("p2_horizon", q.horizon);
  take("p2_down", q.down);
  take("p2_up", q.up);
  take("p2_belief_rate", q.belief_rate);
  take("p2_cash_cover", q.cash_cover);
  take("p2_rating_scale", q.rating_scale);
  const A1Params a = A1Params::take(j);
  return std::make_unique<PricingP2Policy>(BaselineParams::from_json(j.dump()), a, q);
}
}  // namespace spice
