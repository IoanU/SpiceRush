// Shared C++ contract between the parallel workstreams (team/PLAN.md §4).
// Mirror of bots/sim/api.py. X owns the engine implementation (engine/src/**), MATEI owns the
// policies (engine/policies/**). Convention: *_id fields are MapSpec ids; vectors "by X index"
// follow MapSpec order (map->stores[i].id). Change a signature only after announcing it in
// team/status/<you>.md; additive changes (new fields with defaults) are always allowed.
#pragma once
#include <cstdint>
#include <memory>
#include <string>
#include <utility>
#include <vector>

namespace spice {

// ------------------------------------------------------------------ map + settings
struct ZoneSpec { int id; int population; };
struct StoreSpec { int id; int shelf_capacity; std::vector<int> zones; };  // multi-zone = shared shelf
struct SupplierSpec { int id; int price; int capacity; };
struct MapSpec {
  std::vector<ZoneSpec> zones;
  std::vector<StoreSpec> stores;
  std::vector<SupplierSpec> suppliers;
  uint64_t seed = 0;  // generator seed (0 = real / hand-made map)
};

enum class AuctionStrategy { Sequential, ZoneParallel };

struct GameSettings {  // hidden to players; Monte Carlo samples these (priors)
  int playing_ticks = 50;
  int n_teams = 8;
  int64_t starting_cash = 100000;
  int max_stores_per_team = 2;
  AuctionStrategy auction = AuctionStrategy::Sequential;
  double demand_per_customer = 1.5;
  double elasticity_k = 3.0;
  int cancel_penalty_pct = 20;
  double initial_rating = 3.0;
  double max_contract_fraction = 0.1;
  double fulfillment_target = 0.8, reward_scale = 0.02, penalty_scale = 0.05;
  double rating_delta_scale = 0.05, rating_floor = 0.5, rating_ceiling = 5.0;
  // Auction model (sim only, added by X1): each policy states a cap; the winner pays
  // min(cap, second_cap + bid_increment), or its full cap with probability snipe_prob
  // (last-second sniping collisions). Bids are clamped to [min_bid, max_bid] and to cash.
  int64_t bid_increment = 1;
  double snipe_prob = 0.0;
  int64_t min_bid = 1, max_bid = 1000000;
  // Replay only (X5 parity): SEQUENTIAL auction order as store ids; empty = shuffled like the server.
  std::vector<int> auction_order;
};

// ------------------------------------------------------------------ observations / actions
struct Contract {
  int64_t id; int supplier_id; int store_id; int qty_per_tick; int offered_price; int duration;
  int submitted_tick; int start_tick;  // start_tick = -1 while QUEUED
  bool active;
};

struct StoreObs { int store_id; double rating; int inventory; int shelf_capacity; int price; /*-1 = unset*/ };

struct TickObs {  // what a bot legitimately sees after tick `tick` (never the hidden settings)
  int tick;
  int64_t cash;
  int my_team = -1;                       // index into store_owner / team_* vectors
  int max_contract_duration;
  const MapSpec* map;                     // zones/stores/suppliers (public)
  std::vector<StoreObs> my_stores;
  std::vector<int> store_owner;           // by store index, -1 = unowned (zone-stats)
  std::vector<double> store_rating;       // by store index (zone-stats)
  std::vector<int> supplier_used;         // usedCapacity (ACTIVE only), by supplier index
  std::vector<Contract> my_contracts;     // QUEUED + ACTIVE
  std::vector<int64_t> team_score, team_revenue, team_balance;  // leaderboard by team index
  std::vector<int64_t> expired_ids, cancelled_ids;  // contracts that left QUEUED/ACTIVE this tick
};

struct Order {
  int supplier_id; int store_id; int qty_per_tick; int offered_price; int duration;
  int64_t tie_key = 0;  // replay only (X5): equal-price queue order across teams (real contract id); 0 = submit order
};
struct PriceSet { int store_id; int price; };
struct TickAction {
  std::vector<PriceSet> prices;           // only changes
  std::vector<Order> orders;
  std::vector<int64_t> cancel_ids;
};

struct AuctionObs {
  int round_id; int store_index;
  int64_t high_bid; int leader;           // -1 = none
  int64_t cash; int owned; int rounds_left;
  int my_team = -1; int n_teams = 0;      // indices into closed_winner / leader
  int max_stores_per_team = 2;            // public auctionSettings
  int64_t ends_at_ms = 0, now_ms = 0;     // live: deadline + estimated server time; sim: 0
  std::vector<int> open_rounds;           // ZONE_PARALLEL batch (store indices), empty = sequential
  const MapSpec* map;
  std::vector<int> closed_winner;         // by store index, -2 = not yet auctioned, -1 = unsold
  std::vector<int64_t> closed_price;
  // rival information (X23; empty = unknown): every team's balance (live: leaderboard; sim: exact cash) and
  // teams whose winning bid could not be paid (fallback award to the next bidder); public auction limits
  std::vector<int64_t> team_balance;
  std::vector<char> team_failed;
  int64_t min_bid = 1, max_bid = 0;  // 0 = unknown
};

// One team's decision maker. Policies must be deterministic given (obs, own RNG) and cheap:
// the simulator calls them ~10^8 times per 100k games.
class Policy {
 public:
  virtual ~Policy() = default;
  virtual const char* name() const = 0;
  virtual void reset(uint64_t seed, int team_index) = 0;
  virtual int64_t bid_cap(const AuctionObs& obs) = 0;   // max total price for this store (0 = skip)
  // Live ascending auction: the LAST shot of a round is effectively sealed (no one can answer within the
  // cooldown), so the policy may ask it to reach at least this amount (capped by bid_cap). Called right
  // after bid_cap for the same observation. 0 = plain high + increment / jump.
  virtual int64_t final_floor(const AuctionObs& obs) { (void)obs; return 0; }
  // Optional exact final shot for this round (X23, rival-aware bidding): >= 0 = send min(cap, max(this,
  // visible high + increment)) instead of the jump bid and the floor; -1 (default) = the usual jump / +increment.
  virtual int64_t bid_shot(const AuctionObs& obs, int64_t cap) { (void)obs; (void)cap; return -1; }
  virtual void on_tick(const TickObs& obs, TickAction& out) = 0;
  // Raw numbers the policy computed for the last decision (for GBDT stacking); optional.
  virtual void explain(std::vector<std::pair<std::string, double>>& out) const { (void)out; }
};

// Policies are created only through spice::make_policy(name, params_json) (engine/policies/registry.hpp).

// ------------------------------------------------------------------ results (dataset rows)
struct AuctionRow { int store_index; int winner; int64_t price; int order; };
struct StoreTickRow {
  int tick; int team; int store_index; int price; int customers; int willing; int sold;
  int stock_before; double rating_before, rating_after;
};
struct TeamTickRow { int tick; int team; int64_t cash, score, revenue; };  // after tick (trace only)
struct BidRow { int order; int store_index; int team; int64_t amount; };  // trace only: every bid of a round
                                                                           // (losers at their cap, the winner at its price)
struct GameResult {
  uint64_t game_seed = 0;
  std::vector<int64_t> scores;            // final net worth by team
  std::vector<int> stores_won;            // count by team
  std::vector<int64_t> store_profit;      // realized revenue - goods cost, by store index
  std::vector<AuctionRow> auction;
  std::vector<StoreTickRow> ticks;        // only with trace = true
  std::vector<TeamTickRow> team_ticks;    // only with trace = true: leaderboard after each tick (0 = after auction)
  std::vector<BidRow> bids;               // only with trace = true: the bids of every auction round
};

// Implemented by X in engine/src (signatures fixed):
MapSpec default_map();                                     // server's Default map (YAMLs)
MapSpec generate_map(uint64_t seed, int players, int stores_per_player = 3);  // Las Vegas: always valid; competition day = 20 players x 2
GameSettings sample_settings(uint64_t seed);               // Monte Carlo prior
GameResult run_game(const MapSpec&, const GameSettings&, std::vector<Policy*>& teams,
                    uint64_t seed, bool trace = false);

}  // namespace spice

// C ABI for Python (ctypes) — engine/src/capi.cpp, built as engine/build/spicesim.dll (-static):
//   int spice_run_batch(const char* config_json, const char* out_dir);   // N games -> CSV/bin shards
//   int spice_run_one(const char* config_json, char* result_json, int cap);
