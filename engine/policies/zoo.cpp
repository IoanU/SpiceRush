// M2 rival zoo: sparring opponents so tuning never overfits to self-play (WORKFLOW_DECISIONS 6.4).
//   zoo_aggressive  baseline that pays up to the full store value and always escalates with 0 stores
//   zoo_passive     baseline that wants one store, values it at 15% and only escalates in the last round
//   zoo_undercut    baseline supply, price fixed at 0.4 R (floods its zones, drags zone averages down)
//   zoo_premium     baseline supply, price fixed at 0.85 R (few units, high margin)
//   zoo_go          the organizers' reference Go bot (playbot/internal/strategy/naive.go) as run in
//                   the arena ("go:--contract-dur 5 --contract-qty 60")
//   zoo_random      seeded random bids, prices and orders inside the legal ranges
// Each preset takes the same params JSON as "baseline"; user keys override the preset.
#include <algorithm>
#include <memory>
#include <random>
#include <string>

#include "baseline.hpp"
#include "json.hpp"
#include "pol_econ.hpp"
#include "zoo.hpp"

namespace spice {
namespace {
using nlohmann::json;
using namespace spice::pol;

std::string merge(const char* preset, const std::string& user) {
  json p = json::parse(preset);
  const json u = json::parse(user.empty() ? "{}" : user);
  for (auto it = u.begin(); it != u.end(); ++it) p[it.key()] = it.value();
  return p.dump();
}

class NamedBaseline final : public BaselinePolicy {
 public:
  NamedBaseline(const char* name, BaselineParams p) : BaselinePolicy(p), name_(name) {}
  const char* name() const override { return name_; }

 private:
  const char* name_;
};

double avg_price(const MapSpec& m) {
  std::vector<int> v;
  for (const auto& s : m.suppliers) v.push_back(s.price);
  return average_wholesale(v);
}

// ---------------------------------------------------------------- reference Go bot (naive.go)
struct GoParams {
  double bid_multiplier = 0.3, price_margin = 1.2;
  int contract_qty = 60, contract_dur = 5, max_contracts = 3;
};

class GoLikePolicy final : public Policy {
 public:
  explicit GoLikePolicy(const std::string& params_json) {
    const json j = json::parse(params_json.empty() ? "{}" : params_json);
    p_.bid_multiplier = j.value("bid_multiplier", p_.bid_multiplier);
    p_.price_margin = j.value("price_margin", p_.price_margin);
    p_.contract_qty = j.value("contract_qty", p_.contract_qty);
    p_.contract_dur = j.value("contract_dur", p_.contract_dur);
    p_.max_contracts = j.value("max_contracts", p_.max_contracts);
  }
  const char* name() const override { return "zoo_go"; }
  void reset(uint64_t, int) override {
    bid_once_ = false;
    priced_.clear();
  }
  // Bids balance x multiplier on the first round it sees while owning nothing, then never again
  // (pendingBids is optimistic and never decremented in naive.go).
  int64_t bid_cap(const AuctionObs& o) override {
    if (o.owned > 0 || bid_once_) return 0;
    bid_once_ = true;
    return std::max<int64_t>(1, static_cast<int64_t>(static_cast<double>(o.cash) * p_.bid_multiplier));
  }
  // All suppliers share one category:tier, so naive.go holds ONE live contract, always with the
  // first listed supplier, delivered to its first store; it prices each store once, at cost x margin.
  void on_tick(const TickObs& o, TickAction& out) override {
    if (o.my_stores.empty() || o.map->suppliers.empty()) return;
    const SupplierSpec& sup = o.map->suppliers[0];
    if (o.my_contracts.empty() && p_.max_contracts > 0) {
      const int dur = p_.contract_dur;  // rejected by the engine if above the cap, like the server
      const int64_t cost = static_cast<int64_t>(sup.price) * p_.contract_qty * dur;
      if (cost <= o.cash) out.orders.push_back({sup.id, o.my_stores[0].store_id, p_.contract_qty, sup.price, dur});
    }
    for (const auto& s : o.my_stores) {
      bool has_contract = false;
      for (const auto& c : o.my_contracts) has_contract |= c.store_id == s.store_id;
      if (!has_contract || std::find(priced_.begin(), priced_.end(), s.store_id) != priced_.end()) continue;
      priced_.push_back(s.store_id);
      out.prices.push_back({s.store_id, std::max(1, static_cast<int>(sup.price * p_.price_margin))});
    }
  }

