// Bidding branch (MATEI): last-second jump bid (#10) and sniper params from --params (#11).
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include "doctest.h"

#include <set>

#include "runtime.hpp"
#include "sniper.hpp"

using namespace spicebot;

TEST_CASE("shot_amount: jump 0 = old +increment rule; jump = high + J capped by cap; no bid if cap <= high") {
  CHECK(shot_amount(0, 1, 0.02, 0, 100) == next_amount(0, 1, 0.02));
  CHECK(shot_amount(500, 1, 0.02, 0, 10000) == next_amount(500, 1, 0.02));
  CHECK(shot_amount(2, 1, 0.02, 2000, 100000) == 2002);
  CHECK(shot_amount(2, 1, 0.02, 2000, 900) == 900);       // capped by our value, still > high
  CHECK(shot_amount(900, 1, 0.02, 2000, 900) == 0);       // cap not above high: no valid bid
  CHECK(shot_amount(100000, 1, 0.02, 5, 1000000) == next_amount(100000, 1, 0.02));  // jump < increment
}

TEST_CASE("plan_slots: attempts 1 = final snipe, 2 = pre-final + final (default), 5 = bidding war") {
  Target t;
  t.round_id = 1;
  t.ends_at_ms = 10000;
  t.cap = 1000;
  std::vector<Target*> v{&t};
  CHECK(plan_slots(v, 0, 50, 500, 25, 1)[0].first == doctest::Approx(10000 - 50));
  CHECK(plan_slots(v, 0, 50, 500, 25)[0].first == doctest::Approx(10000 - 50 - 525));  // default 2
  CHECK(plan_slots(v, 0, 50, 500, 25, 5)[0].first == doctest::Approx(10000 - 50 - 4 * 525));  // war starts ~2.15 s
  t.attempts = 4;
  CHECK(plan_slots(v, 0, 50, 500, 25, 5)[0].first == doctest::Approx(10000 - 50));  // ... ends on the final word
  t.attempts = 5;
  CHECK(plan_slots(v, 0, 50, 500, 25, 5).empty());
}

TEST_CASE("apply_sniper_params: snipe_* and jump keys from --params, defaults otherwise") {
  SniperConfig d;
  SniperConfig sc;
  apply_sniper_params(sc, R"({"a1_haircut": 0.2})");
  CHECK(sc.min_margin_ms == d.min_margin_ms);
  CHECK(sc.jump_min == 0);
  CHECK_FALSE(sc.jumping());
  apply_sniper_params(sc, R"({"snipe_min_margin_ms": 300, "snipe_max_margin_ms": 600, "snipe_safety_ms": 40,
                              "bid_increment_frac": 0.05, "snipe_jump_min": 1500, "snipe_jump_max": 3000})");
  CHECK(sc.min_margin_ms == 300);
  CHECK(sc.max_margin_ms == 600);
  CHECK(sc.safety_ms == 40);
  CHECK(sc.inc_frac == doctest::Approx(0.05));
  CHECK(sc.jump_min == 1500);
  CHECK(sc.jump_max == 3000);
  CHECK(sc.jumping());
  SniperConfig bad;
  apply_sniper_params(bad, "not json");
  CHECK(bad.min_margin_ms == d.min_margin_ms);
  SniperConfig inv;
  apply_sniper_params(inv, R"({"snipe_jump_min": 2000, "snipe_jump_max": 100})");
  CHECK(inv.jump_max == 2000);  // max >= min
}

TEST_CASE("round_jump: deterministic per (seed, round), inside [jump_min, jump_max], varies across rounds") {
  SniperConfig a, b;
  apply_sniper_params(a, R"({"snipe_jump_min": 1500, "snipe_jump_max": 3000})");
  apply_sniper_params(b, R"({"snipe_jump_min": 1500, "snipe_jump_max": 3000})");
  a.jump_seed = b.jump_seed = 42;
  std::set<int64_t> seen;
  for (int64_t r = 1; r <= 40; ++r) {
    const int64_t j = round_jump(a, r);
    CHECK(j == round_jump(b, r));  // same seed, same round -> same jump (replayable)
    CHECK(j >= 1500);
    CHECK(j <= 3000);
    seen.insert(j);
  }
  CHECK(seen.size() > 30);  // still varies round to round
  b.jump_seed = 43;
  int same = 0;
  for (int64_t r = 1; r <= 40; ++r) same += round_jump(a, r) == round_jump(b, r);
  CHECK(same < 5);  // another seed (team / --seed) -> other jumps
}

