// Bot runtime — port of bots/spicebot/bot.py, driving a spice::Policy from the engine registry.
// Lifecycle (docs/GAME_MANUAL.md "Phases"):
//   LOBBY   : GET /teams/me (identify) + open /stream (connected).
//   AUCTION : every `auction` event and every 50 ms -> Policy::bid_cap per open round -> sniper
//             thread (timing, sending). Cash/slot guard: never pursue more rounds than free store
//             slots, never let leading bids exceed the balance (bids do not reserve cash).
//   PLAYING : detected by polling /game/state once no round is open (one tick earlier than tick 1);
//             contract-cap probe (durationTicks 100001 is always rejected before any charge);
//             Policy::on_tick once at PLAYING start (prices before the first delivery) and then
//             once per tick after that tick's `contracts` event (0.4 s fallback timer).
//   FINISHED: final `tick` event -> note "finished" -> exit 0.
// Threads: main (events, REST, policy), SSE reader, sniper. Policy calls happen on main only.
#pragma once
#include <memory>
#include <optional>
#include <string>

#include "http.hpp"
#include "obs.hpp"
#include "sniper.hpp"
#include "sse.hpp"
#include "state.hpp"

namespace spicebot {

struct RuntimeConfig {
  std::string server = "http://127.0.0.1:8080";
  std::string api_key;
  std::string policy = "fixed";
  std::string params = "{}";
  std::string display_name;
  int playing_ticks = -1;             // only if announced by the organizers
  int prior_playing_ticks = 50;       // assumption until the cap probe answers
  double max_contract_fraction = 0.1;
  uint64_t seed = 1;
};

// max(1, min(T, floor(T * fraction))) — the server's contract duration cap
int duration_cap_for(int playing_ticks, double fraction);

struct SniperConfig;
void apply_sniper_params(SniperConfig& sc, const std::string& params_json);  // issue #11

class Runtime {
 public:
  Runtime(RuntimeConfig cfg, Recorder& rec, std::unique_ptr<spice::Policy> policy);
  ~Runtime();
  int run();  // returns the process exit code

  // exposed for tests
  WorldState& state() { return s_; }
  ObsMapper& mapper() { return mapper_; }

 private:
  void full_sync();
  void handle(const SseEvent& ev);
  void on_auction_event(const json& data);
  void feed_sniper();
  void auction_poll();
  void start_playing();
  void probe_contract_cap();
  void run_tick_if_pending();
  void run_tick(int tick);
  void apply_action(const spice::TickAction& a, int tick);
  void finish();
  void note_explain(int tick);
  void refresh_balance();
  void ensure_policy_reset();
  void log_lobby_values();
  size_t lobby_logged_stores_ = 0;
  int max_contract_duration() const;

  RuntimeConfig cfg_;
  Recorder& rec_;
  std::unique_ptr<spice::Policy> policy_;
  RestClient client_;
  WorldState s_;
  ObsMapper mapper_;
  EventQueue queue_;
  std::unique_ptr<SseStream> stream_;
  std::unique_ptr<Sniper> sniper_;
  std::set<int64_t> seen_rounds_;
  bool playing_started_ = false, finished_ = false, fatal_ = false, policy_reset_ = false;
  int last_tick_handled_ = -1;
  std::optional<int> pending_tick_;
  double pending_since_ = 0, no_open_since_ = -1, next_state_poll_ = 0, last_auction_poll_ = 0;
  int cap_ = -1;  // probed contract duration cap
};

}  // namespace spicebot
