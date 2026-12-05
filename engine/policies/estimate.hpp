// Online learners of the hidden game settings: exact C++ port of bots/spicebot/estimate.py.
//   DemandEstimator  -> demandPerCustomer (dpc) and elasticity k from own sales
//   infer_penalty    -> contractCancelPenaltyPercent from score - cash - shelf value
//   HorizonBelief    -> playingTicks from the contract-cap probe + ticks seen
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <set>
#include <utility>
#include <vector>

#include "pol_econ.hpp"

namespace spice::pol {

struct SalesObs {
  int tick;
  int store_id;
  int price;
  std::vector<int64_t> customers;  // per served zone (zone id order)
  int64_t sold;
  bool censored;  // sold out: willing >= sold
};

inline int64_t predict_willing(const std::vector<int64_t>& customers, int price, double dpc, double k, double avg_w) {
  const double frac = willing_fraction(price, avg_w, k);
  int64_t s = 0;
  for (int64_t c : customers) s += java_round(static_cast<double>(demand_pool(c, dpc)) * frac);
  return s;
}

struct DemandEstimate {
  double dpc, k;
  int n_exact, n_prices;
  double rms;
  bool confident;
};

class DemandEstimator {
 public:
  DemandEstimator(double avg_w, double prior_dpc, double prior_k, int max_obs = 60)
      : avg_w_(avg_w), prior_dpc_(prior_dpc), prior_k_(prior_k), max_obs_(max_obs) {}

  void add(const SalesObs& o) {
    int64_t c = 0;
    for (int64_t x : o.customers) c += x;
    if (o.sold < 0 || c <= 0) return;
    obs_.push_back(o);
    if (static_cast<int>(obs_.size()) > max_obs_) obs_.erase(obs_.begin(), obs_.end() - max_obs_);
  }
  size_t size() const { return obs_.size(); }
  const std::vector<SalesObs>& obs() const { return obs_; }

  // bound: stop once the partial sum reaches it (every term is >= 0, callers only keep a strictly
  // smaller loss, so the decision is unchanged — a pure speed-up)
  double loss(double dpc, double k, double bound = kInf) const {
    double err = 0.0;
    for (const auto& o : obs_) {
      const int64_t pred = predict_willing(o.customers, o.price, dpc, k, avg_w_);
      if (!o.censored) {
        const int64_t e = pred - o.sold;
        err += static_cast<double>(e * e);
      } else if (pred < o.sold) {
        const int64_t e = o.sold - pred;
        err += static_cast<double>(e * e);
      }
      if (err >= bound) return err;
    }
    return err;
  }

  // loss() with the pools precomputed (same terms; integer squares, so the sum is exact in any order)
  double loss_pools(const std::vector<int64_t>& pools, double k, double bound) const {
    double err = 0.0;
    size_t z = 0;
    for (const auto& o : obs_) {
      const double frac = willing_fraction(o.price, avg_w_, k);
      int64_t pred = 0;
      for (size_t n = 0; n < o.customers.size(); ++n) pred += java_round(static_cast<double>(pools[z++]) * frac);
      if (!o.censored) {
        const int64_t e = pred - o.sold;
        err += static_cast<double>(e * e);
      } else if (pred < o.sold) {
        const int64_t e = o.sold - pred;
        err += static_cast<double>(e * e);
      }
      if (err >= bound) return err;
    }
    return err;
  }

  std::pair<double, double> k_bounds() const {
    const double w = avg_w_;
    bool any_lo = false, any_hi = false;
    double lo = 0, hi = 0;
    for (const auto& o : obs_) {
      if (o.sold > 0 && o.price > 0) {
        const double v = o.price / w;
        lo = any_lo ? std::max(lo, v) : v;
        any_lo = true;
      }
      if (o.sold == 0 && !o.censored && o.price > 0) {
        const double v = o.price / w;
        hi = any_hi ? std::min(hi, v) : v;
        any_hi = true;
      }
    }
    return {any_lo ? lo : 1.0, any_hi ? hi : kInf};
  }

  double clamp_k(double k) const {
    auto [lo, hi] = k_bounds();
    if (hi < kInf && k >= hi) k = std::max(lo * 1.001, lo > 1.0 ? (lo + hi) / 2 : hi * 0.85);
    if (k <= lo) k = hi == kInf ? lo * 1.05 : (lo + std::min(hi, lo * 1.1)) / 2;
    return k;
  }