TEST_CASE("snipe_attempts from --params; bid models only give the cap (no exact bid any more)") {
  SniperConfig a;
  apply_sniper_params(a, R"({"bid_model": 2, "snipe_attempts": 5, "snipe_jump_min": 1500, "snipe_jump_max": 3000})");
  CHECK(a.attempts == 5);
  CHECK(a.jumping());
  CHECK(shot_amount(3, 1, 0.02, 2000, 80000) == 2003);  // last shot: high + J, far below the 80 000 cap
  CHECK(shot_amount(3, 1, 0.02, 0, 80000) == next_amount(3, 1, 0.02));  // intermediate shot: + increment
  SniperConfig b;
  apply_sniper_params(b, R"({"snipe_attempts": 0})");
  CHECK(b.attempts == 1);  // clamped
  SniperConfig d;
  CHECK(d.attempts == 2);  // default = X's original pre-final + final word
}

TEST_CASE("final floor: the last shot reaches at least the policy's floor (capped), intermediate shots ignore it") {
  CHECK(shot_amount(3, 1, 0.02, 2000, 80000, 40000) == 40000);   // floor above high + J
  CHECK(shot_amount(3, 1, 0.02, 2000, 80000, 1000) == 2003);     // high + J above the floor
  CHECK(shot_amount(3, 1, 0.02, 2000, 30000, 40000) == 30000);   // never above the cap
  CHECK(shot_amount(50000, 1, 0.02, 0, 30000, 40000) == 0);      // cap below the high bid: no bid
}

TEST_CASE("proportional jump: J = max(drawn J, headroom x (cap - high)); param clamped to [0, 1]") {
  SniperConfig c;
  apply_sniper_params(c, R"({"snipe_jump_min": 1500, "snipe_jump_max": 3000, "snipe_jump_headroom": 0.5})");
  CHECK(c.jump_headroom == doctest::Approx(0.5));
  CHECK(final_jump(c, 2000, 1000, 81000) == 40000);       // half of our 80 000 headroom
  CHECK(shot_amount(1000, 1, 0.02, final_jump(c, 2000, 1000, 81000), 81000) == 41000);
  CHECK(final_jump(c, 2000, 79000, 81000) == 2000);       // little headroom left: the drawn J still applies
  CHECK(final_jump(c, 2000, 90000, 81000) == 2000);       // cap below high: no negative headroom
  SniperConfig off;
  CHECK(final_jump(off, 2500, 1000, 81000) == 2500);      // default 0 = old rule
  SniperConfig hi;
  apply_sniper_params(hi, R"({"snipe_jump_headroom": 3})");
  CHECK(hi.jump_headroom == doctest::Approx(1.0));
}

TEST_CASE("X23 shot_amount with a policy shot: replaces the jump, never below high + increment, capped") {
  CHECK(shot_amount(2, 1, 0.02, 2000, 100000, 0, -1) == 2002);  // -1 = the jump as before
  CHECK(shot_amount(2, 1, 0.02, 2000, 100000, 0, 3) == 3);      // nobody can follow: +1
  CHECK(shot_amount(2, 1, 0.02, 2000, 100000, 0, 3301) == 3301);
  CHECK(shot_amount(5000, 1, 0.02, 2000, 100000, 0, 3301) == 5100);  // high moved: at least high + 2 %
  CHECK(shot_amount(2, 1, 0.02, 2000, 900, 0, 3301) == 900);    // capped by our value
}

TEST_CASE("VB-12 apply_sniper_params: probe / quantile lead / clock-mid keys; defaults keep the old timing") {
  SniperConfig d;
  apply_sniper_params(d, R"({"a1_haircut": 0.2})");
  CHECK((!d.probe && d.lead_model == 0 && !d.clock_mid));
  SniperConfig sc;
  apply_sniper_params(sc, R"({"snipe_probe": true, "snipe_probe_max_round": 3, "snipe_probe_max_game": 50, "snipe_lead_model": 1,
                             "snipe_lead_z": 1.64, "snipe_lead_z_mustwin": 3.09, "snipe_lead_min_ms": 80, "snipe_lead_max_ms": 50,
                             "snipe_clock_mid": true, "snipe_clock_mid_max_ms": 90})");
  CHECK((sc.probe && sc.probe_max_round == 3 && sc.probe_max_game == 50 && sc.lead_model == 1 && sc.clock_mid));
  CHECK(sc.lead_z == doctest::Approx(1.64));
  CHECK(sc.lead_max_ms == 80);  // max < min -> raised to min
  CHECK(sc.clock_mid_max_ms == 90);
  CHECK(sc.probe_window_frac == doctest::Approx(0.7));  // default
  SniperConfig w;
  apply_sniper_params(w, R"({"snipe_probe_window_frac": 1.5, "snipe_probe_stop_ms": 2500})");
  CHECK(w.probe_window_frac == 1.0);  // clamped
  CHECK(w.probe_stop_ms == 2500);
}
