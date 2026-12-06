// X2: server-clock offset estimation (HTTP Date binary search + round bounds) and sniper timing.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include <cmath>
#include <mutex>

#include "doctest.h"
#include "sniper.hpp"

using namespace spicebot;

TEST_CASE("Date-header binary search converges on the true offset") {
  const double truth = 1234.567;  // server - local, ms
  const double half_rtt = 2.0;
  ClockSync c;
  double now = 1'000'000.0, last = 0;
  for (int i = 0; i < 20; ++i) {
    double send = next_probe_time(now, last, c.lo, c.hi, half_rtt, 2000.0);
    CHECK(send >= now);
    double gen = send + half_rtt;  // the server stamps Date while handling the request
    double date = std::floor((gen + truth) / 1000.0) * 1000.0;
    c.observe_date(date, send, gen + half_rtt);
    CHECK(c.lo <= truth);
    CHECK(c.hi >= truth);
    last = send;
    now = gen + half_rtt;
  }
  CHECK(c.hi - c.lo <= 25.0);
}

TEST_CASE("ClockSync bounds and the conservative estimate") {
  ClockSync c;
  CHECK(c.estimate(250, 10) == 0.0);  // no evidence
  c.observe_open(20'000, 10'000, 9'000);  // round opened at server 10 000, seen at local 9 000
  CHECK(c.lo == 1000);
  // one opening only: lower bound + poll + 2 RTT + 50
  CHECK(c.estimate(250, 10) == doctest::Approx(1000 + 250 + 20 + 50));
  c.observe_open(40'000, 10'000, 29'100);
  CHECK(c.n_open() == 2);
  CHECK(c.lo == 1000);
  CHECK(c.estimate(250, 10) == doctest::Approx(1000 + 20 + 20));
  c.observe_accepted(40'000, 38'900);  // accepted when sent at local 38 900 -> offset < 1 100
  CHECK(c.hi == 1100);
  CHECK(c.estimate(250, 10) == 1100);  // hi - lo <= 150: the always-valid upper bound
  c.observe_expired(50'000, 48'950);   // expired answer at local 48 950 -> offset >= 1 050
  CHECK(c.lo == 1050);
  c.observe_date(0, 0, 0);  // hi would become 1 000 < lo: inconsistent, hi is dropped
  CHECK(c.hi == kInf);
}

TEST_CASE("bid increments, margin, slot planning") {
  CHECK(next_amount(0, 1, 0.02) == 1);
  CHECK(next_amount(100, 1, 0.02) == 102);
  CHECK(next_amount(101, 1, 0.02) == 104);  // ceil(2.02) = 3
  CHECK(next_amount(5, 50, 0.02) == 50);    // minBid
  std::deque<double> rtts;
  CHECK(margin_from_rtts(rtts, 25, 30, 400) == 200);
  for (int i = 0; i < 10; ++i) rtts.push_back(1.0);
  CHECK(margin_from_rtts(rtts, 25, 30, 400) == 30);  // 2*1+25 < 30
  rtts.push_back(100);
  rtts.push_back(100);
  CHECK(margin_from_rtts(rtts, 25, 30, 400) == 225);  // p90 = 100
  for (int i = 0; i < 20; ++i) rtts.push_back(500);
  CHECK(margin_from_rtts(rtts, 25, 30, 400) == 400);

  Target a, b, c;
  a.round_id = 1; a.ends_at_ms = 10'000; a.priority = 5;
  b.round_id = 2; b.ends_at_ms = 10'000; b.priority = 9;
  c.round_id = 3; c.ends_at_ms = 20'000; c.priority = 1;
  auto slots = plan_slots({&a, &b, &c}, 100.0, 50.0, 500.0, 25.0);
  REQUIRE(slots.size() == 3);
  // best round of the 10 000 group (b) gets the last two slots; its first attempt is the earlier one
  CHECK(slots[0].second == &a);
  CHECK(slots[0].first == doctest::Approx(10'000 - 100 - 50 - 2 * 525));
  CHECK(slots[1].second == &b);
  CHECK(slots[1].first == doctest::Approx(10'000 - 100 - 50 - 525));
  CHECK(slots[2].second == &c);
  CHECK(slots[2].first == doctest::Approx(20'000 - 100 - 50 - 525));
  b.attempts = 1;  // pre-final sent: the final word sits margin before the deadline
  slots = plan_slots({&a, &b}, 100.0, 50.0, 500.0, 25.0);
  CHECK(slots.back().second == &b);
  CHECK(slots.back().first == doctest::Approx(10'000 - 100 - 50));
  b.attempts = 2;
  CHECK(plan_slots({&b}, 100.0, 50.0, 500.0).empty());
}

namespace {
// In-process fake server: Date from the real clock (offset 0), bids accepted when above the high.
class FakeServer final : public Transport {
 public:
  HttpResponse send(const std::string& m, const std::string& p, const std::string* body) override {
    std::lock_guard<std::mutex> lk(mu);
    HttpResponse r;
    r.sent_ms = now_ms();
    double t = now_ms();
    time_t secs = static_cast<time_t>(t / 1000.0);
    char buf[64];
    std::strftime(buf, sizeof buf, "%a, %d %b %Y %H:%M:%S GMT", std::gmtime(&secs));
    r.headers["date"] = buf;
    if (m == "POST" && p == "/auction/bid") {
      json b = json::parse(*body);
      bids.push_back({t, b["amount"].get<int64_t>()});
      if (b["amount"].get<int64_t>() > high) {
        high = b["amount"].get<int64_t>();
        r.status = 200;
        r.body = "{}";
      } else {
        r.status = 400;
        r.body = R"({"code":"BID_TOO_LOW","error":"Bid must exceed current high bid of )" + std::to_string(high) + "\"}";
      }
    } else {
      r.status = 200;
      r.body = R"({"teamName":"Team Alpha","balance":100000})";
    }
    r.recv_ms = now_ms();
    return r;
  }
  std::mutex mu;
  int64_t high = 10;
  std::vector<std::pair<double, int64_t>> bids;
};
}  // namespace

TEST_CASE("sniper thread: final bid lands shortly before the deadline, never after") {
  auto srv_owned = std::make_unique<FakeServer>();
  FakeServer* srv = srv_owned.get();
  SniperConfig cfg;
  cfg.cooldown_ms = 200;
  std::vector<json> records;
  std::mutex rec_mu;
  Sniper sn(std::move(srv_owned), cfg, [&](const json& r) {
    std::lock_guard<std::mutex> lk(rec_mu);
    records.push_back(r);
  });
  sn.start();
  sleep_ms(3500);  // Date probes: binary search, one per second boundary (arena settles 6 s)
  ClockSync cs = sn.clock();
  CHECK(cs.lo <= 0.0);
  CHECK(cs.hi >= 0.0);
  CHECK(cs.hi - cs.lo < 300.0);
  double deadline = now_ms() + 1500;
  sn.update(1, static_cast<int64_t>(deadline), 10, false, 1000, 1, 1.0);
  sleep_ms(1800);
  sn.stop();
  std::lock_guard<std::mutex> lk(srv->mu);
  REQUIRE(!srv->bids.empty());
  CHECK(srv->bids.size() <= 2);
  for (auto& [t, amount] : srv->bids) CHECK(t < deadline);
  CHECK(srv->bids.back().first > deadline - 1000);  // sniped, not bid early
  CHECK(srv->bids.front().second == 11);            // high 10 + max(1, ceil(0.2))
  CHECK(records.size() == srv->bids.size());
  CHECK(records[0]["status"] == 200);
}

TEST_CASE("VB-12 quantile lead: log-normal tail + clock term + own overhead, clamped") {
  std::deque<double> few{40, 41};
  CHECK(quantile_lead_ms(few, 2.33, 0, 0, 60, 400) == -1);  // < 3 samples -> caller keeps the old rule
  std::deque<double> same{50, 50, 50, 50};
  CHECK(quantile_lead_ms(same, 2.33, 0, 0, 10, 400) == doctest::Approx(50));      // no spread -> the median
  CHECK(quantile_lead_ms(same, 2.33, 20, 5, 10, 400) == doctest::Approx(75));     // + clock + overhead
  CHECK(quantile_lead_ms(same, 2.33, 0, 0, 60, 400) == 60);                       // floor
  std::deque<double> spread{30, 40, 50, 60, 80};
  const double a = quantile_lead_ms(spread, 1.64, 0, 0, 1, 1000), b = quantile_lead_ms(spread, 3.09, 0, 0, 1, 1000);
  CHECK(a > 50);
  CHECK(b > a);                                                                   // must-win z is later-safe
  CHECK(quantile_lead_ms(spread, 3.09, 0, 0, 1, 100) == 100);                     // ceiling
}

namespace {
// VB-12: a probe connection stuck in a 2 s delay spike
class SlowProbeServer final : public Transport {
 public:
  HttpResponse send(const std::string&, const std::string&, const std::string* body) override {
    {
      std::lock_guard<std::mutex> lk(mu);
      calls.push_back(json::parse(*body));
    }
    sleep_ms(2000);
    HttpResponse r;
    r.status = 400;
    r.body = R"({"code":"VALIDATION_ERROR"})";
    return r;
  }
  std::mutex mu;
  std::vector<json> calls;
};
}  // namespace

TEST_CASE("VB-12 prober thread: a probe stuck 2 s never delays the final shot; probes are amount 0 on unwanted rounds") {
  auto srv_owned = std::make_unique<FakeServer>();
  FakeServer* srv = srv_owned.get();
  auto slow_owned = std::make_unique<SlowProbeServer>();
  SlowProbeServer* slow = slow_owned.get();
  SniperConfig cfg;
  cfg.cooldown_ms = 200;
  cfg.probe = true;
  cfg.probe_block_ms = 0;  // let the probe start as late as possible: the shot thread must not care
  cfg.probe_window_frac = 1.0;
  Sniper sn(std::move(srv_owned), cfg);
  sn.set_probe_transport(std::move(slow_owned));
  sn.start();
  sleep_ms(3500);  // clock warm-up (Date probes on the shot connection)
  double deadline = now_ms() + 1500;
  sn.update(2, static_cast<int64_t>(deadline + 10'000), 0, false, 0, 1, 0.0);  // unwanted round -> probed
  sleep_ms(50);
  sn.update(1, static_cast<int64_t>(deadline), 10, false, 1000, 1, 1.0);       // wanted round
  sleep_ms(1800);
  sn.stop();
  {
    std::lock_guard<std::mutex> lk(slow->mu);
    REQUIRE(slow->calls.size() == 1);
    CHECK(slow->calls[0]["roundId"] == 2);
    CHECK(slow->calls[0]["amount"] == 0);
  }
  std::lock_guard<std::mutex> lk(srv->mu);
  REQUIRE(!srv->bids.empty());
  for (auto& [t, amount] : srv->bids) CHECK(t < deadline);
  CHECK(srv->bids.back().first > deadline - 1000);  // the shot left on time while the probe was still stuck
}

TEST_CASE("VB-12 insurance: with attempts 2 + insure_full the first shot already carries the full amount; no second "
          "shot when nobody outbids it") {
  auto srv_owned = std::make_unique<FakeServer>();
  FakeServer* srv = srv_owned.get();
  SniperConfig cfg;
  cfg.cooldown_ms = 200;
  cfg.attempts = 2;
  cfg.insure_full = true;
  Sniper sn(std::move(srv_owned), cfg);
  sn.start();
  sleep_ms(3500);
  double deadline = now_ms() + 1500;
  sn.update(1, static_cast<int64_t>(deadline), 10, false, 1000, 1, 1.0, /*floor=*/600);
  sleep_ms(1800);
  sn.stop();
  std::lock_guard<std::mutex> lk(srv->mu);
  REQUIRE(srv->bids.size() == 1);                     // insured and still leading -> the final shot is not needed
  CHECK(srv->bids[0].second >= 600);                  // the full final amount (floor), not high + 1
  CHECK(srv->bids[0].first < deadline - cfg.cooldown_ms);  // a whole cooldown before the close
}

TEST_CASE("VB-12 insurance: outbid after the insurance shot -> the final shot still goes out, above the rival, "
          "before the close") {
  auto srv_owned = std::make_unique<FakeServer>();
  FakeServer* srv = srv_owned.get();
  SniperConfig cfg;
  cfg.cooldown_ms = 200;
  cfg.attempts = 2;
  cfg.insure_full = true;
  Sniper sn(std::move(srv_owned), cfg);
  sn.start();
  sleep_ms(3500);
  double deadline = now_ms() + 2500;
  sn.update(1, static_cast<int64_t>(deadline), 10, false, 1000, 1, 1.0, /*floor=*/600);
  // wait for the insurance bid, then a rival outbids it (server high 800) and the SSE tells us
  double t_end = deadline - 100;
  while (now_ms() < t_end) {
    {
      std::lock_guard<std::mutex> lk(srv->mu);
      if (!srv->bids.empty()) break;
    }
    sleep_ms(5);
  }
  {
    std::lock_guard<std::mutex> lk(srv->mu);
    REQUIRE(srv->bids.size() == 1);
    srv->high = 800;
  }
  sn.update(1, static_cast<int64_t>(deadline), 800, false, 1000, 1, 1.0, 600);
  sleep_ms(std::max(0.0, deadline - now_ms()) + 300);
  sn.stop();
  std::lock_guard<std::mutex> lk(srv->mu);
  REQUIRE(srv->bids.size() == 2);
  CHECK(srv->bids[1].second > 800);          // answers the rival
  CHECK(srv->bids[1].first < deadline);      // in time
  CHECK(srv->bids[1].first > srv->bids[0].first + cfg.cooldown_ms);  // after the cooldown of the insurance bid
}

TEST_CASE("VB-12 insurance at the cap (insure_cap_frac 1): the insurance bid is the cap") {
  auto srv_owned = std::make_unique<FakeServer>();
  FakeServer* srv = srv_owned.get();
  SniperConfig cfg;
  cfg.cooldown_ms = 200;
  cfg.attempts = 2;
  cfg.insure_full = true;
  cfg.insure_cap_frac = 1.0;
  Sniper sn(std::move(srv_owned), cfg);
  sn.start();
  sleep_ms(3500);
  double deadline = now_ms() + 2500;
  sn.update(1, static_cast<int64_t>(deadline), 10, false, 1000, 1, 1.0, /*floor=*/600);
  sleep_ms(2800);
  sn.stop();
  std::lock_guard<std::mutex> lk(srv->mu);
  REQUIRE(srv->bids.size() == 1);
  CHECK(srv->bids[0].second == 1000);  // the cap
}
