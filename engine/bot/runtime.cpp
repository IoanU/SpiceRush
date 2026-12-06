#include <cstdlib>
#include "runtime.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <ctime>

namespace spicebot {

namespace {
void logf(const char* level, const std::string& msg) {
  std::time_t t = std::time(nullptr);
  char buf[16];
  std::strftime(buf, sizeof buf, "%H:%M:%S", std::localtime(&t));
  std::fprintf(stderr, "%s %s spicebot_cpp: %s\n", buf, level, msg.c_str());
  std::fflush(stderr);
}
void info(const std::string& m) { logf("INFO", m); }
void warn(const std::string& m) { logf("WARNING", m); }
}  // namespace

int duration_cap_for(int playing_ticks, double fraction) {
  int T = std::max(1, playing_ticks);
  return std::max(1, std::min(T, static_cast<int>(std::floor(T * fraction))));
}

Runtime::Runtime(RuntimeConfig cfg, Recorder& rec, std::unique_ptr<spice::Policy> policy)
    : cfg_(std::move(cfg)),
      rec_(rec),
      policy_(std::move(policy)),
      client_(make_http_transport(cfg_.server, cfg_.api_key), &rec) {}

Runtime::~Runtime() {
  if (sniper_) sniper_->stop();
  if (stream_) stream_->stop();
}

int Runtime::max_contract_duration() const {
  if (cap_ > 0) return cap_;
  int T = cfg_.playing_ticks > 0 ? cfg_.playing_ticks : cfg_.prior_playing_ticks;
  return duration_cap_for(T, cfg_.max_contract_fraction);
}

void Runtime::refresh_balance() {
  try {
    s_.balance = get_i64(client_.me(), "balance", s_.balance);
  } catch (const std::exception& e) {
    warn(std::string("balance refresh failed: ") + e.what());
  }
}

void Runtime::ensure_policy_reset() {
  if (policy_reset_ || s_.team_name.empty()) return;
  mapper_.sync(s_);
  policy_->reset(cfg_.seed, mapper_.find_team(s_.team_name));
  policy_reset_ = true;
}

// ------------------------------------------------------------------ sync
void Runtime::full_sync() {
  json me = client_.me();  // also identifies the team
  s_.team_name = get_str(me, "teamName", s_.team_name);
  s_.balance = get_i64(me, "balance", s_.balance);
  s_.apply_game_state(client_.state());
  s_.apply_suppliers(client_.suppliers());
  try {
    s_.apply_map(client_.game_map());
  } catch (const std::exception&) {
  }
  for (int64_t sid : std::vector<int64_t>(s_.store_order)) {
    if (s_.stores[sid].shelf_capacity >= 0) continue;
    try {
      s_.apply_store_detail(client_.store(sid));
    } catch (const std::exception&) {
    }
  }
  rec_.note("sync", {{"phase", s_.phase}, {"tick", s_.tick}, {"balance", s_.balance},
                     {"stores", s_.stores.size()}, {"zones", s_.zones.size()},
                     {"suppliers", s_.suppliers.size()}, {"topology", s_.topology_complete}});
  ensure_policy_reset();
}

// ------------------------------------------------------------------ events
void Runtime::handle(const SseEvent& ev) {
  const std::string& name = ev.name;
  if (name == "_connected") {
    try {
      full_sync();
    } catch (const std::exception& e) {
      warn(std::string("resync failed: ") + e.what());
    }
    if (s_.phase == "PLAYING") start_playing();
    if (s_.phase == "FINISHED" && playing_started_) finish();
    return;
  }
  if (name == "_fatal") {
    warn("fatal stream error: " + get_str(ev.data, "error"));
    fatal_ = true;
    return;
  }
  if (name == "_disconnected" || name == "heartbeat") return;
  s_.apply_event(name, ev.data);
  if (name == "auction") {
    on_auction_event(ev.data);
  } else if (name == "tick") {
    int tick = static_cast<int>(get_i64(ev.data, "tick"));
    std::string phase = get_str(ev.data, "phase");
    if (phase == "FINISHED") {
      finish();
      return;
    }
    if (phase == "PLAYING") {
      start_playing();
      pending_tick_ = tick;
      pending_since_ = mono_ms();
    }
  } else if (name == "contracts") {
    run_tick_if_pending();
  }
}

void Runtime::on_auction_event(const json& data) {
  if (s_.phase == "LOBBY" || s_.phase == "UNKNOWN") {
    s_.phase = "AUCTION";
    refresh_balance();  // starting balance is assigned at auction start
  }
  int64_t rid = get_i64(data, "roundId");
  std::string status = get_str(data, "status");
  if (sniper_ && status == "OPEN" && seen_rounds_.insert(rid).second) {
    double dur_ms = static_cast<double>(get_i64(s_.auction_settings, "roundDurationSeconds", 10)) * 1000.0;
    sniper_->observe_open(static_cast<double>(get_i64(data, "endsAtEpochMs")), dur_ms,
                          s_.last_event_recv_ms > 0 ? s_.last_event_recv_ms : now_ms());
  }
  if (status == "CLOSED") {
    if (sniper_) sniper_->remove(rid);
    try {  // ownership is only authoritative in /game/state (fallback awards!)
      s_.apply_game_state(client_.state());
    } catch (const std::exception& e) {
      warn(std::string("state refresh failed: ") + e.what());
    }
    refresh_balance();
  }
  feed_sniper();
}

// issue #11: the policy params (--params) also carry the live sniper's knobs; absent keys keep the defaults.
void apply_sniper_params(SniperConfig& sc, const std::string& params_json) {
  json p = json::parse(params_json.empty() ? "{}" : params_json, nullptr, false);
  if (!p.is_object()) return;
  auto num = [&](const char* k, double& dst) {
    if (p.contains(k) && p[k].is_number()) dst = p[k].get<double>();
  };
  num("snipe_min_margin_ms", sc.min_margin_ms);
  num("snipe_max_margin_ms", sc.max_margin_ms);
  num("snipe_safety_ms", sc.safety_ms);
  num("bid_increment_frac", sc.inc_frac);
  if (p.contains("snipe_jump_min") && p["snipe_jump_min"].is_number_integer()) sc.jump_min = p["snipe_jump_min"].get<int64_t>();
  if (p.contains("snipe_jump_max") && p["snipe_jump_max"].is_number_integer()) sc.jump_max = p["snipe_jump_max"].get<int64_t>();
  if (sc.jump_max < sc.jump_min) sc.jump_max = sc.jump_min;
  num("snipe_jump_headroom", sc.jump_headroom);
  sc.jump_headroom = std::max(0.0, std::min(1.0, sc.jump_headroom));
  if (p.contains("snipe_attempts") && p["snipe_attempts"].is_number_integer())
    sc.attempts = std::max(1, std::min(20, p["snipe_attempts"].get<int>()));
  // VB-12 (docs/proposals/vb12/VB-12.md): probe bids, quantile lead, must-win z, clock midpoint
  auto flag = [&](const char* k, bool& dst) {
    if (p.contains(k) && p[k].is_boolean()) dst = p[k].get<bool>();
  };
  auto integer = [&](const char* k, int& dst, int lo, int hi) {
    if (p.contains(k) && p[k].is_number_integer()) dst = std::max(lo, std::min(hi, p[k].get<int>()));
  };
  flag("snipe_probe", sc.probe);
  integer("snipe_probe_max_round", sc.probe_max_round, 0, 10);
  integer("snipe_probe_max_game", sc.probe_max_game, 0, 400);
  num("snipe_probe_window_frac", sc.probe_window_frac);
  sc.probe_window_frac = std::max(0.0, std::min(1.0, sc.probe_window_frac));
  num("snipe_probe_stop_ms", sc.probe_stop_ms);
  num("snipe_probe_block_ms", sc.probe_block_ms);
  flag("snipe_insure_full", sc.insure_full);
  num("snipe_insure_cap_frac", sc.insure_cap_frac);
  sc.insure_cap_frac = std::max(0.0, std::min(1.0, sc.insure_cap_frac));
  integer("snipe_probe_need", sc.probe_need, 0, 40);
  integer("snipe_lead_model", sc.lead_model, 0, 1);
  num("snipe_lead_z", sc.lead_z);
  num("snipe_lead_z_mustwin", sc.lead_z_mustwin);
  num("snipe_lead_min_ms", sc.lead_min_ms);
  num("snipe_lead_max_ms", sc.lead_max_ms);
  if (sc.lead_max_ms < sc.lead_min_ms) sc.lead_max_ms = sc.lead_min_ms;
  flag("snipe_clock_mid", sc.clock_mid);
  num("snipe_clock_mid_max_ms", sc.clock_mid_max_ms);
}

// issue #12: value every store as if it were on sale now (before round 1 = all stores unauctioned) and log
// the policy's caps, ranks and explain fields: the store ranking used by select_top_mult, auditable in the
// flight record. Also warms the policy's map index. Logged again only if the store count grows.
void Runtime::log_lobby_values() {
  if (!policy_ || s_.store_order.empty() || lobby_logged_stores_ >= s_.store_order.size()) return;
  const auto now = static_cast<int64_t>(now_ms() + (sniper_ ? sniper_->offset_ms() : 0.0));
  json stores = json::object();
  std::vector<std::pair<int64_t, int64_t>> ranked;  // (cap, store id)
  for (int64_t sid : s_.store_order) {
    const Store& st = s_.stores.at(sid);
    AuctionRound r;
    r.store_name = st.name;
    r.shelf_capacity = st.shelf_capacity;
    spice::AuctionObs o = mapper_.auction_obs(s_, r, now);
    if (o.store_index < 0) continue;
    o.open_rounds.clear();
    // LOBBY reports balance 0 until the auction starts; every team starts with startingBalance
    if (o.cash <= 0) o.cash = get_i64(s_.auction_settings, "startingBalance", 100000);
    int64_t cap = 0;
    json ex = json::object();
    try {
      cap = policy_->bid_cap(o);
      std::vector<std::pair<std::string, double>> e;
      policy_->explain(e);
      for (const auto& [k, v] : e) ex[k] = v;
    } catch (const std::exception& e) {
      ex["error"] = e.what();
    }
    stores[std::to_string(sid)] = {{"name", st.name}, {"cap", cap}, {"shelf", st.shelf_capacity},
                                   {"zones", st.zones.size()}, {"explain", ex}};
    ranked.push_back({cap, sid});
  }
  std::stable_sort(ranked.begin(), ranked.end(), [](const auto& a, const auto& b) { return a.first > b.first; });
  for (size_t i = 0; i < ranked.size(); ++i) stores[std::to_string(ranked[i].second)]["rank"] = static_cast<int>(i) + 1;
  rec_.note("lobby_values", {{"phase", s_.phase}, {"n_stores", s_.store_order.size()}, {"topology", s_.topology_complete},
                             {"n_teams", s_.n_teams}, {"balance", s_.balance},
                             {"cash_assumed", s_.balance > 0 ? s_.balance : get_i64(s_.auction_settings, "startingBalance", 100000)},
                             {"stores", stores}});
  lobby_logged_stores_ = s_.store_order.size();
}

void Runtime::feed_sniper() {
  if (!sniper_ || s_.auctions.empty()) return;
  log_lobby_values();  // no-op once logged for the current store count
  const std::string& me = s_.team_name;
  int64_t min_bid = get_i64(s_.auction_settings, "minBid", 1);
  int64_t committed = 0;
  int n_leading = 0;
  for (const auto& [id, r] : s_.auctions)
    if (r.leader == me) {
      committed += r.high_bid;
      ++n_leading;
    }
  int free_slots = s_.max_stores() - s_.owned_count() - n_leading;
  int64_t spendable = s_.balance - committed;
  int64_t server_now = static_cast<int64_t>(now_ms() + sniper_->offset_ms());
  struct Ranked { int64_t surplus; const AuctionRound* r; int64_t cap; int64_t floor; int64_t shot; };
  std::vector<Ranked> ranked;
  for (const auto& [id, r] : s_.auctions) {
    int64_t cap = 0, floor = 0, shot = -1;
    if (s_.owned_count() < s_.max_stores()) {
      try {
        const spice::AuctionObs ao = mapper_.auction_obs(s_, r, server_now);
        cap = policy_->bid_cap(ao);
        floor = policy_->final_floor(ao);
        const int64_t usable = std::min(cap, spendable + (r.leader == me ? r.high_bid : 0));
        if (usable > 0) shot = policy_->bid_shot(ao, usable);  // X23 rival-aware amount; -1 = the usual jump
      } catch (const std::exception& e) {
        warn(std::string("bid_cap failed: ") + e.what());
      }
    }
    cap = std::min(cap, spendable + (r.leader == me ? r.high_bid : 0));
    ranked.push_back({cap - r.high_bid, &r, std::max<int64_t>(0, cap), std::max<int64_t>(0, std::min(floor, cap)), shot});
  }
  std::stable_sort(ranked.begin(), ranked.end(), [](const Ranked& a, const Ranked& b) { return a.surplus > b.surplus; });
  int pursued = 0;
  for (auto& x : ranked) {
    bool mine = x.r->leader == me;
    int64_t cap = x.cap;
    if (!mine) {
      if (pursued >= std::max(0, free_slots)) cap = 0;
      else ++pursued;
    }
    sniper_->update(x.r->round_id, x.r->ends_at_ms, x.r->high_bid, mine, cap, min_bid,
                    static_cast<double>(x.surplus), cap > 0 ? x.floor : 0, x.shot);
  }
}

void Runtime::auction_poll() {
  if (playing_started_) return;
  if (s_.phase == "PLAYING") {  // set by a state sync or an event that did not start play itself: start now
    if (std::getenv("SPICE_DEBUG_PLAYING")) info("dbg auction_poll saw phase=PLAYING, starting");
    start_playing();
    return;
  }
  if (s_.phase != "AUCTION") {
    if (std::getenv("SPICE_DEBUG_PLAYING")) {
      static std::string last;
      if (last != s_.phase) info("dbg auction_poll idle: phase=" + s_.phase);
      last = s_.phase;
    }
    return;
  }
  // The server sends no event when the LAST round closes (it switches to PLAYING; the first "tick" event comes one
  // tick later), so that round stays in s_.auctions: treat rounds past their end (server time) as closed too.
  // Practice game 2026-12-06: our first contracts went out 1.8 s after PLAYING (tick 1), the other teams' after 50 ms,
  // and the cheapest supplier was already full (our orders queued for 8 ticks).
  const double server_now = now_ms() + (sniper_ ? sniper_->offset_ms() : 0.0);
  bool all_expired = !s_.auctions.empty();
  for (const auto& [id, r] : s_.auctions)
    if (r.ends_at_ms <= 0 || static_cast<double>(r.ends_at_ms) > server_now - 30) all_expired = false;
  if (std::getenv("SPICE_DEBUG_PLAYING") && !s_.auctions.empty()) {
    static int dbg = 0;
    bool near_end = false;
    for (const auto& [id, r] : s_.auctions) near_end = near_end || static_cast<double>(r.ends_at_ms) - server_now < 400;
    if (near_end || dbg++ % 20 == 0)
      for (const auto& [id, r] : s_.auctions)
        info("dbg auction " + std::to_string(id) + " ends_at " + std::to_string(r.ends_at_ms) + " server_now " +
             std::to_string(static_cast<int64_t>(server_now)) + " all_expired " + std::to_string(all_expired));
  }
  if (!s_.auctions.empty() && !all_expired) {
    no_open_since_ = -1;
    feed_sniper();  // balance/ownership/caps change; the sniper thread does the timing
    return;
  }
  // no open (or only expired) round: the auction may have just ended -> detect PLAYING before tick 1
  double now = mono_ms();
  if (no_open_since_ < 0) no_open_since_ = now;
  if (now - no_open_since_ > 60 && now >= next_state_poll_) {
    next_state_poll_ = now + 100;
    const double t_call = mono_ms();
    try {
      json gs = client_.state();
      if (std::getenv("SPICE_DEBUG_PLAYING"))
        info("dbg state poll phase=" + get_str(gs, "phase") + " took_ms=" + std::to_string(static_cast<int>(mono_ms() - t_call)));
      if (get_str(gs, "phase") == "PLAYING") start_playing();
    } catch (const std::exception& e) {
      if (std::getenv("SPICE_DEBUG_PLAYING"))
        info(std::string("dbg state poll FAILED after ") + std::to_string(static_cast<int>(mono_ms() - t_call)) + " ms: " + e.what());
    }
  }
}

// ------------------------------------------------------------------ PLAYING
void Runtime::start_playing() {
  if (playing_started_) return;
  playing_started_ = true;
  s_.phase = "PLAYING";
  if (std::getenv("SPICE_DEBUG_PLAYING")) info("dbg start_playing tick=" + std::to_string(s_.tick) + " t=" + std::to_string(static_cast<int64_t>(now_ms())));
  // breadcrumbs: the tick-1 crash happens somewhere in here (records are flushed per line)
  rec_.note("stage", {{"s", "playing:stop_sniper"}});
  if (sniper_) {
    sniper_->stop();
    sniper_.reset();
  }
  try {
    rec_.note("stage", {{"s", "playing:state"}});
    s_.apply_game_state(client_.state());
    // suppliers: fetched by run_tick below (one call fewer before the first orders)
    rec_.note("stage", {{"s", "playing:me"}});
    s_.balance = get_i64(client_.me(), "balance", s_.balance);
    rec_.note("stage", {{"s", "playing:probe"}});
  } catch (const std::exception& e) {
    warn(std::string("sync at PLAYING start failed: ") + e.what());
  }
  probe_contract_cap();
  rec_.note("playing_start", {{"tick", s_.tick}, {"balance", s_.balance},
                              {"settings", {{"policy", cfg_.policy}, {"max_contract_duration", max_contract_duration()},
                                            {"playing_ticks", cfg_.playing_ticks > 0 ? json(cfg_.playing_ticks) : json(nullptr)}}}});
  // world snapshot for the between-rounds review (bots/learn/between_rounds.py); recording only
  {
    json zs = json::array(), sp = json::array(), st = json::array();
    for (const auto& zn : s_.zone_order) {
      auto it = s_.zones.find(zn);
      if (it != s_.zones.end())
        zs.push_back({{"name", zn}, {"population", it->second.population}, {"stores", it->second.store_ids.size()}});
    }
    for (int64_t id : s_.supplier_order) {
      auto it = s_.suppliers.find(id);
      if (it != s_.suppliers.end())
        sp.push_back({{"id", id}, {"price", it->second.price}, {"capacity", it->second.capacity}});
    }
    for (int64_t id : s_.store_order) {
      auto it = s_.stores.find(id);
      if (it != s_.stores.end())
        st.push_back({{"id", id}, {"owner", it->second.owner}, {"shelf", it->second.shelf_capacity},
                      {"zones", it->second.zones.size()}});
    }
    rec_.note("world", {{"zones", zs}, {"suppliers", sp}, {"stores", st}, {"n_teams", s_.n_teams},
                        {"team", s_.team_name}});
  }
  // prices before the first delivery (stock with no price sells for free)
  run_tick(s_.tick);
  last_tick_handled_ = std::max(last_tick_handled_, s_.tick);
}

void Runtime::probe_contract_cap() {
  if (cap_ > 0) return;
  auto mine = s_.my_stores();
  if (mine.empty() || s_.suppliers.empty()) return;
  const Supplier* sp = nullptr;
  for (int64_t id : s_.supplier_order) {
    const Supplier& x = s_.suppliers.at(id);
    if (!sp || x.price < sp->price) sp = &x;
  }
  try {
    client_.submit_contract(sp->id, mine[0]->id, 1, sp->price, 100001);
    warn("contract-cap probe was ACCEPTED (unexpected)");
  } catch (const ApiError& e) {
    if (auto cap = parse_duration_cap(e.message)) cap_ = *cap;
    rec_.note("cap_probe", {{"status", e.status}, {"message", e.message},
                            {"cap", cap_ > 0 ? json(cap_) : json(nullptr)}});
  } catch (const UncertainWrite&) {
  }
}

void Runtime::run_tick_if_pending() {
  if (!pending_tick_ || *pending_tick_ <= last_tick_handled_ || !playing_started_) return;
  int t = *pending_tick_;
  last_tick_handled_ = t;
  pending_tick_.reset();
  run_tick(t);
}

void Runtime::run_tick(int tick) {
  if (finished_) return;
  try {  // usedCapacity changes every tick (ACTIVE contracts only)
    s_.apply_suppliers(client_.suppliers());
  } catch (const std::exception& e) {
    warn(std::string("suppliers refresh failed: ") + e.what());
  }
  for (const Store* st : s_.my_stores()) {
    if (st->shelf_capacity >= 0) continue;
    try {
      s_.apply_store_detail(client_.store(st->id));
    } catch (const std::exception&) {
    }
  }
  std::vector<int64_t> expired, cancelled;
  expired.swap(s_.new_expired);
  cancelled.swap(s_.new_cancelled);
  spice::TickObs obs = mapper_.tick_obs(s_, tick, max_contract_duration(), std::move(expired), std::move(cancelled));
  spice::TickAction act;
  double t0 = mono_ms();
  try {
    policy_->on_tick(obs, act);
  } catch (const std::exception& e) {
    warn(std::string("policy on_tick failed: ") + e.what());
    return;
  }
  if (std::getenv("SPICE_DEBUG_PLAYING") && tick <= 3)
    info("dbg run_tick tick=" + std::to_string(tick) + " t=" + std::to_string(static_cast<int64_t>(now_ms())) + " orders=" +
         std::to_string(act.orders.size()) + " prices=" + std::to_string(act.prices.size()) + " cap=" + std::to_string(obs.max_contract_duration) +
         " suppliers=" + std::to_string(obs.map ? obs.map->suppliers.size() : 0) + " stores=" + std::to_string(obs.my_stores.size()));
  double us = (mono_ms() - t0) * 1000.0;
  rec_.note("decide", {{"tick", tick}, {"us", std::round(us)}, {"prices", act.prices.size()},
                       {"orders", act.orders.size()}, {"cancels", act.cancel_ids.size()}});
  if (tick % 10 == 0) note_explain(tick);
  apply_action(act, tick);
}

void Runtime::apply_action(const spice::TickAction& a, int tick) {
  // 1) prices (persistent settings; must land before the next shopping)
  for (const auto& p : a.prices) {
    auto it = s_.stores.find(p.store_id);
    if (it == s_.stores.end() || it->second.owner != s_.team_name) continue;
    int price = std::max(1, std::min(1000000, p.price));
    if (it->second.price == price) continue;
    try {
      client_.set_price(p.store_id, price);
      it->second.price = price;
    } catch (const ApiError& e) {
      warn("set_price " + std::to_string(price) + " on " + std::to_string(p.store_id) + " failed: " + e.what());
    } catch (const UncertainWrite& e) {
      it->second.price = -1;  // unknown: re-send next time instead of retrying blindly
      warn(std::string("set_price uncertain: ") + e.what());
    }
  }
  // 2) cancels (release ACTIVE capacity immediately)
  for (int64_t cid : a.cancel_ids) {
    if (!s_.contracts.count(cid)) continue;
    try {
      client_.cancel_contract(cid);
      rec_.note("cancel", {{"id", cid}, {"tick", tick}});
    } catch (const std::exception& e) {
      warn("cancel " + std::to_string(cid) + " failed: " + e.what());
    }
  }
  // 3) new contracts (full cost charged now; an uncertain POST is reconciled from `contracts`)
  for (const auto& o : a.orders) {
    try {
      client_.submit_contract(o.supplier_id, o.store_id, o.qty_per_tick, o.offered_price, o.duration);
    } catch (const ApiError& e) {
      warn(std::string("contract failed: ") + e.what());
      if (e.status == 429) break;  // CONTRACT_LIMIT / write budget: stop this tick
    } catch (const UncertainWrite& e) {
      warn(std::string("contract uncertain (not retried): ") + e.what());
    }
  }
}

void Runtime::finish() {
  if (finished_) return;
  finished_ = true;
  s_.phase = "FINISHED";
  json me_entry = nullptr;
  json rank = nullptr;
  for (size_t i = 0; i < s_.leaderboard.size(); ++i)
    if (get_str(s_.leaderboard[i], "teamName") == s_.team_name) {
      me_entry = s_.leaderboard[i];
      rank = static_cast<int>(i) + 1;
    }
  note_explain(last_tick_handled_);
  rec_.note("finished", {{"rank", rank}, {"me", me_entry}, {"leaderboard", s_.leaderboard}});
  info("FINISHED rank=" + rank.dump() + " entry=" + me_entry.dump());
}

// what the policy has learned (dpc, k, penalty, plan_T, ...), for the between-rounds review; recording only
void Runtime::note_explain(int tick) {
  if (!policy_) return;
  std::vector<std::pair<std::string, double>> kv;
  try {
    policy_->explain(kv);
  } catch (const std::exception&) {
    return;
  }
  json j = json::object();
  for (const auto& [k, v] : kv) j[k] = v;
  rec_.note("explain", {{"tick", tick}, {"values", j}});
}

// ------------------------------------------------------------------ main loop
int Runtime::run() {
  full_sync();
  if (!cfg_.display_name.empty() && s_.phase == "LOBBY") {
    try {
      client_.set_display_name(cfg_.display_name);
    } catch (const std::exception& e) {
      warn(std::string("display name rejected: ") + e.what());
    }
  }
  if (s_.phase == "LOBBY" || s_.phase == "AUCTION" || s_.phase == "UNKNOWN") {
    SniperConfig sc;
    sc.broadcast_delay_ms = static_cast<double>(get_i64(s_.auction_settings, "pollIntervalMs", 250));
    sc.cooldown_ms = static_cast<double>(get_i64(s_.auction_settings, "bidCooldownMs", 500));
    apply_sniper_params(sc, cfg_.params);  // issue #11: snipe_* + jump keys from --params
    sc.jump_seed = cfg_.seed * 0x9E3779B97F4A7C15ULL ^ std::hash<std::string>{}(s_.team_name);  // replayable jumps
    rec_.note("sniper_config", {{"min_margin_ms", sc.min_margin_ms}, {"max_margin_ms", sc.max_margin_ms},
                                {"safety_ms", sc.safety_ms}, {"inc_frac", sc.inc_frac},
                                {"jump_min", sc.jump_min}, {"jump_max", sc.jump_max}, {"jump_headroom", sc.jump_headroom}, {"attempts", sc.attempts}});
    sniper_ = std::make_unique<Sniper>(make_http_transport(cfg_.server, cfg_.api_key, 2.0, 2.0), sc,
                                       [this](const json& r) { rec_.note("snipe", r); });
    if (sc.probe) sniper_->set_probe_transport(make_http_transport(cfg_.server, cfg_.api_key, 2.0, 2.0));
    sniper_->start();
    log_lobby_values();  // issue #12: store ranking before round 1
  }
  info("team=" + s_.team_name + " phase=" + s_.phase + " policy=" + cfg_.policy);
  stream_ = std::make_unique<SseStream>(cfg_.server, cfg_.api_key, queue_);
  stream_->start();
  while (!finished_ && !fatal_) {
    auto ev = queue_.pop(50);
    if (ev) {
      if (ev->name != "heartbeat") rec_.event(ev->name, ev->data);
      try {
        s_.last_event_recv_ms = ev->recv_ms;
        handle(*ev);
      } catch (const std::exception& e) {  // never let one bad event kill the bot
        warn("error handling " + ev->name + ": " + e.what());
      }
    }
    double now = mono_ms();
    if (now - last_auction_poll_ >= 50) {
      if (std::getenv("SPICE_DEBUG_PLAYING") && last_auction_poll_ > 0 && now - last_auction_poll_ > 300 && !playing_started_)
        info("dbg main loop gap " + std::to_string(static_cast<int>(now - last_auction_poll_)) + " ms");
      last_auction_poll_ = now;
      try {
        auction_poll();
      } catch (const std::exception& e) {
        warn(std::string("auction poll failed: ") + e.what());
      }
    }
    if (pending_tick_ && mono_ms() - pending_since_ > 400) run_tick_if_pending();
  }
  if (sniper_) sniper_->stop();
  stream_->stop();
  return fatal_ ? 2 : 0;
}

}  // namespace spicebot