  // warm = true (param est_warm, default off; X17): when the previous call took the 2-price path, start
  // from its (dpc, k), skip the search if the newest observation is already predicted exactly, and
  // otherwise search the finest zoom only. Not decision-identical to estimate(): gate it before use.
  // Smallest dpc (at k) that predicts at least `sold` for every sold-out observation: what the sell-outs
  // prove about demand. Returns `floor_dpc` when no observation raises it.
  double censored_lower_bound(double k, double floor_dpc) const {
    double lb = floor_dpc;
    for (const auto& o : obs_) {
      if (!o.censored || o.sold <= 0 || o.price <= 0) continue;
      int64_t c = 0;
      for (int64_t x : o.customers) c += x;
      const double frac = willing_fraction(o.price, avg_w_, k);
      if (c <= 0 || frac <= 0) continue;
      double d = static_cast<double>(o.sold) / (static_cast<double>(c) * frac);
      for (int step = 0; step < 50 && predict_willing(o.customers, o.price, d, k, avg_w_) < o.sold; ++step) d *= 1.002;
      lb = std::max(lb, d);
    }
    return std::min(lb, 20.0);
  }

  // censored_lb (param est_censored_lb, default off = Python parity): with no uncensored observation
  // (a store that sells out every tick), start from the sell-out lower bound instead of the prior dpc.
  DemandEstimate estimate(bool warm = false, bool censored_lb = false) const {
    std::vector<const SalesObs*> exact;
    exact.reserve(obs_.size());
    // == std::set<int> of the exact obs' prices: only its size and smallest element are used
    f_seen_.clear();
    int first_price = 0;
    for (const auto& o : obs_)
      if (!o.censored && o.price > 0 && o.sold > 0) {
        exact.push_back(&o);
        if (std::find(f_seen_.begin(), f_seen_.end(), o.price) == f_seen_.end()) {
          first_price = f_seen_.empty() ? o.price : std::min(first_price, o.price);
          f_seen_.push_back(o.price);
        }
      }
    const size_t n_prices = f_seen_.size();
    const bool two_prices = n_prices >= 2;
    if (exact.empty()) {
      const double k0 = clamp_k(prior_k_);
      return {censored_lb ? censored_lower_bound(k0, prior_dpc_) : prior_dpc_, k0, 0, 0, kInf, false};
    }
    const double w = avg_w_;
    double best_loss, dpc, k;
    if (two_prices) {
      double s11 = 0, s12 = 0, s22 = 0, t1 = 0, t2 = 0;
      for (const SalesObs* o : exact) {
        int64_t c = 0;
        for (int64_t x : o->customers) c += x;
        const double x1 = static_cast<double>(c);
        const double x2 = static_cast<double>(-c * o->price);
        s11 += x1 * x1;
        s12 += x1 * x2;
        s22 += x2 * x2;
        t1 += x1 * static_cast<double>(o->sold);
        t2 += x2 * static_cast<double>(o->sold);
      }
      const double det = s11 * s22 - s12 * s12;
      double dpc0, k0;
      if (std::abs(det) > 1e-9) {
        const double a = (t1 * s22 - t2 * s12) / det;
        const double b = (s11 * t2 - s12 * t1) / det;
        dpc0 = a > 0 ? a : prior_dpc_;
        k0 = (b > 0 && a > 0) ? a / (b * w) : prior_k_;
      } else {
        dpc0 = prior_dpc_;
        k0 = prior_k_;
      }
      dpc0 = std::min(std::max(dpc0, 0.05), 20.0);
      k0 = std::min(std::max(k0, 1.01), 50.0);
      if (warm && has_last_) {
        dpc = last_dpc_;
        k = last_k_;
        best_loss = loss(dpc, k);
        const SalesObs& nw = obs_.back();
        const int64_t pred = predict_willing(nw.customers, nw.price, dpc, k, avg_w_);
        const bool exact_hit = nw.censored ? pred >= nw.sold : pred == nw.sold;
        if (!exact_hit) {
          static const double kFine[] = {0.01};
          grid_search(dpc, k, best_loss, kFine, 1);
        }
      } else {
        best_loss = loss(dpc0, k0);
        dpc = dpc0;
        k = k0;
        static const double kAll[] = {0.15, 0.04, 0.01};
        grid_search(dpc, k, best_loss, kAll, 3);
      }
      last_dpc_ = dpc;
      last_k_ = k;
      has_last_ = true;
    } else {
      k = clamp_k(prior_k_);
      const double frac = willing_fraction(first_price, w, k);
      int64_t num = 0;
      double den = 0.0;
      for (const SalesObs* o : exact) num += o->sold;
      for (const SalesObs* o : exact) {
        int64_t c = 0;
        for (int64_t x : o->customers) c += x;
        den += static_cast<double>(c) * frac;
      }
      dpc = den > 0 ? static_cast<double>(num) / den : prior_dpc_;
      best_loss = loss(dpc, k);
      for (double scale : {0.1, 0.02})
        for (int i = -10; i <= 10; ++i) {
          const double d = dpc * (1 + scale * i / 10);
          if (d > 0) {
            const double l = loss(d, k, best_loss);
            if (l < best_loss) {
              best_loss = l;
              dpc = d;
            }
          }
        }
    }
    const double rms = std::sqrt(best_loss / std::max<size_t>(1, exact.size()));
    size_t max_zones = 0;
    for (const SalesObs* o : exact) max_zones = std::max(max_zones, o->customers.size());
    const bool confident = exact.size() >= 3 && rms <= 1.5 + 0.5 * static_cast<double>(max_zones);
    return {dpc, k, static_cast<int>(exact.size()), static_cast<int>(n_prices), rms, confident};
  }

