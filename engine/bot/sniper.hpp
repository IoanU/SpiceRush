// Low-latency auction sniper — port of bots/spicebot/sniper.py.
// A dedicated thread with its own warm keep-alive connection. The runtime decides *how much*
// (caps, priorities from Policy::bid_cap); this thread decides *when* and sends.
//
// Rules (GAME_MANUAL "AUCTION"): hard close (deadline never extends), acceptance must land before
// endsAtEpochMs (server clock), cooldown between admitted attempts (rejected ones too) -> 429 with
// retryAfterMs, a bid must exceed the high bid, the leader cannot raise.
//
// Timing per deadline group (rounds sharing a deadline, e.g. a ZONE_PARALLEL batch):
//   local_deadline = endsAt - offset          (offset = server clock - local clock, conservative)
//   slot j         = local_deadline - margin - j*(cooldown + gap)
// Ascending (English) auction (mentors, 2026-12-05): a team may bid many times per lot, >= cooldown apart; the
// high bid is public and the leader cannot raise. The best round of a deadline group gets the last
// `attempts` slots (spaced cooldown + gap, ending margin before the deadline); intermediate shots bid
// high + increment, the LAST shot (no further attempt fits before the close) bids min(cap, high + J).
//   attempts 1  = "final snipe": silent until the final word, bids only if the price still fits the cap
//   attempts 2  = pre-final + final word (X's original sniper, the default)
//   attempts 5  = "bidding war": climbs step by step over the last ~2.5 s
// margin = clamp(2 * p90 RTT + safety, min, max); cooldown counted from response receipt.
#pragma once
#include <atomic>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <functional>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <thread>
#include <utility>
#include <vector>

#include "http.hpp"
#include "util.hpp"

namespace spicebot {

constexpr double kInf = std::numeric_limits<double>::infinity();

// Bounds on offset = server_time - local_time (ms); see sniper.py ClockSync for the evidence model.
struct ClockSync {
  double lo = -kInf, hi = kInf;
  std::set<int64_t> openings;  // distinct opening instants (a parallel batch = 1)

