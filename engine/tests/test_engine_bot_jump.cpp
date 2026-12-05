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

TEST_CASE("X23 shot_amount with a policy shot: replaces the jump, never below high + increment, capped") {
  CHECK(shot_amount(2, 1, 0.02, 2000, 100000, -1) == 2002);  // -1 = the jump as before
  CHECK(shot_amount(2, 1, 0.02, 2000, 100000, 3) == 3);      // nobody can follow: +1
  CHECK(shot_amount(2, 1, 0.02, 2000, 100000, 3301) == 3301);
  CHECK(shot_amount(5000, 1, 0.02, 2000, 100000, 3301) == 5100);  // high moved: at least high + 2 %
  CHECK(shot_amount(2, 1, 0.02, 2000, 900, 3301) == 900);    // capped by our value
}
