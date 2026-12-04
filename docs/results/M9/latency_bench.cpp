#include <algorithm>
#include <chrono>
#include <cstdio>
#include <memory>
#include <string>
#include <vector>
#include "registry.hpp"
using namespace spice;
using clk = std::chrono::steady_clock;
struct Timed : Policy {
  std::unique_ptr<Policy> p; std::vector<double>* bid; std::vector<double>* tick;
  const char* name() const override { return p->name(); }
  void reset(uint64_t s, int t) override { p->reset(s, t); }
  int64_t bid_cap(const AuctionObs& o) override { auto t0 = clk::now(); auto r = p->bid_cap(o); bid->push_back(std::chrono::duration<double, std::micro>(clk::now() - t0).count()); return r; }
  void on_tick(const TickObs& o, TickAction& a) override { auto t0 = clk::now(); p->on_tick(o, a); tick->push_back(std::chrono::duration<double, std::micro>(clk::now() - t0).count()); }
};
double med(std::vector<double> v) { if (v.empty()) return 0; std::sort(v.begin(), v.end()); return v[v.size() / 2]; }
double p99(std::vector<double> v) { if (v.empty()) return 0; std::sort(v.begin(), v.end()); return v[v.size() * 99 / 100]; }
int main(int argc, char** argv) {
  const std::vector<std::pair<std::string, std::string>> pols = {
    {"baseline", "{}"},
    {"auction_a1", R"({"a1_haircut":0.193,"a1_wc_cycles":0.477,"s2_min_margin":-0.047,"stock_buffer_frac":0.3,"must_win_cap_frac":0.59,"must_win_rounds_left":6,"reserve_cash":36474,"cash_shrink_qty":true,"s2_frontload":true,"must_win_spread":true})"},
    {"auction_a2", "{}"}, {"auction_a3", "{}"}, {"pricing_p2", "{}"}, {"pricing_p3", "{}"},
    {"baseline", R"({"learn":false})"}};
  MapSpec m = default_map();
  for (auto& [name, params] : pols) {
    std::vector<double> bid, tick;
    for (int g = 0; g < (name == "auction_a2" ? 6 : 30); ++g) {
      GameSettings s; s.playing_ticks = 50; s.n_teams = 8;
      std::vector<std::unique_ptr<Policy>> own; std::vector<Policy*> ps;
      for (int t = 0; t < 8; ++t) { auto w = std::make_unique<Timed>(); w->p = make_policy(name, params); w->bid = &bid; w->tick = &tick; ps.push_back(w.get()); own.push_back(std::move(w)); }
      run_game(m, s, ps, 1000 + g, false);
    }
    std::printf("%-12s %-18s bid med %8.2f p99 %9.2f us | tick med %7.2f p99 %8.2f us\n", name.c_str(), params.size() > 20 ? "tuned" : params.c_str(), med(bid), p99(bid), med(tick), p99(tick));
  }
}
