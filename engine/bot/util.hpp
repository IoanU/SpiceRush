// Small shared helpers for the live bot (engine/bot/**, X2): JSON coercion, clocks, recorder.
// Port of bots/spicebot/{client.py (integer bodies), recorder.py, paths.py}.
#pragma once
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <mutex>
#include <optional>
#include <string>

#include "json.hpp"

namespace spicebot {
using json = nlohmann::json;

// ------------------------------------------------------------------ time
inline double now_ms() {  // wall clock (epoch ms), comparable with the server's endsAtEpochMs
  using namespace std::chrono;
  return duration<double, std::milli>(system_clock::now().time_since_epoch()).count();
}
inline double mono_ms() {
  using namespace std::chrono;
  return duration<double, std::milli>(steady_clock::now().time_since_epoch()).count();
}
void sleep_ms(double ms);

// ------------------------------------------------------------------ JSON reads (lenient)
// Python int(): ints as is, floats truncated toward zero, numeric strings parsed, else dflt.
int64_t as_i64(const json& v, int64_t dflt = 0);
double as_f64(const json& v, double dflt = 0.0);
std::string as_str(const json& v, const std::string& dflt = "");
const json& field(const json& obj, const char* key);  // null json when missing / not an object
int64_t get_i64(const json& obj, const char* key, int64_t dflt = 0);
double get_f64(const json& obj, const char* key, double dflt = 0.0);
std::string get_str(const json& obj, const char* key, const std::string& dflt = "");
bool has(const json& obj, const char* key);  // present and not null

// ------------------------------------------------------------------ JSON writes (strict)
// The server rejects decimals/exponents/strings in numeric fields (400). Every number in a
// request body is turned into a JSON integer (floats truncated, like Python int()); nested
// objects/arrays are coerced recursively; strings and booleans are left alone.
void coerce_ints(json& body);

// HTTP-date ("Thu, 04 Dec 2026 13:20:01 GMT", RFC 7231 IMF-fixdate) -> epoch ms; nullopt if bad.
std::optional<double> parse_http_date(const std::string& s);

// ------------------------------------------------------------------ flight recorder
// Same JSONL records as bots/spicebot/recorder.py (read by bots/arena/analyze.py):
//   {"k":"event","event":name,"data":...,"t":epoch_s}
//   {"k":"action","method":..,"path":..,"body":..,"status":int|null,"resp":..,"t":..}
//   {"k":"note","what":..., <extra fields>, "t":..}
class Recorder {
 public:
  explicit Recorder(const std::string& path = "");  // "" = disabled
  ~Recorder();
  Recorder(const Recorder&) = delete;
  Recorder& operator=(const Recorder&) = delete;
  void event(const std::string& name, const json& data);
  void action(const std::string& method, const std::string& path, const json& body,
              std::optional<int> status, const json& resp);
  void note(const std::string& what, const json& extra = json::object());
  void close();
  bool enabled() const { return fh_ != nullptr; }
  const std::string& path() const { return path_; }

 private:
  void write(json rec);
  std::mutex mu_;
  std::FILE* fh_ = nullptr;
  std::string path_;
};

}  // namespace spicebot
