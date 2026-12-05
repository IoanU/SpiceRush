// Spice Rush game engine: auction + PLAYING ticks, a port of the Java server
// (SimulationEngine, ContractService, AuctionService, ContractRefundCalculator, ScoringService).
// X owns this file. Tick order (docs/GAME_MANUAL.md "What the server does each tick"):
//   1 tick++  2 deliver (contracts ACTIVE at tick start, capped by shelf space, overflow lost)
//   3 expire overdue QUEUED, activate QUEUED by offeredPrice desc (whole contract must fit)
//   4 expire ACTIVE at endTick (frees capacity for the next tick)  5 shop  6 re-rate  7 score.
// Bots act between ticks: on_tick(obs of tick t) for t = 0 .. playing_ticks-1; their contracts
// are submitted at tick t (endTick = t + duration), activate at t+1, deliver t+2 .. endTick.
#include <algorithm>
#include <cstdint>
#include <numeric>
#include <random>
#include <stdexcept>
#include <vector>

#include "econ.hpp"
#include "engine_internal.hpp"
#include "spice/api.hpp"

namespace spice {
namespace {

using detail::contract_refund;

enum : uint8_t { kQueued = 0, kActive = 1, kExpired = 2, kCancelled = 3 };
constexpr int kMaxLiveContracts = 256;     // SecurityProperties defaults
constexpr int kMaxTotalContracts = 5000;
constexpr int64_t kMaxPrice = 1000000;

struct CRec {
  int64_t id, price, tie;
  int team, sup, store, qty, dur, submitted, start, end;
  uint8_t status;
};

struct Bid { int team; int64_t cap; uint64_t key; int64_t amount; };

class Game {
 public:
  Game(const MapSpec& m, const GameSettings& g, std::vector<Policy*>& pol, uint64_t seed, bool trace)
      : m_(m), g_(g), pol_(pol), seed_(seed), trace_(trace), rng_(detail::splitmix64(seed ^ 0x5be11ce5ULL)) {
    nt_ = static_cast<int>(pol.size());
    ns_ = static_cast<int>(m.stores.size());
    nsup_ = static_cast<int>(m.suppliers.size());
    if (nt_ == 0) throw std::invalid_argument("run_game: no teams");
    w_.build(m);
    ep_ = detail::EconParams::from(g);
    std::fill(w_.rating.begin(), w_.rating.end(), g.initial_rating);
    int64_t sum = 0;
    min_sup_price_ = 0;
    for (int i = 0; i < nsup_; ++i) {
      sum += m.suppliers[i].price;
      min_sup_price_ = i == 0 ? m.suppliers[i].price : std::min<int64_t>(min_sup_price_, m.suppliers[i].price);
    }
    avg_wholesale_ = nsup_ ? static_cast<double>(sum) / nsup_ : 0.0;
    max_dur_ = detail::max_contract_duration(g.playing_ticks, g.max_contract_fraction);
    cash_.assign(nt_, g.starting_cash);
    team_rev_.assign(nt_, 0);
    owned_count_.assign(nt_, 0);
    team_live_.assign(nt_, 0);
    team_total_.assign(nt_, 0);
    owner_.assign(ns_, -1);
    store_price_.assign(ns_, -1);
    store_profit_.assign(ns_, 0);
    sup_used_.assign(nsup_, 0);
    score_.assign(nt_, 0);
    expired_.assign(nt_, {});
    cancelled_.assign(nt_, {});
    for (int t = 0; t < nt_; ++t) pol_[t]->reset(detail::splitmix64(seed ^ (0x9e3779b97f4a7c15ULL * (t + 1))), t);
  }

  GameResult run() {
    res_.game_seed = seed_;
    auction();
    for (int s = 0; s < ns_; ++s) w_.owned[s] = owner_[s] >= 0;
    obs_.assign(nt_, TickObs{});
    perm_.resize(nt_);
    std::iota(perm_.begin(), perm_.end(), 0);
    score_all(0);
    trace_teams(0);
    decide(0);
    for (int tick = 1; tick <= g_.playing_ticks; ++tick) {
      step(tick);
      if (tick < g_.playing_ticks) decide(tick);
    }
    finish();
    return std::move(res_);
  }