 private:
  double avg_w_, prior_dpc_, prior_k_;
  int max_obs_;
  std::vector<SalesObs> obs_;

  // ---- speed (X17): decision-identical rewrite of the 3-zoom 17x17 grid of estimate().
  // Same candidate order and the same strict `<` updates, so the chosen (dpc, k) is bit-identical:
  //  * observations flattened once per estimate() (one contiguous customers array, no per-eval allocs)
  //  * willing_fraction(price, avg_w, kk) computed once per (obs, kk) per zoom, not once per (dpc, kk)
  //  * java_round(x) = floor(x + 0.5) == truncation for x >= 0 (pools and fractions are never negative)
  //  * obs visited in descending error at the zoom's centre, so the early-exit bound triggers sooner;
  //    the loss is a sum of integer squares (exact in double), so its value does not depend on the order
  mutable std::vector<int64_t> f_cust_, f_pool_, f_sold_;
  mutable std::vector<uint32_t> f_off_, f_order_;
  mutable std::vector<int> f_price_, f_seen_;
  mutable std::vector<uint8_t> f_cens_;
  mutable std::vector<double> f_frac_;  // [kk index][obs]
  mutable std::vector<int64_t> f_err_, f_w_;
  mutable std::vector<const SalesObs*> f_rep_;
  mutable double last_dpc_ = 0, last_k_ = 0;  // warm start (est_warm)
  mutable bool has_last_ = false;

  static int64_t round_nonneg(double x) { return static_cast<int64_t>(x + 0.5); }

  // identical observations (same price, customers, sold, censored) have identical error terms: keep one
  // with a weight (w * term is an exact integer, so the loss value is unchanged). Returns the count kept.
  size_t flatten() const {
    f_off_.clear();
    f_cust_.clear();
    f_price_.clear();
    f_sold_.clear();
    f_cens_.clear();
    f_w_.clear();
    f_rep_.clear();
    for (const SalesObs& o : obs_) {
      size_t u = 0;
      for (; u < f_rep_.size(); ++u) {
        const SalesObs& r = *f_rep_[u];
        if (r.price == o.price && r.sold == o.sold && r.censored == o.censored && r.customers == o.customers) break;
      }
      if (u < f_rep_.size()) {
        ++f_w_[u];
        continue;
      }
      f_rep_.push_back(&o);
      f_w_.push_back(1);
      f_off_.push_back(static_cast<uint32_t>(f_cust_.size()));
      f_cust_.insert(f_cust_.end(), o.customers.begin(), o.customers.end());
      f_price_.push_back(o.price);
      f_sold_.push_back(o.sold);
      f_cens_.push_back(o.censored ? 1 : 0);
    }
    f_off_.push_back(static_cast<uint32_t>(f_cust_.size()));
    f_pool_.resize(f_cust_.size());
    return f_rep_.size();
  }

  void fill_pools(double d) const {
    for (size_t z = 0; z < f_cust_.size(); ++z) f_pool_[z] = round_nonneg(static_cast<double>(f_cust_[z]) * d);
  }

  // error term of (deduplicated) obs i, times its weight, for the current pools and fraction row
  int64_t term(size_t i, const double* fr) const {
    const double frac = fr[i];
    int64_t pred = 0;
    for (uint32_t z = f_off_[i]; z < f_off_[i + 1]; ++z) pred += round_nonneg(static_cast<double>(f_pool_[z]) * frac);
    const int64_t sold = f_sold_[i];
    if (!f_cens_[i]) return f_w_[i] * (pred - sold) * (pred - sold);
    if (pred < sold) return f_w_[i] * (sold - pred) * (sold - pred);
    return 0;
  }

  double loss_flat(const double* fr, double bound) const {
    double err = 0.0;
    const size_t n = f_order_.size();
    for (size_t p = 0; p < n; ++p) {
      err += static_cast<double>(term(f_order_[p], fr));
      if (err >= bound) return err;
    }
    return err;
  }

