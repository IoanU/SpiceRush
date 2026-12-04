// Policy-side economics: exact C++ ports of bots/spicebot/econ.py (the functions the strategies
// use). Independent of engine/src (X's) so policies only depend on the public contract; parity
// with the Python oracle is tested in engine/tests/test_pol_*.cpp and bots/tests/test_pol_*.py.
// Floating-point: operations are written in the same order as the Python so results are
// bit-identical (the Python baseline is the reference for the live C++ bot, ADR-1).
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <vector>

namespace spice::pol {

inline constexpr double kDefaultDpc = 1.5;
inline constexpr double kDefaultK = 3.0;
inline constexpr int kDefaultPenaltyPct = 20;
inline constexpr double kInf = std::numeric_limits<double>::infinity();

// Java Math.round(double) = floor(x + 0.5)
inline int64_t java_round(double x) { return static_cast<int64_t>(std::floor(x + 0.5)); }
// Python 3 round(x) (ties to even), as an integer
inline int64_t py_round(double x) { return static_cast<int64_t>(std::nearbyint(x)); }

inline double average_wholesale(const std::vector<int>& prices) {
  if (prices.empty()) return 0.0;
  int64_t s = 0;  // Python sums ints exactly, then divides
  for (int p : prices) s += p;
  return static_cast<double>(s) / static_cast<double>(prices.size());
}

inline double reservation_price(double avg_w, double k) { return k * avg_w; }

// round(population * rating / sumRatings) per store; sum taken in the given order
inline std::vector<int64_t> split_customers(int64_t population, const std::vector<double>& ratings) {
  const size_t n = ratings.size();
  std::vector<int64_t> out(n);
  if (n == 0) return out;
  double total = 0.0;
  for (double r : ratings) total += r;
  if (total > 0)
    for (size_t i = 0; i < n; ++i) out[i] = java_round(static_cast<double>(population) * ratings[i] / total);
  else
    for (size_t i = 0; i < n; ++i) out[i] = population / static_cast<int64_t>(n);
  return out;
}

inline int64_t demand_pool(int64_t customers, double dpc) {
  return java_round(static_cast<double>(customers) * dpc);
}

inline double willing_fraction(double price, double avg_w, double k) {
  if (avg_w <= 0 || k <= 0) return 1.0;
  return std::max(0.0, 1.0 - price / (k * avg_w));
}

inline int64_t willing_demand(int64_t pool, double price, double avg_w, double k) {
  return java_round(static_cast<double>(pool) * willing_fraction(price, avg_w, k));
}

inline int max_contract_duration(int playing_ticks, double fraction) {
  return std::max(1, std::min(playing_ticks, static_cast<int>(std::floor(playing_ticks * fraction))));
}

// ContractRefundCalculator.calculate; start_tick < 0 = QUEUED (Python None)
inline int64_t contract_refund(int64_t offered_price, int64_t qty, int64_t duration, int64_t end_tick,
                               int64_t start_tick, int64_t current_tick, int64_t penalty_pct) {
  if (start_tick < 0 && current_tick >= end_tick) return 0;
  const int64_t cost_per_tick = offered_price * qty;
  const int64_t original = cost_per_tick * duration;
  int64_t remaining_ticks = duration;
  if (start_tick >= 0) remaining_ticks = std::max<int64_t>(0, duration - (current_tick - start_tick));
  const int64_t remaining_cost = cost_per_tick * remaining_ticks;
  const int64_t penalty = (remaining_cost / 100) * penalty_pct + (remaining_cost % 100) * penalty_pct / 100;
  return std::max<int64_t>(0, std::min(original, remaining_cost - penalty));
}

// paid-per-delivered-unit multiplier; cancel_after < 0 = run to expiry (Python None)
inline double unit_cost_multiplier(int d, int cancel_after, int penalty_pct) {
  if (cancel_after < 0) {
    const int k = std::max(0, d - 1);
    return k ? static_cast<double>(d) / k : kInf;
  }
  const double keep = 1 - penalty_pct / 100.0;
  const double paid = d - keep * (d - cancel_after);
  return paid / cancel_after;
}

}  // namespace spice::pol