 private:
  // ------------------------------------------------------------------ auction
  void auction() {
    std::vector<std::vector<int>> batches;
    const bool parallel = g_.auction == AuctionStrategy::ZoneParallel;
    if (parallel) {
      batches = detail::zone_parallel_batches(m_);
    } else {
      std::vector<int> order;
      for (int s = 0; s < ns_; ++s)
        if (!m_.stores[s].zones.empty()) order.push_back(s);  // the server auctions zone stores only
      if (g_.auction_order.empty()) {
        std::shuffle(order.begin(), order.end(), rng_);  // server order is a HashSet walk
      } else {  // replay of a recorded game: the server's round order
        std::vector<int> forced;
        for (int id : g_.auction_order)
          for (int s : order)
            if (m_.stores[s].id == id) forced.push_back(s);
        order.swap(forced);
      }
      for (int s : order) batches.push_back({s});
    }
    AuctionObs obs{};
    obs.map = &m_;
    obs.n_teams = nt_;
    obs.max_stores_per_team = g_.max_stores_per_team;
    obs.leader = -1;
    obs.closed_winner.assign(ns_, -2);
    obs.closed_price.assign(ns_, 0);
    obs.team_failed.assign(nt_, 0);
    obs.min_bid = g_.min_bid;
    obs.max_bid = g_.max_bid;
    std::uniform_real_distribution<double> uni(0.0, 1.0);
    int round_id = 0, order = 0, closed = 0, n_rounds = 0;
    for (const auto& b : batches) n_rounds += static_cast<int>(b.size());
    std::vector<std::vector<Bid>> bids;
    std::vector<int> close_order;
    for (const auto& batch : batches) {
      const int nb = static_cast<int>(batch.size());
      obs.open_rounds = parallel ? batch : std::vector<int>{};
      bids.assign(nb, {});
      for (int r = 0; r < nb; ++r) {  // every team states its cap for every open round
        obs.round_id = ++round_id;
        obs.store_index = batch[r];
        obs.high_bid = 0;
        obs.rounds_left = n_rounds - closed - 1;
        obs.team_balance.assign(cash_.begin(), cash_.end());  // public leaderboard balances
        for (int t = 0; t < nt_; ++t) {
          if (owned_count_[t] >= g_.max_stores_per_team) continue;  // STORE_LIMIT_REACHED
          obs.my_team = t;
          obs.cash = cash_[t];
          obs.owned = owned_count_[t];
          int64_t cap = std::min({pol_[t]->bid_cap(obs), cash_[t], g_.max_bid});
          if (cap < g_.min_bid) continue;
          bids[r].push_back({t, cap, rng_(), 0});
        }
        auto& b = bids[r];
        std::sort(b.begin(), b.end(), [](const Bid& x, const Bid& y) {
          return x.cap != y.cap ? x.cap > y.cap : x.key < y.key;  // equal amounts: earlier bid leads
        });
        for (auto& x : b) x.amount = x.cap;  // losers were outbid at (about) their cap
        if (!b.empty()) {
          bool snipe = g_.snipe_prob > 0 && uni(rng_) < g_.snipe_prob;
          if (!snipe) {
            int64_t second = b.size() > 1 ? b[1].cap : g_.min_bid - g_.bid_increment;
            b[0].amount = std::max(g_.min_bid, std::min(b[0].cap, second + g_.bid_increment));
          }
        }
      }
      close_order.resize(nb);
      std::iota(close_order.begin(), close_order.end(), 0);
      if (parallel)  // batch closes by high bid desc, ties by the leading bid's timestamp
        std::stable_sort(close_order.begin(), close_order.end(), [&](int x, int y) {
          int64_t ax = bids[x].empty() ? 0 : bids[x][0].amount, ay = bids[y].empty() ? 0 : bids[y][0].amount;
          if (ax != ay) return ax > ay;
          uint64_t kx = bids[x].empty() ? UINT64_MAX : bids[x][0].key, ky = bids[y].empty() ? UINT64_MAX : bids[y][0].key;
          return kx < ky;
        });
      for (int r : close_order) {
        const int s = batch[r];
        int winner = -1;
        int64_t paid = 0;
        auto& b = bids[r];
        std::stable_sort(b.begin(), b.end(), [](const Bid& x, const Bid& y) { return x.amount > y.amount; });
        for (const auto& x : b) {  // highest first; fallback to the next eligible bidder who can pay
          if (owned_count_[x.team] >= g_.max_stores_per_team || cash_[x.team] < x.amount) {
            obs.team_failed[x.team] = 1;  // top bid that could not be honoured (fallback award)
            continue;
          }
          winner = x.team;
          paid = x.amount;
          break;
        }
        if (winner >= 0) {
          cash_[winner] -= paid;
          owner_[s] = winner;
          ++owned_count_[winner];
        }
        obs.closed_winner[s] = winner;
        obs.closed_price[s] = paid;
        if (trace_)
          for (const auto& x : b) res_.bids.push_back({order, s, x.team, x.team == winner ? paid : x.amount});
        res_.auction.push_back({s, winner, paid, order++});
        ++closed;
      }
    }
  }

