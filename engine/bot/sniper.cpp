#include "sniper.hpp"


#include <algorithm>
#include <regex>

namespace spicebot {

namespace {
const std::set<std::string> kDeadCodes = {"ROUND_EXPIRED", "ROUND_CLOSED", "NO_OPEN_ROUND", "WRONG_ROUND",
                                          "STORE_LIMIT_REACHED", "NOT_PARTICIPANT", "WRONG_PHASE",
                                          "INSUFFICIENT_FUNDS", "BID_OUT_OF_RANGE", "OUTSIDE_GAME"};
double r1(double x) { return std::round(x * 10.0) / 10.0; }
}  // namespace

double ClockSync::estimate(double poll_ms, double rtt_ms) const {
  if (lo == -kInf && hi == kInf) return 0.0;
  if (hi == kInf) {  // only round-opening evidence
    double budget = n_open() >= 2 ? (2 * rtt_ms + 20) : (poll_ms + 2 * rtt_ms + 50);
    return lo + budget;
  }
  if (lo == -kInf || hi - lo <= 150 || n_open() < 2) return hi;  // safe: at most (hi - lo) ms early
  return std::min(hi, lo + 2 * rtt_ms + 20);
}

int64_t next_amount(int64_t high, int64_t min_bid, double inc_frac) {
  int64_t inc = std::max<int64_t>(1, static_cast<int64_t>(std::ceil(static_cast<double>(high) * inc_frac)));
  return std::max(min_bid, high + inc);
}

int64_t round_jump(const SniperConfig& c, int64_t round_id) {
  uint64_t z = c.jump_seed ^ (static_cast<uint64_t>(round_id) * 0x9E3779B97F4A7C15ULL);
  z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
  z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
  z ^= z >> 31;
  const int64_t lo = std::max<int64_t>(0, c.jump_min), hi = std::max(lo, c.jump_max);
  return lo + static_cast<int64_t>(z % static_cast<uint64_t>(hi - lo + 1));
}

int64_t final_jump(const SniperConfig& c, int64_t drawn, int64_t high, int64_t cap) {
  const double room = static_cast<double>(std::max<int64_t>(0, cap - high));
  return std::max(drawn, static_cast<int64_t>(c.jump_headroom * room));
}

int64_t shot_amount(int64_t high, int64_t min_bid, double inc_frac, int64_t jump, int64_t cap, int64_t floor,
                    int64_t shot) {
  int64_t a = next_amount(high, min_bid, inc_frac);
  if (shot >= 0) {
    a = std::max(a, shot);  // X23: the policy set the amount from the rivals (no jump, no floor)
  } else {
    if (jump > 0) a = std::max(a, high + jump);
    a = std::max(a, floor);
  }
  a = std::min(a, cap);
  return (a > high && a >= min_bid) ? a : 0;
}

std::vector<std::pair<double, Target*>> plan_slots(const std::vector<Target*>& targets, double offset_ms,
                                                   double margin_ms, double cooldown_ms, double gap_ms,
                                                   int attempts_best) {
  std::map<int64_t, std::vector<Target*>> groups;
  for (Target* t : targets) groups[t->ends_at_ms].push_back(t);
  std::vector<std::pair<double, Target*>> out;
  for (auto& [ends_at, ts] : groups) {
    double deadline_local = static_cast<double>(ends_at) - offset_ms;
    std::stable_sort(ts.begin(), ts.end(), [](Target* a, Target* b) { return a->priority > b->priority; });
    int j = 0;
    for (size_t idx = 0; idx < ts.size(); ++idx) {
      int n = idx == 0 ? attempts_best : 1;
      std::vector<double> slots;
      for (int k = 0; k < n; ++k) slots.push_back(deadline_local - margin_ms - (j + k) * (cooldown_ms + gap_ms));
      j += n;
      std::sort(slots.begin(), slots.end());  // earliest first: attempt 0 uses slots[0]
      if (ts[idx]->attempts < static_cast<int>(slots.size())) out.emplace_back(slots[ts[idx]->attempts], ts[idx]);
    }
  }
  std::stable_sort(out.begin(), out.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
  return out;
}

double next_probe_time(double now, double last_ping, double lo, double hi, double half_rtt, double warm_ms,
                       double min_gap_ms) {
  double earliest = std::max(now, last_ping + min_gap_ms);
  if (!(std::isfinite(lo) && std::isfinite(hi))) return std::max(earliest, last_ping + 370.0);
  if (hi - lo <= 20.0) return std::max(earliest, last_ping + warm_ms);
  double mid = (lo + hi) / 2;
  double k = std::ceil((earliest + half_rtt + mid) / 1000.0);
  return k * 1000.0 - mid - half_rtt;
}

double margin_from_rtts(const std::deque<double>& rtts, double safety_ms, double min_ms, double max_ms) {
  if (rtts.empty()) return max_ms / 2;
  std::vector<double> xs(rtts.begin(), rtts.end());
  std::sort(xs.begin(), xs.end());
  double p90 = xs[std::min(xs.size() - 1, static_cast<size_t>(0.9 * static_cast<double>(xs.size())))];
  return std::min(max_ms, std::max(min_ms, 2 * p90 + safety_ms));
}

std::optional<int64_t> parse_high_bid(const std::string& msg) {
  static const std::regex re(R"(current high bid of (\d+))");
  std::smatch m;
  if (std::regex_search(msg, m, re)) return std::stoll(m[1].str());
  return std::nullopt;
}

std::optional<int> parse_duration_cap(const std::string& msg) {
  static const std::regex re(R"(limit of (\d+) ticks)");
  std::smatch m;
  if (std::regex_search(msg, m, re)) return std::stoi(m[1].str());
  return std::nullopt;
}

// ------------------------------------------------------------------ Sniper
Sniper::Sniper(std::unique_ptr<Transport> t, SniperConfig cfg, OnRecord on_record)
    : http_(std::move(t)), cfg_(cfg), on_record_(std::move(on_record)) {
  if (!on_record_) on_record_ = [](const json&) {};
}

Sniper::~Sniper() { stop(); }

void Sniper::start() {
  if (!th_.joinable()) th_ = std::thread([this] { run(); });
}

void Sniper::stop() {
  stop_ = true;
  {
    std::lock_guard<std::mutex> lk(mu_);
    woken_ = true;
  }
  wake_.notify_all();
  if (th_.joinable()) th_.join();
}

void Sniper::update(int64_t round_id, int64_t ends_at_ms, int64_t high, bool leading, int64_t cap,
                    int64_t min_bid, double priority, int64_t floor, int64_t shot) {
  {
    std::lock_guard<std::mutex> lk(mu_);
    auto& slot = targets_[round_id];
    if (!slot) {
      slot = std::make_unique<Target>();
      slot->round_id = round_id;
      slot->ends_at_ms = ends_at_ms;
      slot->high = high;
      slot->leading = leading;
      if (cfg_.jumping()) slot->jump = round_jump(cfg_, round_id);  // deterministic per (seed, round)
    } else {
      slot->ends_at_ms = ends_at_ms;
      if (high >= slot->high) {  // SSE can be staler than our own responses
        slot->high = high;
        slot->leading = leading;
      }
    }
    slot->cap = cap;
    slot->floor = floor;
    slot->min_bid = min_bid;
    slot->priority = priority;
    slot->shot = shot;
    woken_ = true;
  }
  wake_.notify_all();
}

void Sniper::remove(int64_t round_id) {
  std::lock_guard<std::mutex> lk(mu_);
  targets_.erase(round_id);
}

void Sniper::observe_open(double ends_at_ms, double duration_ms, double recv_local_ms) {
  std::lock_guard<std::mutex> lk(mu_);
  clock_.observe_open(ends_at_ms, duration_ms, recv_local_ms);
}

double Sniper::margin_locked() const {
  return margin_from_rtts(rtts_, cfg_.safety_ms, cfg_.min_margin_ms, cfg_.max_margin_ms);
}

double Sniper::offset_locked() const {
  double rtt = rtts_.empty() ? 50.0 : *std::max_element(rtts_.begin(), rtts_.end());
  return clock_.estimate(cfg_.broadcast_delay_ms, rtt);
}

double Sniper::margin_ms() {
  std::lock_guard<std::mutex> lk(mu_);
  return margin_locked();
}

double Sniper::offset_ms() {
  std::lock_guard<std::mutex> lk(mu_);
  return offset_locked();
}

ClockSync Sniper::clock() {
  std::lock_guard<std::mutex> lk(mu_);
  return clock_;
}

double Sniper::next_ping_at() {
  // The plan is sticky until the next ping: recomputing it after oversleeping its target would
  // push the aim to the next second boundary forever (the probe would never be sent).
  if (ping_plan_ms_ > last_ping_ms_) return ping_plan_ms_;
  double lo, hi, rtt;
  {
    std::lock_guard<std::mutex> lk(mu_);
    lo = clock_.lo;
    hi = clock_.hi;
    if (rtts_.empty()) {
      rtt = 4.0;
    } else {
      std::vector<double> xs(rtts_.begin(), rtts_.end());
      std::sort(xs.begin(), xs.end());
      rtt = xs[xs.size() / 2];
    }
  }
  ping_plan_ms_ = next_probe_time(now_ms(), last_ping_ms_, lo, hi, rtt / 2, cfg_.warm_every_s * 1000);
  return ping_plan_ms_;
}

void Sniper::observe_date(const HttpResponse& r) {
  auto d = parse_http_date(r.header("date"));
  if (!d) return;
  std::lock_guard<std::mutex> lk(mu_);
  clock_.observe_date(*d, r.sent_ms, r.recv_ms);
}

void Sniper::ping() {
  double t0 = mono_ms();
  last_ping_ms_ = now_ms();
  HttpResponse r = http_->send("GET", "/teams/me", nullptr);
  if (r.transport_error()) return;
  double rtt = mono_ms() - t0;
  {
    std::lock_guard<std::mutex> lk(mu_);
    rtts_.push_back(rtt);
    if (rtts_.size() > 30) rtts_.pop_front();
  }
  observe_date(r);
}

void Sniper::fire(int64_t rid, double offset) {
  int64_t round_id, amount, ends_at, jump = 0, floor = 0, shot = -1;
  {
    std::lock_guard<std::mutex> lk(mu_);
    auto it = targets_.find(rid);
    if (it == targets_.end()) return;
    Target& t = *it->second;
    if (t.dead || t.leading) return;
    // the last shot of the round (no further attempt fits before the close) carries the jump, or the
    // policy's rival-aware amount (X23 bid_shot: +1 when nobody can follow, a wallet-guaranteed price, ...)
    const bool last = static_cast<double>(t.ends_at_ms) - offset - now_ms() < cfg_.cooldown_ms;
    const int64_t j = last ? final_jump(cfg_, t.jump, t.high, t.cap) : 0;
    amount = shot_amount(t.high, t.min_bid, cfg_.inc_frac, j, t.cap, last ? t.floor : 0, last ? t.shot : -1);
    if (amount <= 0) return;
    t.attempts += 1;
    if (static_cast<double>(t.ends_at_ms) - offset - now_ms() < cfg_.min_send_before_ms) return;
    round_id = t.round_id;
    ends_at = t.ends_at_ms;
    jump = j;
    floor = last ? t.floor : 0;
    shot = last ? t.shot : -1;
  }
  double sent = now_ms();
  double t0 = mono_ms();
  json rec = {{"round", round_id}, {"amount", amount}, {"sent_ms", r1(sent)},
              {"to_deadline_ms", r1(static_cast<double>(ends_at) - offset - sent)}, {"offset_ms", r1(offset)}};
  if (jump > 0) rec["jump"] = jump;
  if (floor > 0) rec["floor"] = floor;
  if (shot >= 0) rec["shot"] = shot;
  std::string body = json{{"roundId", round_id}, {"amount", amount}}.dump();
  HttpResponse r = http_->send("POST", "/auction/bid", &body);
  if (r.transport_error()) {
    last_attempt_ms_ = now_ms();  // no response: assume it arrived just now
    rec["error"] = r.error;
    on_record_(rec);
    return;
  }
  double recv = now_ms();
  double rtt = mono_ms() - t0;
  last_attempt_ms_ = recv;  // upper bound of the server-side admission time
  observe_date(r);
  json resp = parse_body(r.body);
  std::string code = get_str(resp, "code");
  {
    std::lock_guard<std::mutex> lk(mu_);
    rtts_.push_back(rtt);
    if (rtts_.size() > 30) rtts_.pop_front();
    auto it = targets_.find(round_id);
    Target* t = it == targets_.end() ? nullptr : it->second.get();
    if (r.status == 200) {
      if (t) {
        t->leading = true;
        t->high = amount;
      }
      clock_.observe_accepted(static_cast<double>(ends_at), sent);
    } else if (code == "BID_TOO_LOW") {
      if (t) {
        if (auto h = parse_high_bid(get_str(resp, "error"))) t->high = std::max(t->high, *h);
        t->leading = false;
      }
    } else if (code == "ALREADY_LEADING") {
      if (t) t->leading = true;
    } else if (r.status == 429) {
      const json& ra = field(resp, "retryAfterMs");
      blocked_until_ms_ = recv + (ra.is_number() ? ra.get<double>() : 500.0);
    } else if (kDeadCodes.count(code)) {
      if (t) t->dead = true;
      if (code == "ROUND_EXPIRED") clock_.observe_expired(static_cast<double>(ends_at), recv);
    }
  }
  rec["status"] = r.status;
  rec["code"] = code.empty() ? json(nullptr) : json(code);
  rec["rtt_ms"] = std::round(rtt * 100.0) / 100.0;
  on_record_(rec);
}

void Sniper::run() {
  auto wait_for = [this](double ms) {
    std::unique_lock<std::mutex> lk(mu_);
    wake_.wait_for(lk, std::chrono::microseconds(static_cast<int64_t>(std::max(1.0, ms) * 1000)),
                   [this] { return woken_ || stop_.load(); });
    woken_ = false;
  };
  while (!stop_) {
    double offset, due_at = 0;
    int64_t due_round = -1;
    {
      std::lock_guard<std::mutex> lk(mu_);  // target pointers are only valid under the lock
      std::vector<Target*> live;
      for (auto& [id, t] : targets_)
        if (!t->dead && !t->leading && shot_amount(t->high, t->min_bid, cfg_.inc_frac, 0, t->cap) > 0)
          live.push_back(t.get());
      offset = offset_locked();
      double margin = margin_locked();
      // slot spacing must cover the RTT, since the cooldown counts from response receipt
      double gap = std::max(25.0, (rtts_.empty() ? 50.0 : *std::max_element(rtts_.begin(), rtts_.end())) + 10.0);
      double now = now_ms();
      for (auto& [fire_at, t] : plan_slots(live, offset, margin, cfg_.cooldown_ms, gap, std::max(1, cfg_.attempts))) {
        if (static_cast<double>(t->ends_at_ms) - offset - now < cfg_.min_send_before_ms) {
          t->dead = true;
          continue;
        }
        // the server stamps the cooldown when the request ARRIVES: anywhere up to the moment our
        // response came back -> count from response receipt + 5 ms
        due_at = std::max({fire_at, last_attempt_ms_ + cfg_.cooldown_ms + 5, blocked_until_ms_});
        due_round = t->round_id;
        break;
      }
    }
    double ping_at = next_ping_at();
    if (due_round < 0) {
      double until = ping_at - now_ms();
      if (until <= 20) {  // precise: the probe's send instant is what bisects the offset interval
        if (until > 3) sleep_ms(until - 2);
        while (now_ms() < ping_at) std::this_thread::yield();
        ping();
      } else {
        wait_for(std::min(50.0, until - 15));
      }
      continue;
    }
    double wait = due_at - now_ms();
    if (wait > 30) {  // coarse sleep, but stay responsive to updates
      if (wait > 300 && now_ms() >= ping_at) {  // never ping right before a bid
        ping();
        continue;
      }
      wait_for(std::min({wait - 20, 100.0, std::max(1.0, ping_at - now_ms())}));
      continue;
    }
    // precise final wait: sleep most of it, spin the last ~2 ms (Windows timer granularity)
    if (wait > 3) sleep_ms(wait - 2);
    while (now_ms() < due_at) std::this_thread::yield();
    fire(due_round, offset);
  }
}

}  // namespace spicebot
