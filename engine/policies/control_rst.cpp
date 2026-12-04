// M3d — pricing P3: signal-processing / control view of pricing (design: docs/research/ALGOS_REPORT.md).
//
// Plant (per store, sampling period = 1 tick, one tick of delay: the price set after tick t acts
// at the shopping of t+1):  y = sold / customers = a - b * price      (a = dpc, b = dpc / (k w))
// Estimator: RLS with forgetting lambda (= a Kalman filter with a random-walk state) on uncensored
//   ticks (stock left over => sold == willing); regressors [1, -price].
// Exploration: Thompson sampling — draw (a, b) ~ N(theta_hat, sigma^2 P), price for the draw.
// Feedforward: profit optimum for the draw, p* = (a/b + c)/2, rationed to stock:
//   p_s = (a - stock/C)/b ;  p_ff = max(p*, p_s).
// Feedback: integral action on the fill ratio f = sold/stock towards f_ref (default 0.95):
//   delta_t = delta_{t-1} + K (f_{t-1} - f_ref),  clamped to +-clamp x p_ff (anti-windup).
//   PI mode: fixed K.  RST mode: pole placement for the first-order plant f = g p (+ offset),
//   g = -b C / stock  =>  closed-loop pole alpha needs K = (1 - alpha) / |g|.
// The baseline's demand learners (supply sizing) keep running untouched; P3 replaces only the
// price, after the baseline's own exploration ticks.
#include <algorithm>
#include <cmath>
#include <map>
#include <memory>
#include <random>
#include <string>

#include "auction_analytic.hpp"
#include "control_rst.hpp"
#include "json.hpp"

namespace spice {
namespace {
using namespace spice::pol;

struct P3Params {
  bool enabled = true;
  bool rst = true;            // false = PI with fixed gain
  double lambda = 0.97;       // RLS forgetting factor
  double f_ref = 0.95;        // fill-ratio set point
  double alpha = 0.5;         // RST closed-loop pole (0 = deadbeat, ->1 = slow)
  double k_pi = 4.0;          // PI integral gain (price units per unit of fill error)
  double clamp = 0.15;        // anti-windup: |delta| <= clamp x p_ff
  bool thompson = false;      // costs ~3% median (held-out); on for research runs
  double ts_scale = 1.0;      // posterior width multiplier
  bool own_supply = false;    // size supply for P3's price (false: the baseline's ideal price)
};

class PricingP3Policy final : public AuctionA1Policy {
 public:
  PricingP3Policy(BaselineParams bp, A1Params a, P3Params q) : AuctionA1Policy(bp, a), q_(q) {}
  const char* name() const override { return "pricing_p3"; }
  void reset(uint64_t seed, int team) override {
    AuctionA1Policy::reset(seed, team);
    mem_.clear();
    rng_.seed(seed * 0x9E3779B97F4A7C15ULL + static_cast<uint64_t>(team) * 7919 + 3);
    n_ctrl_ = 0;
  }
  void explain(std::vector<std::pair<std::string, double>>& out) const override {
    AuctionA1Policy::explain(out);
    out.push_back({"p3_ctrl_decisions", static_cast<double>(n_ctrl_)});
    out.push_back({"p3_a", last_a_});
    out.push_back({"p3_b", last_b_});
    out.push_back({"p3_delta", last_delta_});
    out.push_back({"p3_fill", last_fill_});
  }

 protected:
  struct Mem {
    int tick = -1000;
    int price = 0;
    int64_t stock = 0;
    double cust = 0;
    // RLS state, theta = [a, b] for y = a - b p, P = covariance (symmetric 2x2)
    double a = 0, b = 0, P11 = 1e3, P12 = 0, P22 = 1e3, s2 = 0.01;
    int n = 0;
    double fill = -1, delta = 0;
  };

  void on_observe(const TickObs& o) override {
    if (!q_.enabled) return;
    for (const auto& so : o.my_stores) {
      auto it = mem_.find(so.store_id);
      if (it == mem_.end() || it->second.tick != o.tick - 1 || it->second.stock <= 0 || it->second.cust <= 0) continue;
      Mem& m = it->second;
      const double sold = static_cast<double>(m.stock - so.inventory);
      if (sold < 0) continue;
      m.fill = sold / m.stock;
      if (so.inventory == 0) continue;  // censored (sold out): no estimator update, but fill = 1 feeds back
      // RLS with forgetting on y = a*1 + b*(-p)
      const double y = sold / m.cust, x1 = 1.0, x2 = -static_cast<double>(m.price);
      const double Px1 = m.P11 * x1 + m.P12 * x2, Px2 = m.P12 * x1 + m.P22 * x2;
      const double den = q_.lambda + x1 * Px1 + x2 * Px2;
      const double k1 = Px1 / den, k2 = Px2 / den;
      const double err = y - (m.a * x1 + m.b * x2);
      m.a += k1 * err;
      m.b += k2 * err;
      m.P11 = (m.P11 - k1 * Px1) / q_.lambda;
      m.P12 = (m.P12 - k1 * Px2) / q_.lambda;
      m.P22 = (m.P22 - k2 * Px2) / q_.lambda;
      m.s2 = 0.9 * m.s2 + 0.1 * err * err;
      ++m.n;
    }
  }