  int n_open() const { return static_cast<int>(openings.size()); }
  void fix() {
    if (lo > hi) hi = kInf;  // inconsistent (clock jump): keep the newest lower bound
  }
  void observe_open(double ends_at_ms, double duration_ms, double recv_local_ms) {
    lo = std::max(lo, ends_at_ms - duration_ms - recv_local_ms);
    openings.insert(static_cast<int64_t>(ends_at_ms));
    fix();
  }
  // HTTP Date (server time truncated to the second) of a response generated in [sent, recv]
  void observe_date(double date_ms, double sent_local_ms, double recv_local_ms) {
    lo = std::max(lo, date_ms - recv_local_ms);
    hi = std::min(hi, date_ms + 1000.0 - sent_local_ms);
    fix();
  }
  void observe_accepted(double ends_at_ms, double sent_local_ms) {
    hi = std::min(hi, ends_at_ms - sent_local_ms);
    fix();
  }
  void observe_expired(double ends_at_ms, double recv_local_ms) {
    lo = std::max(lo, ends_at_ms - recv_local_ms);
    fix();
  }
  double estimate(double poll_ms, double rtt_ms) const;
};

struct Target {
  int64_t round_id = 0;
  int64_t ends_at_ms = 0;  // server clock
  int64_t high = 0;
  bool leading = false;
  int64_t cap = 0;
  int64_t min_bid = 1;
  double priority = 0;
  int attempts = 0;  // attempts sent inside the final window
  bool dead = false;
  int64_t jump = 0;  // last-second jump for this round (drawn once per round; 0 = plain +increment)
  int64_t floor = 0;  // the policy's final-shot floor (Policy::final_floor), capped by cap
  int64_t shot = -1;  // X23: policy-set final amount (rival-aware), -1 = use the jump (+ floor)
  bool mustwin = false;  // VB-12: the policy's floor equals its cap (must-win / never-DNQ round) -> safer lead
  int probes = 0;        // VB-12: probe bids sent in this round
  double live_since = -1;  // VB-12 audit: local ms the target was first live (wanted + biddable)
};

int64_t next_amount(int64_t high, int64_t min_bid, double inc_frac);
// Amount of the next shot (issue #10): max(next_amount, high + jump), capped by cap; 0 = no valid bid
// (the server needs amount > high and >= min_bid). jump 0 -> exactly next_amount (old behaviour).
// shot >= 0 (X23 rival-aware): max(shot, high + increment) instead of the jump and the floor
int64_t shot_amount(int64_t high, int64_t min_bid, double inc_frac, int64_t jump, int64_t cap, int64_t floor = 0,
                    int64_t shot = -1);
// (local fire time, target) for every remaining attempt, earliest first; pure.
std::vector<std::pair<double, Target*>> plan_slots(const std::vector<Target*>& targets, double offset_ms,
                                                   double margin_ms, double cooldown_ms, double gap_ms = 25.0,
                                                   int attempts_best = 2);
double next_probe_time(double now, double last_ping, double lo, double hi, double half_rtt, double warm_ms,
                       double min_gap_ms = 120.0);
// clamp(2 * p90 + safety, min, max); empty -> max/2
double margin_from_rtts(const std::deque<double>& rtts, double safety_ms, double min_ms, double max_ms);
// "Bid must exceed current high bid of 1234" -> 1234
std::optional<int64_t> parse_high_bid(const std::string& msg);
// "Contract duration must not exceed the limit of 5 ticks" -> 5
std::optional<int> parse_duration_cap(const std::string& msg);

struct SniperConfig {
  double inc_frac = 0.02;
  double min_margin_ms = 30, max_margin_ms = 400, safety_ms = 25;
  double min_send_before_ms = 5;  // do not send if the local deadline is closer than this
  double warm_every_s = 2.0;
  double broadcast_delay_ms = 250;  // auctionSettings.pollIntervalMs
  double cooldown_ms = 500;         // auctionSettings.bidCooldownMs
  // final-word jump (issue #10): J ~ U[jump_min, jump_max] per round; the last shot of a round bids
  // min(cap, high + J) so a rival's last-moment +1 cannot overtake us (it has no cooldown slot left)
  int64_t jump_min = 0, jump_max = 0;
  // J is a pure function of (jump_seed, round id): the same seed replays the same jumps, rivals without the seed
  // still cannot predict them (round ids differ every game). The runtime derives it from --seed and the team.
  uint64_t jump_seed = 1;
  // proportional jump (snipe_jump_headroom): J >= jump_headroom x (cap - high), a share of OUR headroom. A rival that
  // learns our past jumps cannot copy it (cap is private); docs/results/jump-rule: 0.5 is the most robust share.
  double jump_headroom = 0;
  int attempts = 2;  // shots per round in the final window (snipe_attempts): 1 final snipe, 5 bidding war
  // VB-12 (docs/proposals/vb12/VB-12.md), all off by default = the old timing:
  //  probe: send invalid bids (amount = current high -> BID_TOO_LOW) early in a round to measure the bid path's latency;
  //         never within cooldown + lead (+ the cooldown the probe itself starts) of the round's final slot
  bool probe = false;
  int probe_max_round = 2, probe_max_game = 40;
  //  probe window (user rule): a probe must be BACK (send + p99 measured round trip) before
  //  round start + probe_window_frac x round length (0.7 -> second 7 of a 10 s round), leaving the rest of the round to
  //  re-check the high and re-arm the final shot; probe_stop_ms = the same limit before the close when the round length
  //  is unknown
  double probe_window_frac = 0.7, probe_stop_ms = 3000;
  //  probes are synchronous on the sniper thread: a probe may only start if a delay spike of
  //  max(probe_block_ms, 4 x p99 RTT) + the cooldown still ends before every wanted final slot. Rounds we do not want
  //  are probed first (free); a wanted round is probed only while fewer than probe_need samples exist.
  double probe_block_ms = 1500;
  //  insure_full: every attempt carries the full final amount (jump / floor / policy shot), not only the last one.
  //  With attempts 2 the first shot is an insurance bid ~cooldown + RTT before the final one; the final shot is only
  //  sent if we were outbid meanwhile, so a late final shot can no longer cost the round on its own.
  bool insure_full = false;
  //  insure_cap_frac: the insurance bid (first attempt) is at least floor + frac x (cap - floor). 1 = our cap: a rival
  //  who beats it is above what we would pay anyway, so no late answer is ever needed (at the price of paying more).
  double insure_cap_frac = 0;
  int probe_need = 8;
  //  lead_model 1 = quantile: lead = exp(mu + z sd) of log(one-way latency = bid RTT / 2) + clock term + p99 of our own
  //  send lag, clamped to [lead_min_ms, lead_max_ms]; z = lead_z, or lead_z_mustwin in must-win rounds. 0 = old rule.
  int lead_model = 0;
  double lead_z = 2.33, lead_z_mustwin = 3.09, lead_min_ms = 60, lead_max_ms = 400;
  //  clock_mid: aim at the midpoint of the server-clock bounds once they are within clock_mid_max_ms (instead of the
  //  conservative upper bound); the lead then adds min(clk / 2, z x clk / sqrt(12)) for the clock error
  bool clock_mid = false;
  double clock_mid_max_ms = 100;
  bool jumping() const { return jump_min > 0 || jump_max > 0; }
};
// VB-12 quantile lead (pure): -1 if fewer than 3 one-way samples
double quantile_lead_ms(const std::deque<double>& one_way_ms, double z, double clock_term_ms, double overhead_ms,
                        double min_ms, double max_ms);
// splitmix64 of (seed, round id) -> J in [jump_min, jump_max]
int64_t round_jump(const SniperConfig& c, int64_t round_id);
// final-shot jump: max(the round's drawn J, jump_headroom x (cap - high)); 0 = no jump
int64_t final_jump(const SniperConfig& c, int64_t drawn, int64_t high, int64_t cap);

class Sniper {
 public:
  using OnRecord = std::function<void(const json&)>;
  Sniper(std::unique_ptr<Transport> t, SniperConfig cfg, OnRecord on_record = nullptr);
  ~Sniper();
  void start();
  void stop();
  // VB-12: probes run on their own thread over this second connection, so they never hold the thread that decides
  // and sends the final shot (without it, no probes are sent)
  void set_probe_transport(std::unique_ptr<Transport> t);

