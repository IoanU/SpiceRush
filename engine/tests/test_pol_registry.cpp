#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include "doctest.h"
#include "registry.hpp"

TEST_CASE("registry builds the placeholder policy") {
  auto p = spice::make_policy("fixed");
  CHECK(std::string(p->name()) == "fixed");
  spice::TickObs obs{};
  obs.my_stores.push_back({1, 3.0, 10, 100, -1});
  spice::TickAction act;
  p->on_tick(obs, act);
  REQUIRE(act.prices.size() == 1);
  CHECK(act.prices[0].price == 30);
}