  // ------------------------------------------------------------------ one PLAYING tick
  void step(int tick) {
    // 2) deliveries from contracts ACTIVE at the start of the tick
    for (int ci : live_) {
      CRec& c = contracts_[ci];
      if (c.status != kActive) continue;
      const int64_t space = m_.stores[c.store].shelf_capacity - w_.stock[c.store];
      const int64_t d = std::min<int64_t>(c.qty, space);
      if (d > 0) w_.stock[c.store] += d;
    }
    // 3) expire overdue QUEUED, then activate by offeredPrice desc per supplier
    queue_.clear();
    for (int ci : live_) {
      CRec& c = contracts_[ci];
      if (c.status != kQueued) continue;
      if (tick >= c.end) {
        c.status = kExpired;
        on_dead(c);
      } else {
        queue_.push_back(ci);
      }
    }
    if (!queue_.empty()) {
      std::stable_sort(queue_.begin(), queue_.end(), [&](int a, int b) {
        const CRec &x = contracts_[a], &y = contracts_[b];
        if (x.sup != y.sup) return x.sup < y.sup;
        return x.price != y.price ? x.price > y.price : x.tie < y.tie;  // then submit (id) order
      });
      for (int ci : queue_) {
        CRec& c = contracts_[ci];
        if (m_.suppliers[c.sup].capacity - sup_used_[c.sup] >= c.qty) {
          c.status = kActive;
          c.start = tick;
          sup_used_[c.sup] += c.qty;
        }
      }
    }
    // 4) expire ACTIVE at endTick (only those active at the start of the tick)
    for (int ci : live_) {
      CRec& c = contracts_[ci];
      if (c.status == kActive && c.start < tick && tick >= c.end) {
        c.status = kExpired;
        sup_used_[c.sup] -= c.qty;
        on_dead(c);
      }
    }
    compact();
    // 5) shop + 6) re-rate
    for (int s = 0; s < ns_; ++s) w_.price[s] = store_price_[s] < 0 ? 0 : store_price_[s];
    if (trace_) {
      stock_before_ = w_.stock;
      rating_before_ = w_.rating;
    }
    w_.shop(avg_wholesale_, ep_);
    for (int s = 0; s < ns_; ++s) {
      if (!w_.shopped[s]) continue;
      const int64_t rev = w_.revenue[s];
      if (rev > 0) {
        cash_[owner_[s]] += rev;
        team_rev_[owner_[s]] += rev;
        store_profit_[s] += rev;
      }
      if (trace_)
        res_.ticks.push_back({tick, owner_[s], s, static_cast<int>(w_.price[s]), static_cast<int>(w_.cust_total[s]),
                              static_cast<int>(w_.will_total[s]), static_cast<int>(w_.sold_total[s]),
                              static_cast<int>(stock_before_[s]), rating_before_[s], w_.rating[s]});
    }
    // 7) score
    score_all(tick);
    trace_teams(tick);
  }

  void trace_teams(int tick) {
    if (!trace_) return;
    for (int t = 0; t < nt_; ++t) res_.team_ticks.push_back({tick, t, cash_[t], score_[t], team_rev_[t]});
  }

  void on_dead(const CRec& c) {
    --team_live_[c.team];
    expired_[c.team].push_back(c.id);
  }

  void compact() {
    live_.erase(std::remove_if(live_.begin(), live_.end(),
                               [&](int ci) { return contracts_[ci].status >= kExpired; }),
                live_.end());
  }