  int tick_price(const PriceCtx& c) override {
    const int explored_before = explore_count_;
    const int base = BaselinePolicy::tick_price(c);
    Mem& m = mem_[c.so->store_id];
    double C = 0;
    for (int64_t x : c.customers) C += static_cast<double>(x);
    const bool exploring = explore_count_ != explored_before;
    int price = base;
    if (q_.enabled && !exploring && !c.final_tick && c.stock_next > 0 && C > 0) {
      if (m.n < 3) {  // prior from the baseline learners: a = dpc, b = dpc/(k w)
        m.a = dpc_;
        m.b = dpc_ / (k_ * c.aw);
      }
      double a = m.a, b = m.b;
      if (q_.thompson && m.n >= 3) {
        std::normal_distribution<double> nd(0.0, 1.0);
        const double s = std::sqrt(std::max(1e-12, m.s2)) * q_.ts_scale;
        const double l11 = std::sqrt(std::max(0.0, m.P11));  // Cholesky of P
        const double l21 = l11 > 0 ? m.P12 / l11 : 0.0;
        const double l22 = std::sqrt(std::max(0.0, m.P22 - l21 * l21));
        const double z1 = nd(rng_), z2 = nd(rng_);
        a += s * l11 * z1;
        b += s * (l21 * z1 + l22 * z2);
      }
      if (a > 0 && b > 0) {
        const double p_star = (a / b + c.unit_cost) / 2;
        const double p_s = (a - static_cast<double>(c.stock_next) / C) / b;
        const double p_ff = std::max(p_star, p_s);
        if (m.fill >= 0) {  // integral action on the last fill ratio
          const double g = b * C / static_cast<double>(c.stock_next);
          const double K = q_.rst ? (1 - q_.alpha) / std::max(1e-6, g) : q_.k_pi;
          m.delta += K * (m.fill - q_.f_ref);
          const double lim = q_.clamp * p_ff;
          m.delta = std::min(lim, std::max(-lim, m.delta));
        }
        const double R = a / b;
        const double p = p_ff + m.delta;
        price = static_cast<int>(std::lround(std::min(R - 1, std::max(c.unit_cost + 1, p))));
        last_a_ = a;
        last_b_ = b;
        last_delta_ = m.delta;
        last_fill_ = m.fill;
        ++n_ctrl_;
      }
    }
    m.tick = c.o->tick;
    m.price = std::max(1, price);
    m.stock = c.stock_next;
    m.cust = C;
    return m.price;
  }

  int supply_price(const PriceCtx& c, int price) const override {
    return q_.enabled && q_.own_supply ? price : BaselinePolicy::supply_price(c, price);
  }

 private:
  P3Params q_;
  std::map<int, Mem> mem_;
  std::mt19937_64 rng_;
  int n_ctrl_ = 0;
  double last_a_ = 0, last_b_ = 0, last_delta_ = 0, last_fill_ = 0;
};
}  // namespace

std::unique_ptr<Policy> make_pricing_p3(const std::string& params_json) {
  auto j = nlohmann::json::parse(params_json.empty() ? "{}" : params_json);
  if (!j.contains("a1_enabled")) j["a1_enabled"] = false;
  P3Params q;
  auto take = [&](const char* k, auto& f) {
    if (j.contains(k)) {
      j[k].get_to(f);
      j.erase(k);
    }
  };
  take("p3_enabled", q.enabled);
  take("p3_rst", q.rst);
  take("p3_lambda", q.lambda);
  take("p3_f_ref", q.f_ref);
  take("p3_alpha", q.alpha);
  take("p3_k_pi", q.k_pi);
  take("p3_clamp", q.clamp);
  take("p3_thompson", q.thompson);
  take("p3_ts_scale", q.ts_scale);
  take("p3_own_supply", q.own_supply);
  const A1Params a = A1Params::take(j);
  return std::make_unique<PricingP3Policy>(BaselineParams::from_json(j.dump()), a, q);
}
}  // namespace spice
