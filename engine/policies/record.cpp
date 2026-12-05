// "record" policy: wraps another policy and appends every observation it receives and every
// decision it makes to a JSONL file. Used to replay engine games through the Python strategy
// (bots/tests/test_pol_baseline_parity.py) and to debug policies. Params:
//   {"inner": "<policy name>", "inner_params": {...}, "path": "<file.jsonl>"}
// {"type":"map", ...MapSpec} first and again whenever the map changes; then {"type":"auction", obs..., "cap"} and
// {"type":"tick", obs..., "action": {prices, orders, cancel_ids}, "explain": {...}}.
#include <fstream>
#include <memory>
#include <stdexcept>
#include <string>

#include "json.hpp"
#include "record.hpp"
#include "registry.hpp"

namespace spice {
namespace {
using nlohmann::json;

json map_json(const MapSpec& m) {
  json j{{"type", "map"}, {"seed", m.seed}};
  j["zones"] = json::array();
  j["stores"] = json::array();
  j["suppliers"] = json::array();
  for (const auto& z : m.zones) j["zones"].push_back({{"id", z.id}, {"population", z.population}});
  for (const auto& s : m.stores)
    j["stores"].push_back({{"id", s.id}, {"shelf_capacity", s.shelf_capacity}, {"zones", s.zones}});
  for (const auto& k : m.suppliers) j["suppliers"].push_back({{"id", k.id}, {"price", k.price}, {"capacity", k.capacity}});
  return j;
}

class RecordPolicy final : public Policy {
 public:
  explicit RecordPolicy(const std::string& params_json) {
    const auto p = json::parse(params_json.empty() ? "{}" : params_json);
    inner_ = make_policy(p.at("inner").get<std::string>(), p.value("inner_params", json::object()).dump());
    path_ = p.at("path").get<std::string>();
  }
  const char* name() const override { return "record"; }
  void reset(uint64_t seed, int team) override {
    inner_->reset(seed, team);
    out_ = std::make_unique<std::ofstream>(path_, std::ios::trunc);
    if (!*out_) throw std::runtime_error("record: cannot open " + path_);
    map_written_ = false;
  }
  int64_t bid_cap(const AuctionObs& o) override {
    write_map(o.map);
    const int64_t cap = inner_->bid_cap(o);
    json j{{"type", "auction"},      {"round_id", o.round_id},   {"store_index", o.store_index},
           {"high_bid", o.high_bid}, {"leader", o.leader},       {"cash", o.cash},
           {"owned", o.owned},       {"rounds_left", o.rounds_left}, {"my_team", o.my_team},
           {"n_teams", o.n_teams},   {"max_stores_per_team", o.max_stores_per_team},
           {"open_rounds", o.open_rounds}, {"closed_winner", o.closed_winner},
           {"closed_price", o.closed_price}, {"cap", cap}};
    line(j);
    return cap;
  }
  int64_t bid_shot(const AuctionObs& o, int64_t cap) override { return inner_->bid_shot(o, cap); }
  void on_tick(const TickObs& o, TickAction& out) override {
    write_map(o.map);
    const size_t p0 = out.prices.size(), o0 = out.orders.size(), c0 = out.cancel_ids.size();
    inner_->on_tick(o, out);
    json j{{"type", "tick"}, {"tick", o.tick}, {"cash", o.cash}, {"my_team", o.my_team},
           {"max_contract_duration", o.max_contract_duration}, {"store_owner", o.store_owner},
           {"store_rating", o.store_rating}, {"supplier_used", o.supplier_used},
           {"team_score", o.team_score}, {"team_revenue", o.team_revenue}, {"team_balance", o.team_balance},
           {"expired_ids", o.expired_ids}, {"cancelled_ids", o.cancelled_ids}};
    j["my_stores"] = json::array();
    for (const auto& s : o.my_stores)
      j["my_stores"].push_back({{"store_id", s.store_id}, {"rating", s.rating}, {"inventory", s.inventory},
                                {"shelf_capacity", s.shelf_capacity}, {"price", s.price}});
    j["my_contracts"] = json::array();
    for (const auto& c : o.my_contracts)
      j["my_contracts"].push_back({{"id", c.id}, {"supplier_id", c.supplier_id}, {"store_id", c.store_id},
                                   {"qty_per_tick", c.qty_per_tick}, {"offered_price", c.offered_price},
                                   {"duration", c.duration}, {"submitted_tick", c.submitted_tick},
                                   {"start_tick", c.start_tick}, {"active", c.active}});
    json a{{"prices", json::array()}, {"orders", json::array()}, {"cancel_ids", json::array()}};
    for (size_t i = p0; i < out.prices.size(); ++i)
      a["prices"].push_back({{"store_id", out.prices[i].store_id}, {"price", out.prices[i].price}});
    for (size_t i = o0; i < out.orders.size(); ++i) {
      const auto& x = out.orders[i];
      a["orders"].push_back({{"supplier_id", x.supplier_id}, {"store_id", x.store_id}, {"qty_per_tick", x.qty_per_tick},
                             {"offered_price", x.offered_price}, {"duration", x.duration}});
    }
    for (size_t i = c0; i < out.cancel_ids.size(); ++i) a["cancel_ids"].push_back(out.cancel_ids[i]);
    j["action"] = a;
    std::vector<std::pair<std::string, double>> ex;
    inner_->explain(ex);
    json e = json::object();
    for (const auto& [k, v] : ex) e[k] = v;
    j["explain"] = e;
    line(j);
  }
  void explain(std::vector<std::pair<std::string, double>>& out) const override { inner_->explain(out); }

 private:
  // The live runtime fills store -> zone membership in place as auction events arrive, so the
  // map is re-written whenever it changes (replays always see what the policy saw).
  void write_map(const MapSpec* m) {
    if (!m) return;
    json j = map_json(*m);
    std::string sig = j.dump();
    if (map_written_ && sig == last_map_) return;
    line(j);
    last_map_ = std::move(sig);
    map_written_ = true;
  }
  void line(const json& j) {
    if (!out_) throw std::runtime_error("record: reset() was not called");
    *out_ << j.dump() << '\n';
    out_->flush();
  }
  std::unique_ptr<Policy> inner_;
  std::string path_;
  std::unique_ptr<std::ofstream> out_;
  bool map_written_ = false;
  std::string last_map_;
};
}  // namespace

std::unique_ptr<Policy> make_record_policy(const std::string& params_json) {
  return std::make_unique<RecordPolicy>(params_json);
}
}  // namespace spice
