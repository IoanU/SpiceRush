// X2: JSON integer coercion, HTTP-date / message parsing, flight-record format.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include <cstdio>
#include <filesystem>
#include <fstream>

#include "doctest.h"
#include "sniper.hpp"
#include "util.hpp"

using namespace spicebot;

TEST_CASE("request bodies only carry JSON integers") {
  json b = {{"roundId", 7.0}, {"amount", 1234.9}, {"neg", -3.7}, {"s", "PRODUCE"}, {"i", 5},
            {"nested", {{"x", 2.5}}}, {"arr", {1.0, 2.2}}};
  coerce_ints(b);
  CHECK(b["roundId"].is_number_integer());
  CHECK(b["amount"].get<int64_t>() == 1234);  // truncation, like Python int()
  CHECK(b["neg"].get<int64_t>() == -3);
  CHECK(b["s"] == "PRODUCE");
  CHECK(b["nested"]["x"].get<int64_t>() == 2);
  CHECK(b["arr"].dump() == "[1,2]");
  CHECK(b.dump().find('.') == std::string::npos);  // no decimals / exponents on the wire
  json big = {{"amount", 1e6}};
  coerce_ints(big);
  CHECK(big.dump() == R"({"amount":1000000})");
}

TEST_CASE("lenient reads") {
  json d = json::parse(R"({"a":5,"b":5.9,"c":"12","d":null,"e":"x","f":true})");
  CHECK(get_i64(d, "a") == 5);
  CHECK(get_i64(d, "b") == 5);
  CHECK(get_i64(d, "c") == 12);
  CHECK(get_i64(d, "d", -1) == -1);
  CHECK(get_i64(d, "e", -2) == -2);
  CHECK(get_i64(d, "missing", 9) == 9);
  CHECK(get_i64(d, "f") == 1);
  CHECK(get_f64(d, "b") == doctest::Approx(5.9));
  CHECK(get_str(d, "d", "none") == "none");
  CHECK(!has(d, "d"));
  CHECK(has(d, "a"));
  CHECK(get_i64(json::array(), "a", 3) == 3);  // not an object
}

TEST_CASE("HTTP Date header parsing") {
  auto d = parse_http_date("Thu, 01 Jan 1970 00:00:01 GMT");
  REQUIRE(d);
  CHECK(*d == 1000.0);
  auto d2 = parse_http_date("Fri, 04 Dec 2026 13:20:01 GMT");
  REQUIRE(d2);
  CHECK(*d2 == 1796390401000.0);
  CHECK_FALSE(parse_http_date(""));
  CHECK_FALSE(parse_http_date("garbage"));
}

TEST_CASE("server message parsing") {
  CHECK(parse_high_bid("Bid must exceed current high bid of 4321").value() == 4321);
  CHECK_FALSE(parse_high_bid("Insufficient funds"));
  CHECK(parse_duration_cap("Contract duration must not exceed the limit of 5 ticks").value() == 5);
  CHECK_FALSE(parse_duration_cap("durationTicks must be positive"));
}

TEST_CASE("flight recorder writes recorder.py-compatible JSONL") {
  auto dir = std::filesystem::temp_directory_path() / "spicebot_cpp_test_rec";
  std::filesystem::remove_all(dir);
  auto path = (dir / "bot-1-2.jsonl").string();
  {
    Recorder rec(path);
    REQUIRE(rec.enabled());
    rec.event("tick", {{"tick", 3}, {"phase", "PLAYING"}});
    rec.action("POST", "/contracts", {{"supplierId", 1}}, 200, {{"contractId", 9}});
    rec.action("PUT", "/stores/1/pricing", {{"price", 30}}, std::nullopt, {{"transport_error", "x"}});
    rec.note("cap_probe", {{"cap", 5}});
  }
  std::ifstream in(path);
  std::string line;
  std::vector<json> recs;
  while (std::getline(in, line)) recs.push_back(json::parse(line));
  REQUIRE(recs.size() == 4);
  CHECK(recs[0]["k"] == "event");
  CHECK(recs[0]["event"] == "tick");
  CHECK(recs[0]["data"]["tick"] == 3);
  CHECK(recs[0]["t"].is_number());
  CHECK(recs[1]["k"] == "action");
  CHECK(recs[1]["status"] == 200);
  CHECK(recs[1]["resp"]["contractId"] == 9);
  CHECK(recs[2]["status"].is_null());
  CHECK(recs[3]["k"] == "note");
  CHECK(recs[3]["what"] == "cap_probe");
  CHECK(recs[3]["cap"] == 5);
  in.close();
  std::filesystem::remove_all(dir);
}
