// The only translation unit that includes cpp-httplib (slow to compile): HTTP transport + SSE stream.
#include <cctype>
#include <cstdio>

#include "httplib.h"
#include "http.hpp"
#include "sse.hpp"

namespace spicebot {
namespace {

void set_timeout(httplib::Client& c, double read_s, double connect_s) {
  auto split = [](double s) { return std::make_pair(static_cast<time_t>(s), static_cast<time_t>((s - static_cast<time_t>(s)) * 1e6)); };
  auto [rs, rus] = split(read_s);
  auto [cs, cus] = split(connect_s);
  c.set_read_timeout(rs, rus);
  c.set_write_timeout(rs, rus);
  c.set_connection_timeout(cs, cus);
}

std::string lower(std::string s) {
  for (auto& ch : s) ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
  return s;
}

std::string& host_header_storage() {
  static std::string h;
  return h;
}

class HttplibTransport final : public Transport {
 public:
  HttplibTransport(const std::string& base, const std::string& key, double timeout_s, double connect_s)
      : cli_(base) {
    cli_.set_keep_alive(true);
    cli_.set_tcp_nodelay(true);
    httplib::Headers h = {{"X-Api-Key", key}, {"Accept", "application/json"}};
    if (!host_header_storage().empty()) h.emplace("Host", host_header_storage());
    cli_.set_default_headers(h);
    set_timeout(cli_, timeout_s, connect_s);
  }

  HttpResponse send(const std::string& method, const std::string& path, const std::string* body) override {
    HttpResponse r;
    r.sent_ms = now_ms();
    httplib::Result res;
    const std::string empty;
    const std::string& b = body ? *body : empty;
    if (method == "GET") res = cli_.Get(path);
    else if (method == "POST") res = cli_.Post(path, b, "application/json");
    else if (method == "PUT") res = cli_.Put(path, b, "application/json");
    else if (method == "DELETE") res = body ? cli_.Delete(path, b, "application/json") : cli_.Delete(path);
    else {
      r.error = "unsupported method " + method;
      return r;
    }
    r.recv_ms = now_ms();
    if (!res) {
      r.status = 0;
      r.error = httplib::to_string(res.error());
      return r;
    }
    r.status = res->status;
    r.body = res->body;
    for (const auto& [k, v] : res->headers) r.headers[lower(k)] = v;
    return r;
  }

 private:
  httplib::Client cli_;
};

}  // namespace

void set_host_header(const std::string& host) { host_header_storage() = host; }
const std::string& host_header() { return host_header_storage(); }

std::unique_ptr<Transport> make_http_transport(const std::string& base_url, const std::string& api_key,
                                               double timeout_s, double connect_timeout_s) {
  return std::make_unique<HttplibTransport>(base_url, api_key, timeout_s, connect_timeout_s);
}

// ------------------------------------------------------------------ SSE stream
struct SseStream::Impl {
  std::mutex mu;
  httplib::Client* cur = nullptr;
};

SseStream::SseStream(std::string base_url, std::string api_key, EventQueue& out)
    : base_(std::move(base_url)), key_(std::move(api_key)), out_(out), impl_(std::make_unique<Impl>()) {}

SseStream::~SseStream() { stop(); }

void SseStream::start() { th_ = std::thread([this] { run(); }); }

void SseStream::stop() {
  stop_ = true;
  {
    std::lock_guard<std::mutex> lk(impl_->mu);
    if (impl_->cur) impl_->cur->stop();
  }
  if (th_.joinable()) th_.join();
}

void SseStream::run() {
  BackoffPolicy backoff;
  int n_connects = 0;
  auto nap = [this](double ms) {
    double until = mono_ms() + ms;
    while (!stop_ && mono_ms() < until) sleep_ms(std::min(50.0, until - mono_ms()));
  };
  while (!stop_) {
    httplib::Client cli(base_);
    cli.set_tcp_nodelay(true);
    set_timeout(cli, 45.0, 5.0);  // read timeout > heartbeat (15 s)
    {
      std::lock_guard<std::mutex> lk(impl_->mu);
      impl_->cur = &cli;
    }
    int status = 0;
    std::string retry_after;
    bool connected = false;
    SseParser parser;
    httplib::Headers hdr = {{"X-Api-Key", key_}, {"Accept", "text/event-stream"}};
    if (!host_header().empty()) hdr.emplace("Host", host_header());
    auto res = cli.Get(
        "/stream", hdr,
        [&](const httplib::Response& r) {
          status = r.status;
          retry_after = r.get_header_value("Retry-After");
          if (status != 200 || stop_) return false;
          connected = true;
          ++n_connects;
          backoff.reset();
          out_.push({"_connected", json{{"n", n_connects}}, now_ms()});
          return true;
        },
        [&](const char* data, size_t len) {
          if (stop_) return false;
          parser.feed(std::string_view(data, len), [&](const std::string& ev, const std::string& d) {
            out_.push({ev, sse_payload(d), now_ms()});
          });
          return !stop_.load();
        });
    {
      std::lock_guard<std::mutex> lk(impl_->mu);
      impl_->cur = nullptr;
    }
    if (stop_) break;
    if (status == 401) {
      out_.push({"_fatal", json{{"error", "401: invalid API key"}}, now_ms()});
      break;
    }
    if (status == 429) {
      double wait_s = 5.0;
      try {
        if (!retry_after.empty()) wait_s = std::stod(retry_after);
      } catch (...) {
      }
      std::fprintf(stderr, "[sse] stream open rate-limited, waiting %.1fs\n", wait_s);
      nap(wait_s * 1000.0);
      continue;
    }
    if (connected && (res || res.error() == httplib::Error::Read)) {
      // server closed the stream (30 min expiry) or the read timed out: reconnect soon
      std::fprintf(stderr, "[sse] stream closed (%s); reconnecting\n",
                   res ? "eof" : httplib::to_string(res.error()).c_str());
      out_.push({"_disconnected", json{{"error", res ? "eof" : httplib::to_string(res.error())}}, now_ms()});
      nap(500);
      continue;
    }
    std::string err = status ? "HTTP " + std::to_string(status) : httplib::to_string(res.error());
    double wait = backoff.next();
    std::fprintf(stderr, "[sse] stream error %s; reconnect in %.1fs\n", err.c_str(), wait / 1000.0);
    out_.push({"_disconnected", json{{"error", err}}, now_ms()});
    nap(wait);
  }
}

}  // namespace spicebot
