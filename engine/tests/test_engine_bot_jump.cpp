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

TEST_CASE("plan_slots: one bid per round, in the last slot only (default)") {
  Target t;
  t.round_id = 1;
  t.ends_at_ms = 10000;
  t.cap = 1000;
  std::vector<Target*> v{&t};
  auto two = plan_slots(v, 0, 50, 500, 25, 2);
  auto one = plan_slots(v, 0, 50, 500, 25, 1);
  REQUIRE(two.size() == 1);
  REQUIRE(one.size() == 1);
  CHECK(two[0].first == doctest::Approx(10000 - 50 - 525));  // old: pre-final slot first
  CHECK(one[0].first == doctest::Approx(10000 - 50));        // jump: only the final word
  CHECK(plan_slots(v, 0, 50, 500, 25)[0].first == doctest::Approx(10000 - 50));  // default = 1 shot
  t.attempts = 1;
  CHECK(plan_slots(v, 0, 50, 500, 25).empty());  // no re-bid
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

TEST_CASE("value bid (bid_exact): the policy's amount is sent as is, once; value_bid implies bid_exact") {
  CHECK(shot_amount(2, 1, 0.02, 0, 40000, true) == 40000);
  CHECK(shot_amount(50000, 1, 0.02, 0, 40000, true) == 0);  // someone already bid more: no bid
  SniperConfig sc;
  apply_sniper_params(sc, R"({"value_bid": true, "snipe_min_margin_ms": 1000, "snipe_max_margin_ms": 1000})");
  CHECK(sc.bid_exact);
  CHECK(sc.min_margin_ms == 1000);
  CHECK(sc.max_margin_ms == 1000);
}

TEST_CASE("bid models: the amount is a cap for high + J unless bid_model_exact") {
  SniperConfig a;
  apply_sniper_params(a, R"({"bid_model": 2, "snipe_jump_min": 1500, "snipe_jump_max": 3000})");
  CHECK_FALSE(a.bid_exact);
  CHECK(a.jumping());
  CHECK(shot_amount(3, 1, 0.02, 2000, 80000, a.bid_exact) == 2003);  // pays high + J, not the 80 000 cap
  SniperConfig b;
  apply_sniper_params(b, R"({"bid_model": 2, "bid_model_exact": true})");
  CHECK(b.bid_exact);
}