  void grid_search(double& dpc, double& k, double& best_loss, const double* scales, int n_scales) const {
    const size_t n = flatten();
    f_order_.resize(n);
    f_err_.resize(n);
    f_frac_.resize(17 * n);
    double kks[17];
    bool kok[17];
    for (int si = 0; si < n_scales; ++si) {
      const double scale = scales[si];
      const double bd = dpc, bk = k;
      for (int j = -8; j <= 8; ++j) {
        const double kk = bk * (1 + scale * j / 8);
        kks[j + 8] = kk;
        kok[j + 8] = kk > 1.0;
        if (!kok[j + 8]) continue;
        double* fr = &f_frac_[static_cast<size_t>(j + 8) * n];
        for (size_t i = 0; i < n; ++i) fr[i] = willing_fraction(f_price_[i], avg_w_, kk);
      }
      // visit order: largest error at the zoom's centre (bd, bk) first (only changes how soon we stop)
      fill_pools(bd);
      {
        double* fr0 = &f_frac_[8 * n];  // j == 0 -> kk == bk
        if (kok[8]) {
          for (size_t i = 0; i < n; ++i) f_err_[i] = term(i, fr0);
        } else {
          std::fill(f_err_.begin(), f_err_.end(), 0);
        }
        for (size_t i = 0; i < n; ++i) f_order_[i] = static_cast<uint32_t>(i);
        std::sort(f_order_.begin(), f_order_.end(), [&](uint32_t a, uint32_t b) {
          return f_err_[a] != f_err_[b] ? f_err_[a] > f_err_[b] : a < b;
        });
      }
      for (int i = -8; i <= 8; ++i) {
        const double d = bd * (1 + scale * i / 8);
        if (d <= 0) continue;
        fill_pools(d);
        for (int j = -8; j <= 8; ++j) {
          if (!kok[j + 8]) continue;
          const double l = loss_flat(&f_frac_[static_cast<size_t>(j + 8) * n], best_loss);
          if (l < best_loss) {
            best_loss = l;
            dpc = d;
            k = kks[j + 8];
          }
        }
      }
    }
  }
};

struct LiveContract {
  int64_t offered_price, qty, duration, end_tick, start_tick;  // start_tick < 0 = QUEUED
};

// Solve score = cash + shelf*min_price + sum refund(pi) for the integer penalty pi; -1 = unknown
inline int infer_penalty_percent(int64_t score, int64_t cash, int64_t shelf_units, int64_t min_supplier_price,
                                 const std::vector<LiveContract>& contracts, int64_t current_tick) {
  if (contracts.empty()) return -1;
  const int64_t target = score - cash - shelf_units * min_supplier_price;
  int first = -1, lo = 1000, hi = -1;
  for (int pi = 0; pi <= 100; ++pi) {
    int64_t total = 0;
    for (const auto& c : contracts)
      total += contract_refund(c.offered_price, c.qty, c.duration, c.end_tick, c.start_tick, current_tick, pi);
    if (total == target) {
      if (first < 0) first = pi;
      lo = std::min(lo, pi);
      hi = std::max(hi, pi);
    }
  }
  if (first < 0) return -1;
  if (hi - lo > 1) return -1;  // ambiguous
  return first;
}

// Belief over playingTicks (see estimate.py HorizonBelief for the reasoning)
struct HorizonBelief {
  int exact = 0;  // 0 = unknown
  int prior = 50;
  double fraction = 0.1;
  int cap = 0;  // 0 = not probed yet
  int min_seen = 0;
  double quantile = 0.8;
  bool has_bounds = false;
  int lo = 0, hi = 0;

  void set_cap(int c) {
    cap = c;
    has_bounds = true;
    if (c <= 1) {
      lo = 1;
      hi = std::max(1, static_cast<int>(std::ceil(2 / fraction)) - 1);
    } else {
      lo = static_cast<int>(std::ceil(c / fraction));
      hi = static_cast<int>(std::ceil((c + 1) / fraction)) - 1;
    }
  }
  void observe_tick(int t) { min_seen = std::max(min_seen, t); }
  int plan_T() const {
    if (exact) return exact;
    if (!has_bounds) return std::max(prior, min_seen + 1);
    if (min_seen > hi) return std::max(prior, static_cast<int>(1.5 * min_seen) + 5);
    if (min_seen < lo) return lo;
    const int rest_lo = min_seen + 1;
    return std::max(rest_lo, static_cast<int>(py_round(rest_lo + quantile * (hi - rest_lo))));
  }
};

inline bool revenue_consistent(int64_t observed_delta, const std::vector<std::pair<int64_t, int64_t>>& price_sold) {
  int64_t s = 0;
  for (auto [p, q] : price_sold)
    if (p > 0) s += p * q;
  return observed_delta == s;
}

}  // namespace spice::pol
