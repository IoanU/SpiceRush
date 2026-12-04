// REST client for the Spice Rush server — port of bots/spicebot/client.py.
//
// Rules (docs/GAME_MANUAL.md + README):
//   * auth only via the X-Api-Key header (URL credentials are rejected);
//   * every numeric body field is a JSON integer (coerce_ints);
//   * 429 carries retryAfterMs / Retry-After; a 429'd request was NOT executed -> reads wait and
//     retry, writes surface the ApiError (the caller decides);
//   * a write that fails at the transport level is *uncertain* (it may have been executed):
//     never blindly retried -> UncertainWrite; the caller resyncs from SSE / REST instead.
#pragma once
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>

#include "util.hpp"

namespace spicebot {

struct HttpResponse {
  int status = 0;                                // 0 = transport error (no response)
  std::string body;
  std::map<std::string, std::string> headers;    // lower-case names
  std::string error;                             // transport error text
  double sent_ms = 0, recv_ms = 0;               // local wall clock around the exchange
  bool transport_error() const { return status == 0; }
  std::string header(const std::string& lower_name) const {
    auto it = headers.find(lower_name);
    return it == headers.end() ? std::string() : it->second;
  }
};

// One HTTP connection (keep-alive). Not thread-safe: one per thread (main / sniper / stream).
class Transport {
 public:
  virtual ~Transport() = default;
  // body == nullptr -> no body
  virtual HttpResponse send(const std::string& method, const std::string& path, const std::string* body) = 0;
};

// cpp-httplib implementation (net.cpp). base_url: http://host[:port] (https needs OpenSSL: not built).
// Host header override for every request and the SSE stream ("" = derived from the URL). Used when the bot
// talks to a local TLS tunnel (scripts/tls_tunnel.py) for an https:// competition server: the URL is
// http://127.0.0.1:<port>, but the real server routes by Host. Set once at startup, before any thread.
void set_host_header(const std::string& host);
const std::string& host_header();

std::unique_ptr<Transport> make_http_transport(const std::string& base_url, const std::string& api_key,
                                               double timeout_s = 5.0, double connect_timeout_s = 3.0);

struct ApiError : std::runtime_error {
  int status;
  std::string code;     // server "code" (e.g. BID_TOO_LOW) or ""
  std::string message;  // server "error" (or errors / raw body)
  double retry_after_s; // < 0 = none
  json body;
  ApiError(int st, std::string c, std::string m, double ra, json b)
      : std::runtime_error("HTTP " + std::to_string(st) + " " + c + " " + m),
        status(st), code(std::move(c)), message(std::move(m)), retry_after_s(ra), body(std::move(b)) {}
};

struct UncertainWrite : std::runtime_error {
  using std::runtime_error::runtime_error;
};

json parse_body(const std::string& raw);  // JSON, or the raw text as a JSON string, or null if empty
// retryAfterMs (body, ms) first, then the Retry-After header (seconds); seconds, < 0 = none
double parse_retry_after_s(const HttpResponse& r, const json& body);
ApiError make_api_error(const HttpResponse& r, const json& body);

class RestClient {
 public:
  using Sleeper = std::function<void(double ms)>;
  RestClient(std::unique_ptr<Transport> t, Recorder* rec = nullptr, Sleeper sleeper = sleep_ms);

  // GET: retried on transport errors (0.2 s x attempt) and on 429 (Retry-After), read_retries times.
  // Writes: never retried; transport error -> UncertainWrite; >= 400 -> ApiError.
  json request(const std::string& method, const std::string& path, const json* body = nullptr,
               int read_retries = 3);

  // reads
  json me() { return request("GET", "/teams/me"); }  // also identifies the team
  json state() { return request("GET", "/game/state"); }
  json store(int64_t id) { return request("GET", "/stores/" + std::to_string(id)); }
  json suppliers() { return request("GET", "/suppliers"); }
  json leaderboard() { return request("GET", "/leaderboard"); }
  json game_map() { return request("GET", "/game/map"); }
  // writes
  json set_display_name(const std::string& name);
  json bid(int64_t round_id, int64_t amount);
  json submit_contract(int64_t supplier_id, int64_t store_id, int64_t qty, int64_t offered_price,
                       int64_t duration);
  json cancel_contract(int64_t contract_id);
  json set_price(int64_t store_id, int64_t price);

 private:
  std::unique_ptr<Transport> t_;
  Recorder* rec_;
  Sleeper sleep_;
};

}  // namespace spicebot
