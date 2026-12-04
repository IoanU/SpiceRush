#include "http.hpp"

namespace spicebot {

json parse_body(const std::string& raw) {
  if (raw.empty()) return nullptr;
  json j = json::parse(raw, nullptr, false);
  if (j.is_discarded()) return raw;
  return j;
}

double parse_retry_after_s(const HttpResponse& r, const json& body) {
  const json& ms = field(body, "retryAfterMs");
  if (ms.is_number()) return ms.get<double>() / 1000.0;
  std::string ra = r.header("retry-after");
  if (!ra.empty()) {
    try {
      return std::stod(ra);
    } catch (...) {
    }
  }
  return -1.0;
}

ApiError make_api_error(const HttpResponse& r, const json& body) {
  std::string code, msg;
  if (body.is_object()) {
    code = get_str(body, "code");
    msg = has(body, "error") ? get_str(body, "error") : as_str(field(body, "errors"), "");
  } else {
    msg = as_str(body, "");
  }
  return ApiError(r.status, code, msg, parse_retry_after_s(r, body), body);
}

RestClient::RestClient(std::unique_ptr<Transport> t, Recorder* rec, Sleeper sleeper)
    : t_(std::move(t)), rec_(rec), sleep_(std::move(sleeper)) {}

json RestClient::request(const std::string& method, const std::string& path, const json* body,
                         int read_retries) {
  const bool is_read = method == "GET";
  json send_body;
  std::string raw;
  if (body) {
    send_body = *body;
    coerce_ints(send_body);
    raw = send_body.dump();
  }
  for (int attempt = 1;; ++attempt) {
    HttpResponse r = t_->send(method, path, body ? &raw : nullptr);
    if (r.transport_error()) {
      if (rec_) rec_->action(method, path, body ? send_body : json(nullptr), std::nullopt,
                             json{{"transport_error", r.error}});
      if (is_read && attempt <= read_retries) {
        sleep_(200.0 * attempt);
        continue;
      }
      if (is_read) throw std::runtime_error(method + " " + path + ": " + r.error);
      throw UncertainWrite(method + " " + path + ": " + r.error);
    }
    json resp = parse_body(r.body);
    if (rec_ && !is_read) rec_->action(method, path, body ? send_body : json(nullptr), r.status, resp);
    if (r.status < 400) return resp;
    ApiError err = make_api_error(r, resp);
    // generic rate limiting (not the bid cooldown) on reads: wait and retry
    if (r.status == 429 && is_read && attempt <= read_retries) {
      sleep_(err.retry_after_s > 0 ? err.retry_after_s * 1000.0 : 500.0);
      continue;
    }
    throw err;
  }
}

json RestClient::set_display_name(const std::string& name) {
  json b = {{"displayName", name}};
  return request("PUT", "/teams/me", &b);
}

json RestClient::bid(int64_t round_id, int64_t amount) {
  json b = {{"roundId", round_id}, {"amount", amount}};
  return request("POST", "/auction/bid", &b);
}

json RestClient::submit_contract(int64_t supplier_id, int64_t store_id, int64_t qty, int64_t offered_price,
                                 int64_t duration) {
  json b = {{"supplierId", supplier_id}, {"storeId", store_id}, {"quantityPerTick", qty},
            {"offeredPrice", offered_price}, {"durationTicks", duration}};
  return request("POST", "/contracts", &b);
}

json RestClient::cancel_contract(int64_t contract_id) {
  return request("DELETE", "/contracts/" + std::to_string(contract_id));
}

json RestClient::set_price(int64_t store_id, int64_t price) {
  json b = {{"productCategory", "PRODUCE"}, {"qualityTier", "STANDARD"}, {"price", price}};
  return request("PUT", "/stores/" + std::to_string(store_id) + "/pricing", &b);
}

}  // namespace spicebot
