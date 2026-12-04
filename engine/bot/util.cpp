#include "util.hpp"

#include <cmath>
#include <cstring>
#include <filesystem>
#include <thread>

namespace spicebot {

void sleep_ms(double ms) {
  if (ms > 0) std::this_thread::sleep_for(std::chrono::microseconds(static_cast<int64_t>(ms * 1000.0)));
}

int64_t as_i64(const json& v, int64_t dflt) {
  if (v.is_number_integer()) return v.get<int64_t>();
  if (v.is_number_unsigned()) return static_cast<int64_t>(v.get<uint64_t>());
  if (v.is_number_float()) {
    double d = v.get<double>();
    return std::isfinite(d) ? static_cast<int64_t>(d) : dflt;  // trunc toward zero = Python int()
  }
  if (v.is_boolean()) return v.get<bool>() ? 1 : 0;
  if (v.is_string()) {
    try {
      size_t pos = 0;
      const std::string& s = v.get_ref<const std::string&>();
      int64_t x = std::stoll(s, &pos);
      return pos == s.size() ? x : dflt;
    } catch (...) {
      return dflt;
    }
  }
  return dflt;
}

double as_f64(const json& v, double dflt) {
  if (v.is_number()) return v.get<double>();
  if (v.is_string()) {
    try {
      return std::stod(v.get_ref<const std::string&>());
    } catch (...) {
      return dflt;
    }
  }
  return dflt;
}

std::string as_str(const json& v, const std::string& dflt) {
  if (v.is_string()) return v.get<std::string>();
  if (v.is_null()) return dflt;
  return v.dump();
}

const json& field(const json& obj, const char* key) {
  static const json null_json;
  if (!obj.is_object()) return null_json;
  auto it = obj.find(key);
  return it == obj.end() ? null_json : *it;
}
int64_t get_i64(const json& o, const char* k, int64_t d) { return as_i64(field(o, k), d); }
double get_f64(const json& o, const char* k, double d) { return as_f64(field(o, k), d); }
std::string get_str(const json& o, const char* k, const std::string& d) { return as_str(field(o, k), d); }
bool has(const json& o, const char* k) { return !field(o, k).is_null(); }

void coerce_ints(json& body) {
  if (body.is_object() || body.is_array()) {
    for (auto& v : body) coerce_ints(v);
  } else if (body.is_number_float()) {
    body = as_i64(body, 0);
  }
}

namespace {
int64_t days_from_civil(int64_t y, unsigned m, unsigned d) {  // H. Hinnant
  y -= m <= 2;
  const int64_t era = (y >= 0 ? y : y - 399) / 400;
  const unsigned yoe = static_cast<unsigned>(y - era * 400);
  const unsigned doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
  const unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
  return era * 146097 + static_cast<int64_t>(doe) - 719468;
}
}  // namespace

std::optional<double> parse_http_date(const std::string& s) {
  // "Thu, 04 Dec 2026 13:20:01 GMT"
  char wd[8] = {0}, mon[8] = {0}, tz[8] = {0};
  int d = 0, y = 0, hh = 0, mm = 0, ss = 0;
  if (std::sscanf(s.c_str(), "%3s, %d %3s %d %d:%d:%d %3s", wd, &d, mon, &y, &hh, &mm, &ss, tz) != 8)
    return std::nullopt;
  static const char* months[] = {"Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                 "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"};
  int m = 0;
  for (int i = 0; i < 12; ++i)
    if (std::strcmp(mon, months[i]) == 0) m = i + 1;
  if (m == 0 || d < 1 || d > 31 || hh > 23 || mm > 59 || ss > 60) return std::nullopt;
  int64_t days = days_from_civil(y, static_cast<unsigned>(m), static_cast<unsigned>(d));
  return (static_cast<double>(days) * 86400.0 + hh * 3600.0 + mm * 60.0 + ss) * 1000.0;
}

// ------------------------------------------------------------------ Recorder
Recorder::Recorder(const std::string& path) : path_(path) {
  if (path.empty()) return;
  namespace fs = std::filesystem;
  fs::path p = fs::absolute(fs::path(path));
  std::error_code ec;
  fs::create_directories(p.parent_path(), ec);
#if defined(_WIN32)
  std::wstring w = p.wstring();
  if (w.size() > 200 && w.rfind(L"\\\\?\\", 0) != 0) w = L"\\\\?\\" + w;  // long paths (paths.py)
  fh_ = _wfopen(w.c_str(), L"ab");
#else
  fh_ = std::fopen(p.string().c_str(), "ab");
#endif
}

Recorder::~Recorder() { close(); }

void Recorder::write(json rec) {
  if (!fh_) return;
  rec["t"] = std::round(now_ms()) / 1000.0;
  std::string line = rec.dump(-1, ' ', false, json::error_handler_t::replace);
  std::lock_guard<std::mutex> lk(mu_);
  if (!fh_) return;
  line.push_back('\n');
  std::fwrite(line.data(), 1, line.size(), fh_);
  std::fflush(fh_);
}

void Recorder::event(const std::string& name, const json& data) {
  write({{"k", "event"}, {"event", name}, {"data", data}});
}

void Recorder::action(const std::string& method, const std::string& path, const json& body,
                      std::optional<int> status, const json& resp) {
  json r = {{"k", "action"}, {"method", method}, {"path", path}, {"body", body}, {"resp", resp}};
  r["status"] = status ? json(*status) : json(nullptr);
  write(std::move(r));
}

void Recorder::note(const std::string& what, const json& extra) {
  json r = extra.is_object() ? extra : json::object();
  r["k"] = "note";
  r["what"] = what;
  write(std::move(r));
}

void Recorder::close() {
  std::lock_guard<std::mutex> lk(mu_);
  if (fh_) {
    std::fclose(fh_);
    fh_ = nullptr;
  }
}

}  // namespace spicebot
