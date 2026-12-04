// "script" policy: replays a fixed list of bids / prices / orders / cancels. Engine-internal test
// fixture (parity tests against spicebot.econ), not a strategy; X owns it. Params JSON:
//   {"bids": {"<store_id>": cap, ...}, "default_bid": 0,
//    "prices": [{"tick": t, "store_id": s, "price": p}],
//    "orders": [{"tick": t, "supplier_id": k, "store_id": s, "qty": q, "price": p, "duration": d,
//                "key": k}],  // key (optional) = real contract id: equal-price queue order across teams
//    "cancels": [{"tick": t, "nth": i}]}      // i = this team's i-th submitted contract (0-based)
#pragma once
#include <algorithm>
#include <map>
#include <string>
#include <vector>

#include "json.hpp"
#include "spice/api.hpp"

namespace spice::detail {

class ScriptPolicy final : public Policy {
 public:
  explicit ScriptPolicy(const nlohmann::json& p) {
    if (p.contains("bids"))
      for (auto it = p["bids"].begin(); it != p["bids"].end(); ++it) bids_[std::stoi(it.key())] = it.value().get<int64_t>();
    default_bid_ = p.value("default_bid", int64_t{0});
    if (p.contains("prices"))
      for (const auto& x : p["prices"]) prices_.push_back({x["tick"].get<int>(), {x["store_id"].get<int>(), x["price"].get<int>()}});
    if (p.contains("orders"))
      for (const auto& x : p["orders"])
        orders_.push_back({x["tick"].get<int>(),
                           {x["supplier_id"].get<int>(), x["store_id"].get<int>(), x["qty"].get<int>(),
                            x["price"].get<int>(), x["duration"].get<int>(), x.value("key", int64_t{0})}});
    if (p.contains("cancels"))
      for (const auto& x : p["cancels"]) cancels_.push_back({x["tick"].get<int>(), x["nth"].get<int>()});
  }
  const char* name() const override { return "script"; }
  void reset(uint64_t, int) override { seen_.clear(); }
  int64_t bid_cap(const AuctionObs& o) override {
    auto f = bids_.find(o.map->stores[o.store_index].id);
    return f == bids_.end() ? default_bid_ : f->second;
  }
  void on_tick(const TickObs& o, TickAction& out) override {
    // learn the ids of contracts submitted earlier (all visible one tick later: live or expired)
    std::vector<int64_t> fresh;
    int64_t last = seen_.empty() ? 0 : seen_.back();
    for (const auto& c : o.my_contracts) if (c.id > last) fresh.push_back(c.id);
    for (int64_t id : o.expired_ids) if (id > last) fresh.push_back(id);
    std::sort(fresh.begin(), fresh.end());
    fresh.erase(std::unique(fresh.begin(), fresh.end()), fresh.end());
    seen_.insert(seen_.end(), fresh.begin(), fresh.end());
    for (const auto& [t, p] : prices_) if (t == o.tick) out.prices.push_back(p);
    for (const auto& [t, n] : cancels_)
      if (t == o.tick && n < static_cast<int>(seen_.size())) out.cancel_ids.push_back(seen_[n]);
    for (const auto& [t, ord] : orders_) if (t == o.tick) out.orders.push_back(ord);
  }

 private:
  std::map<int, int64_t> bids_;
  int64_t default_bid_ = 0;
  std::vector<std::pair<int, PriceSet>> prices_;
  std::vector<std::pair<int, Order>> orders_;
  std::vector<std::pair<int, int>> cancels_;
  std::vector<int64_t> seen_;
};

}  // namespace spice::detail