  int64_t contract_value(const CRec& c, int tick) const {
    return contract_refund(c.price, c.qty, c.dur, c.end, c.start, tick, g_.cancel_penalty_pct);
  }

  void score_all(int tick) {
    for (int t = 0; t < nt_; ++t) score_[t] = cash_[t];
    for (int s = 0; s < ns_; ++s)
      if (owner_[s] >= 0) score_[owner_[s]] += w_.stock[s] * min_sup_price_;
    for (int ci : live_) score_[contracts_[ci].team] += contract_value(contracts_[ci], tick);
  }

  // ------------------------------------------------------------------ bots act after tick `tick`
  void decide(int tick) {
    for (int t = 0; t < nt_; ++t) {
      TickObs& o = obs_[t];
      o.tick = tick;
      o.cash = cash_[t];
      o.my_team = t;
      o.max_contract_duration = max_dur_;
      o.map = &m_;
      o.my_stores.clear();
      o.store_owner = owner_;
      o.store_rating = w_.rating;
      o.supplier_used.resize(nsup_);
      for (int i = 0; i < nsup_; ++i) o.supplier_used[i] = static_cast<int>(sup_used_[i]);
      o.my_contracts.clear();
      o.team_score = score_;
      o.team_revenue = team_rev_;
      o.team_balance = cash_;
      o.expired_ids.swap(expired_[t]);
      expired_[t].clear();
      o.cancelled_ids.swap(cancelled_[t]);
      cancelled_[t].clear();
    }
    for (int s = 0; s < ns_; ++s)
      if (owner_[s] >= 0)
        obs_[owner_[s]].my_stores.push_back({m_.stores[s].id, w_.rating[s], static_cast<int>(w_.stock[s]),
                                             m_.stores[s].shelf_capacity, static_cast<int>(store_price_[s])});
    for (int ci : live_) {
      const CRec& c = contracts_[ci];
      obs_[c.team].my_contracts.push_back({c.id, m_.suppliers[c.sup].id, m_.stores[c.store].id, c.qty,
                                           static_cast<int>(c.price), c.dur, c.submitted, c.start,
                                           c.status == kActive});
    }
    // apply in a random team order: contract ids (queue tie order) carry no seat bias
    std::shuffle(perm_.begin(), perm_.end(), rng_);
    for (int t : perm_) {
      act_.prices.clear();
      act_.orders.clear();
      act_.cancel_ids.clear();
      pol_[t]->on_tick(obs_[t], act_);
      apply(t, tick, act_);
    }
    compact();
  }

  void apply(int t, int tick, const TickAction& a) {
    for (const auto& p : a.prices) {
      int s = store_index(p.store_id);
      if (s < 0 || owner_[s] != t || p.price < 1 || p.price > kMaxPrice) continue;
      store_price_[s] = p.price;
    }
    for (int64_t id : a.cancel_ids) {
      if (id < 1 || id > static_cast<int64_t>(contracts_.size())) continue;
      CRec& c = contracts_[id - 1];
      if (c.team != t || c.status >= kExpired) continue;
      const int64_t refund = contract_value(c, tick);
      cash_[t] += refund;
      store_profit_[c.store] += refund;
      if (c.status == kActive) sup_used_[c.sup] -= c.qty;
      c.status = kCancelled;
      --team_live_[t];
      cancelled_[t].push_back(c.id);
    }
    for (const auto& o : a.orders) {
      int s = store_index(o.store_id), k = supplier_index(o.supplier_id);
      if (s < 0 || k < 0 || owner_[s] != t) continue;
      if (o.qty_per_tick <= 0 || o.offered_price <= 0 || o.duration <= 0) continue;
      if (o.offered_price < m_.suppliers[k].price || o.offered_price > kMaxPrice) continue;
      if (o.qty_per_tick > m_.suppliers[k].capacity || o.duration > max_dur_) continue;
      if (team_total_[t] >= kMaxTotalContracts || team_live_[t] >= kMaxLiveContracts) continue;
      const int64_t cost = static_cast<int64_t>(o.offered_price) * o.qty_per_tick * o.duration;
      if (cash_[t] < cost) continue;
      cash_[t] -= cost;
      store_profit_[s] -= cost;
      ++team_total_[t];
      ++team_live_[t];
      CRec c{static_cast<int64_t>(contracts_.size()) + 1, o.offered_price, o.tie_key, t, k, s, o.qty_per_tick, o.duration,
             tick, -1, tick + o.duration, kQueued};
      live_.push_back(static_cast<int>(contracts_.size()));
      contracts_.push_back(c);
    }
  }

