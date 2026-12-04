// Resilient SSE consumer for GET /stream — port of bots/spicebot/sse.py.
//  * X-Api-Key header auth; one stream per key (a new open replaces the old one server-side);
//  * streams end after ~30 min, heartbeats every ~15 s (read timeout 45 s);
//  * reconnect budget 12/min -> exponential backoff 0.5 s .. 10 s; 429 -> Retry-After;
//  * every (re)connect yields the synthetic event "_connected" {"n": k} so the runtime does a full
//    REST resync (missed events may have changed the phase); errors yield "_disconnected";
//    a 401 yields "_fatal" and stops the stream.
#pragma once
#include <algorithm>
#include <atomic>
#include <condition_variable>
#include <deque>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <string_view>
#include <thread>
#include <utility>
#include <vector>

#include "util.hpp"

namespace spicebot {

struct SseEvent {
  std::string name;
  json data;
  double recv_ms = 0;  // local wall clock at receipt (before queueing)
};

class EventQueue {
 public:
  void push(SseEvent e);
  std::optional<SseEvent> pop(double timeout_ms);
  size_t size();

 private:
  std::mutex mu_;
  std::condition_variable cv_;
  std::deque<SseEvent> q_;
};

// One SSE frame (lines between blank lines) -> (event, data); nullopt for comments / empty frames.
std::optional<std::pair<std::string, std::string>> parse_sse_lines(const std::vector<std::string>& lines);

// Incremental parser: feed raw chunks (any split, \n or \r\n line ends), get complete frames.
class SseParser {
 public:
  using Sink = std::function<void(const std::string& event, const std::string& data)>;
  void feed(std::string_view chunk, const Sink& sink);
  void reset() { buf_.clear(); frame_.clear(); }

 private:
  std::string buf_;
  std::vector<std::string> frame_;
};

// frame data -> JSON (raw string if not JSON, null if empty)
json sse_payload(const std::string& data);

struct BackoffPolicy {
  double initial_ms = 500, max_ms = 10000;
  double cur_ms = 500;
  void reset() { cur_ms = initial_ms; }
  double next() {  // wait to use now, then grow
    double w = cur_ms;
    cur_ms = std::min(max_ms, cur_ms * 2);
    return w;
  }
};

class SseStream {
 public:
  SseStream(std::string base_url, std::string api_key, EventQueue& out);
  ~SseStream();
  void start();
  void stop();  // closes the socket, joins the thread

 private:
  void run();
  std::string base_, key_;
  EventQueue& out_;
  std::atomic<bool> stop_{false};
  std::thread th_;
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

}  // namespace spicebot