  // runtime side (thread-safe)
  void update(int64_t round_id, int64_t ends_at_ms, int64_t high, bool leading, int64_t cap, int64_t min_bid,
              double priority, int64_t floor = 0, int64_t shot = -1);
  void remove(int64_t round_id);
  void observe_open(double ends_at_ms, double duration_ms, double recv_local_ms);
  double offset_ms();  // current conservative server-clock offset estimate
  double margin_ms();
  ClockSync clock();   // snapshot

 private:
  void run();
  void ping();
  void fire(int64_t round_id, double offset);
  void observe_date(const HttpResponse& r);
  double next_ping_at();
  double offset_locked() const;
  double margin_locked() const;
  double lead_locked(bool mustwin) const;  // VB-12: the margin for a round (old rule when lead_model 0 / few samples)
  void probe(int64_t round_id);             // VB-12

  std::unique_ptr<Transport> http_;
  SniperConfig cfg_;
  OnRecord on_record_;
  std::mutex mu_;
  std::condition_variable wake_;
  bool woken_ = false;
  std::map<int64_t, std::unique_ptr<Target>> targets_;
  ClockSync clock_;
  std::deque<double> rtts_;  // maxlen 30
  std::deque<double> bid_one_way_;  // VB-12: bid-path RTT / 2 (probes and real bids), maxlen 40
  std::deque<double> send_lag_;     // VB-12: actual send instant - planned instant (our own overhead), maxlen 40
  int probes_sent_ = 0;
  double last_loop_ms_ = -1;
  double req_start_ms_ = -1, req_end_ms_ = -1;  // VB-12 audit: the last request (probe or shot) held the thread then  // VB-12 audit: previous scheduler pass (a long gap = the thread was busy sending)
  std::map<int64_t, double> round_len_ms_;  // VB-12: ends_at (server clock) -> round length, from round openings
  double planned_ms_ = 0;  // VB-12: the planned send instant of the shot being fired
  // written by the shot thread and the prober thread (VB-12) -> atomic
  std::atomic<double> last_attempt_ms_{0}, blocked_until_ms_{0};
  double last_ping_ms_ = 0, ping_plan_ms_ = 0;
  std::atomic<bool> stop_{false};
  std::thread th_;
  std::unique_ptr<Transport> probe_http_;
  std::thread probe_th_;
  std::condition_variable probe_cv_;
  int64_t probe_pick_ = -1;     // round chosen by the shot thread's scheduler, taken by the prober
  bool probe_inflight_ = false;
  void probe_loop();
};

}  // namespace spicebot