 private:
  GoParams p_;
  bool bid_once_ = false;
  std::vector<int> priced_;
};

// ---------------------------------------------------------------- random (legal) opponent
class RandomPolicy final : public Policy {
 public:
  explicit RandomPolicy(const std::string& params_json) {
    const json j = json::parse(params_json.empty() ? "{}" : params_json);
    bid_prob_ = j.value("bid_prob", 0.5);
    max_bid_frac_ = j.value("max_bid_frac", 0.5);
    max_live_ = j.value("max_live_contracts", 4);
  }
  const char* name() const override { return "zoo_random"; }
  void reset(uint64_t seed, int team) override { rng_.seed(seed * 0x9E3779B97F4A7C15ULL + static_cast<uint64_t>(team) + 1); }
  int64_t bid_cap(const AuctionObs& o) override {
    if (o.owned >= o.max_stores_per_team || o.cash <= 0) return 0;
    std::uniform_real_distribution<double> u(0.0, 1.0);
    const bool last = o.owned == 0 && o.rounds_left == 0;  // never DNQ on purpose
    if (!last && u(rng_) >= bid_prob_) return 0;
    return static_cast<int64_t>(static_cast<double>(o.cash) * max_bid_frac_ * (last ? 1.0 : u(rng_)));
  }
  void on_tick(const TickObs& o, TickAction& out) override {
    const MapSpec& m = *o.map;
    if (m.suppliers.empty()) return;
    std::uniform_real_distribution<double> u(0.0, 1.0);
    int mn = m.suppliers[0].price;
    for (const auto& s : m.suppliers) mn = std::min(mn, s.price);
    const double R = 3.0 * avg_price(m);  // prior k: the random bot learns nothing
    int64_t cash = o.cash;
    int live = static_cast<int>(o.my_contracts.size());
    for (const auto& s : o.my_stores) {
      const int price = std::max(1, static_cast<int>(mn + u(rng_) * (R - mn)));
      if (price != s.price) out.prices.push_back({s.store_id, price});
      if (live >= max_live_ || u(rng_) < 0.5) continue;
      const auto& sup = m.suppliers[static_cast<size_t>(u(rng_) * m.suppliers.size()) % m.suppliers.size()];
      const int dur = 2 + static_cast<int>(u(rng_) * std::max(1, o.max_contract_duration - 1));
      const int qty = 5 + static_cast<int>(u(rng_) * 76);
      const int64_t cost = static_cast<int64_t>(sup.price) * qty * std::min(dur, o.max_contract_duration);
      if (o.max_contract_duration < 2 || cost > cash) continue;
      out.orders.push_back({sup.id, s.store_id, std::min(qty, sup.capacity), sup.price, std::min(dur, o.max_contract_duration)});
      cash -= cost;
      ++live;
    }
  }

 private:
  std::mt19937_64 rng_;
  double bid_prob_, max_bid_frac_;
  int max_live_;
};

std::unique_ptr<Policy> preset(const char* name, const char* json_preset, const std::string& user) {
  return std::make_unique<NamedBaseline>(name, BaselineParams::from_json(merge(json_preset, user)));
}
}  // namespace

std::unique_ptr<Policy> make_zoo_policy(const std::string& name, const std::string& params_json) {
  if (name == "zoo_aggressive")
    return preset("zoo_aggressive",
                  R"({"value_haircut": 1.0, "reserve_cash": 5000, "must_win_rounds_left": 1000000, "must_win_cap_frac": 0.5})",
                  params_json);
  if (name == "zoo_passive")
    return preset("zoo_passive", R"({"value_haircut": 0.15, "must_win_rounds_left": 1, "max_stores_wanted": 1})",
                  params_json);
  if (name == "zoo_undercut") return preset("zoo_undercut", R"({"fixed_price_frac": 0.4})", params_json);
  if (name == "zoo_premium") return preset("zoo_premium", R"({"fixed_price_frac": 0.85})", params_json);
  if (name == "zoo_go") return std::make_unique<GoLikePolicy>(params_json);
  if (name == "zoo_random") return std::make_unique<RandomPolicy>(params_json);
  return nullptr;
}

std::vector<std::string> zoo_policy_names() {
  return {"zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"};
}
}  // namespace spice
