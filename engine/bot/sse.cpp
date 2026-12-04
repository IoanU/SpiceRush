#include "sse.hpp"

#include <chrono>

namespace spicebot {

void EventQueue::push(SseEvent e) {
  {
    std::lock_guard<std::mutex> lk(mu_);
    q_.push_back(std::move(e));
  }
  cv_.notify_one();
}

std::optional<SseEvent> EventQueue::pop(double timeout_ms) {
  std::unique_lock<std::mutex> lk(mu_);
  if (!cv_.wait_for(lk, std::chrono::microseconds(static_cast<int64_t>(timeout_ms * 1000)),
                    [&] { return !q_.empty(); }))
    return std::nullopt;
  SseEvent e = std::move(q_.front());
  q_.pop_front();
  return e;
}

size_t EventQueue::size() {
  std::lock_guard<std::mutex> lk(mu_);
  return q_.size();
}

std::optional<std::pair<std::string, std::string>> parse_sse_lines(const std::vector<std::string>& lines) {
  std::string event = "message";
  std::string data;
  bool any_data = false;
  for (const auto& line : lines) {
    if (line.empty() || line[0] == ':') continue;
    auto colon = line.find(':');
    std::string fieldname = line.substr(0, colon);
    std::string value = colon == std::string::npos ? std::string() : line.substr(colon + 1);
    if (!value.empty() && value[0] == ' ') value.erase(0, 1);
    if (fieldname == "event") {
      event = value;
    } else if (fieldname == "data") {
      if (any_data) data.push_back('\n');
      data += value;
      any_data = true;
    }
  }
  if (!any_data && event == "message") return std::nullopt;
  return std::make_pair(event, data);
}

void SseParser::feed(std::string_view chunk, const Sink& sink) {
  buf_.append(chunk.data(), chunk.size());
  size_t start = 0;
  for (;;) {
    size_t nl = buf_.find('\n', start);
    if (nl == std::string::npos) break;
    std::string line = buf_.substr(start, nl - start);
    if (!line.empty() && line.back() == '\r') line.pop_back();
    start = nl + 1;
    if (line.empty()) {
      auto parsed = parse_sse_lines(frame_);
      frame_.clear();
      if (parsed) sink(parsed->first, parsed->second);
    } else {
      frame_.push_back(std::move(line));
    }
  }
  buf_.erase(0, start);
}

json sse_payload(const std::string& data) {
  if (data.empty()) return nullptr;
  json j = json::parse(data, nullptr, false);
  if (j.is_discarded()) return data;
  return j;
}

}  // namespace spicebot