  int store_index(int id) const {
    if (id >= 1 && id <= ns_ && m_.stores[id - 1].id == id) return id - 1;  // fast path: 1-based ids
    for (int s = 0; s < ns_; ++s)
      if (m_.stores[s].id == id) return s;
    return -1;
  }
  int supplier_index(int id) const {
    if (id >= 1 && id <= nsup_ && m_.suppliers[id - 1].id == id) return id - 1;
    for (int k = 0; k < nsup_; ++k)
      if (m_.suppliers[k].id == id) return k;
    return -1;
  }

  void finish() {
    res_.scores = score_;
    res_.stores_won = owned_count_;
    // value added per store: revenue - contracts paid + refunds + final shelf + live contract value,
    // so that score = starting_cash - auction price + sum(store_profit of own stores)
    for (int s = 0; s < ns_; ++s)
      if (owner_[s] >= 0) store_profit_[s] += w_.stock[s] * min_sup_price_;
    for (int ci : live_) store_profit_[contracts_[ci].store] += contract_value(contracts_[ci], g_.playing_ticks);
    res_.store_profit = store_profit_;
  }

  const MapSpec& m_;
  const GameSettings& g_;
  std::vector<Policy*>& pol_;
  uint64_t seed_;
  bool trace_;
  std::mt19937_64 rng_;
  int nt_ = 0, ns_ = 0, nsup_ = 0, max_dur_ = 1;
  double avg_wholesale_ = 0;
  int64_t min_sup_price_ = 0;
  detail::ShopWorld w_;
  detail::EconParams ep_;
  std::vector<int64_t> cash_, team_rev_, store_price_, store_profit_, sup_used_, score_;
  std::vector<int> owned_count_, team_live_, team_total_, owner_, perm_, live_, queue_;
  std::vector<CRec> contracts_;
  std::vector<std::vector<int64_t>> expired_, cancelled_;
  std::vector<TickObs> obs_;
  TickAction act_;
  std::vector<int64_t> stock_before_;
  std::vector<double> rating_before_;
  GameResult res_;
};

}  // namespace

namespace detail {
// GameService.calculateBatches: each store joins the batch of its lowest-id zone (stores in no
// zone are not auctioned, as on the server); singleton
// batches merge into the next batch (or the previous one for the last), repeated until none.
std::vector<std::vector<int>> zone_parallel_batches(const MapSpec& m) {
  std::vector<int> zorder(m.zones.size());
  std::iota(zorder.begin(), zorder.end(), 0);
  std::stable_sort(zorder.begin(), zorder.end(), [&](int a, int b) { return m.zones[a].id < m.zones[b].id; });
  std::vector<uint8_t> assigned(m.stores.size(), 0);
  std::vector<std::vector<int>> batches;
  for (int zi : zorder) {
    std::vector<int> batch;
    for (size_t s = 0; s < m.stores.size(); ++s) {
      const auto& zs = m.stores[s].zones;
      if (!assigned[s] && std::find(zs.begin(), zs.end(), m.zones[zi].id) != zs.end()) {
        assigned[s] = 1;
        batch.push_back(static_cast<int>(s));
      }
    }
    if (!batch.empty()) batches.push_back(std::move(batch));
  }
  bool changed = true;
  while (changed && batches.size() > 1) {
    changed = false;
    for (size_t i = 0; i < batches.size(); ++i) {
      if (batches[i].size() == 1) {
        size_t into = i + 1 < batches.size() ? i + 1 : i - 1;
        batches[into].push_back(batches[i][0]);
        batches.erase(batches.begin() + static_cast<long>(i));
        changed = true;
        break;
      }
    }
  }
  return batches;
}
}  // namespace detail

GameResult run_game(const MapSpec& map, const GameSettings& settings, std::vector<Policy*>& teams,
                    uint64_t seed, bool trace) {
  Game game(map, settings, teams, seed, trace);
  return game.run();
}

}  // namespace spice
