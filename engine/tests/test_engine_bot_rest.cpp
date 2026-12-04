// X2: REST retry / 429 / uncertain-write semantics against a scripted fake transport (no network).
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include <deque>

#include "doctest.h"
#include "http.hpp"

using namespace spicebot;

namespace {
struct Call {
  std::string method, path, body;
};
struct Script {
  std::deque<HttpResponse> replies;
  std::vector<Call> calls;
};
class FakeTransport final : public Transport {
 public:
  explicit FakeTransport(Script& s) : s_(s) {}
  HttpResponse send(const std::string& m, const std::string& p, const std::string* b) override {
    s_.calls.push_back({m, p, b ? *b : ""});
    REQUIRE(!s_.replies.empty());
    HttpResponse r = s_.replies.front();
    s_.replies.pop_front();
    return r;
  }

 private:
  Script& s_;
};
HttpResponse ok(const std::string& body, int status = 200) {
  HttpResponse r;
  r.status = status;
  r.body = body;
  return r;
}
HttpResponse net_err() {
  HttpResponse r;
  r.status = 0;
  r.error = "Connection";
  return r;
}
struct Fixture {
  Script s;
  std::vector<double> sleeps;
  RestClient c{std::make_unique<FakeTransport>(s), nullptr, [this](double ms) { sleeps.push_back(ms); }};
};
}  // namespace

TEST_CASE("reads retry transport errors with a growing pause, then give up") {
  Fixture f;
  f.s.replies = {net_err(), net_err(), ok(R"({"phase":"LOBBY"})")};
  CHECK(f.c.state()["phase"] == "LOBBY");
  CHECK(f.s.calls.size() == 3);
  CHECK(f.sleeps == std::vector<double>{200, 400});
  Fixture g;
  g.s.replies = {net_err(), net_err(), net_err(), net_err()};
  CHECK_THROWS_AS(g.c.state(), std::runtime_error);
  CHECK(g.s.calls.size() == 4);  // 1 + 3 retries
}

TEST_CASE("reads honor 429 Retry-After / retryAfterMs") {
  Fixture f;
  HttpResponse lim = ok(R"({"error":"slow down"})", 429);
  lim.headers["retry-after"] = "2";
  f.s.replies = {lim, ok(R"({"code":"X","retryAfterMs":150})", 429), ok("[]")};
  CHECK(f.c.suppliers().is_array());
  CHECK(f.sleeps == std::vector<double>{2000, 150});  // body retryAfterMs wins over the header
}

TEST_CASE("a write that fails in transit is uncertain and never retried") {
  Fixture f;
  f.s.replies = {net_err(), ok("{}")};
  CHECK_THROWS_AS(f.c.submit_contract(1, 2, 3, 4, 5), UncertainWrite);
  CHECK(f.s.calls.size() == 1);
  CHECK(f.sleeps.empty());
}

TEST_CASE("write errors surface as ApiError with code, message and retry-after") {
  Fixture f;
  f.s.replies = {ok(R"({"code":"BID_RATE_LIMITED","error":"Wait before bidding again","retryAfterMs":320})", 429),
                 ok(R"({"code":"BID_TOO_LOW","error":"Bid must exceed current high bid of 77"})", 400)};
  try {
    f.c.bid(3, 50);
    FAIL("expected ApiError");
  } catch (const ApiError& e) {
    CHECK(e.status == 429);
    CHECK(e.code == "BID_RATE_LIMITED");
    CHECK(e.retry_after_s == doctest::Approx(0.32));
  }
  CHECK(f.s.calls.size() == 1);  // a 429'd write is not retried by the client
  try {
    f.c.bid(3, 50);
    FAIL("expected ApiError");
  } catch (const ApiError& e) {
    CHECK(e.status == 400);
    CHECK(e.message == "Bid must exceed current high bid of 77");
  }
}

TEST_CASE("write bodies and paths") {
  Fixture f;
  f.s.replies = {ok("{}"), ok("{}"), ok(""), ok("{}")};
  f.c.bid(12, 345);
  f.c.set_price(4, 31);
  f.c.cancel_contract(99);
  f.c.submit_contract(1, 2, 10, 18, 5);
  REQUIRE(f.s.calls.size() == 4);
  CHECK(f.s.calls[0].method == "POST");
  CHECK(f.s.calls[0].path == "/auction/bid");
  CHECK(json::parse(f.s.calls[0].body) == json{{"roundId", 12}, {"amount", 345}});
  CHECK(f.s.calls[1].method == "PUT");
  CHECK(f.s.calls[1].path == "/stores/4/pricing");
  CHECK(json::parse(f.s.calls[1].body) ==
        json{{"productCategory", "PRODUCE"}, {"qualityTier", "STANDARD"}, {"price", 31}});
  CHECK(f.s.calls[2].method == "DELETE");
  CHECK(f.s.calls[2].path == "/contracts/99");
  CHECK(f.s.calls[2].body.empty());
  json c = json::parse(f.s.calls[3].body);
  CHECK(c["durationTicks"] == 5);
  CHECK(c["quantityPerTick"].is_number_integer());
}

TEST_CASE("non-JSON error bodies and the errors field") {
  Fixture f;
  f.s.replies = {ok("Bad Gateway", 502), ok(R"({"errors":["price must be positive"]})", 400)};
  try {
    f.c.set_price(1, 1);
    FAIL("expected ApiError");
  } catch (const ApiError& e) {
    CHECK(e.status == 502);
    CHECK(e.message == "Bad Gateway");
  }
  try {
    f.c.set_price(1, 1);
    FAIL("expected ApiError");
  } catch (const ApiError& e) {
    CHECK(e.message.find("price must be positive") != std::string::npos);
  }
}
