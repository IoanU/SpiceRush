// spicebot_cpp — the C++ live bot (ADR-1). Decisions come only from spice::make_policy().
//   spicebot_cpp --api-key KEY [--server http://127.0.0.1:8080] [--policy fixed] [--params '{}']
//                [--log-dir DIR] [--playing-ticks N] [--display-name NAME] [--seed S]
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <string>

#include "registry.hpp"
#include "runtime.hpp"

#if defined(_WIN32)
#include <process.h>
#include <windows.h>
#include <timeapi.h>
#define SPICE_GETPID _getpid
#else
#include <unistd.h>
#define SPICE_GETPID getpid
#endif

namespace {
void usage() {
  std::fprintf(stderr,
               "usage: spicebot_cpp --api-key KEY [--server URL] [--policy NAME] [--params JSON]\n"
               "                    [--log-dir DIR] [--playing-ticks N] [--prior-playing-ticks N]\n"
               "                    [--max-contract-fraction F] [--display-name NAME] [--seed S]\n"
               "                    [--host-header HOST]  (https server: see scripts/tls_tunnel.py)\n");
}
}  // namespace

// Crash forensics (C++ tick-1 death, team/status/IOAN_REGELE.md): print the exception code and the
// faulting address relative to the exe base, so `addr2line -f -e spicebot_cpp.exe 0x<rva+base>` names it.
#ifdef _WIN32
static LONG WINAPI spice_crash_filter(EXCEPTION_POINTERS* ep) {
  HMODULE base = GetModuleHandleA(nullptr);
  auto addr = reinterpret_cast<uintptr_t>(ep->ExceptionRecord->ExceptionAddress);
  std::fprintf(stderr, "[crash] code=0x%08lx addr=0x%llx rva=0x%llx thread=%lu\n",
               static_cast<unsigned long>(ep->ExceptionRecord->ExceptionCode), static_cast<unsigned long long>(addr),
               static_cast<unsigned long long>(addr - reinterpret_cast<uintptr_t>(base)),
               static_cast<unsigned long>(GetCurrentThreadId()));
  std::fflush(stderr);
  return EXCEPTION_CONTINUE_SEARCH;
}
#else
#include <csignal>
static void spice_crash_signal(int sig) {
  std::fprintf(stderr, "[crash] signal=%d\n", sig);
  std::fflush(stderr);
  std::signal(sig, SIG_DFL);
  std::raise(sig);
}
#endif

int main(int argc, char** argv) {
#ifdef _WIN32
  SetUnhandledExceptionFilter(spice_crash_filter);
#else
  std::signal(SIGSEGV, spice_crash_signal);
  std::signal(SIGABRT, spice_crash_signal);
#endif
  spicebot::RuntimeConfig cfg;
  std::string log_dir;
  for (int i = 1; i < argc; ++i) {
    std::string a = argv[i];
    auto next = [&]() -> std::string {
      if (i + 1 >= argc) {
        std::fprintf(stderr, "missing value for %s\n", a.c_str());
        std::exit(64);
      }
      return argv[++i];
    };
    if (a == "--server") cfg.server = next();
    else if (a == "--api-key") cfg.api_key = next();
    else if (a == "--policy" || a == "--strategy") cfg.policy = next();
    else if (a == "--params") cfg.params = next();
    else if (a == "--log-dir") log_dir = next();
    else if (a == "--playing-ticks") cfg.playing_ticks = std::atoi(next().c_str());
    else if (a == "--prior-playing-ticks") cfg.prior_playing_ticks = std::atoi(next().c_str());
    else if (a == "--max-contract-fraction") cfg.max_contract_fraction = std::atof(next().c_str());
    else if (a == "--display-name") cfg.display_name = next();
    else if (a == "--host-header") spicebot::set_host_header(next());
    else if (a == "--seed") cfg.seed = std::strtoull(next().c_str(), nullptr, 10);
    else if (a == "-h" || a == "--help") {
      usage();
      return 0;
    } else {
      std::fprintf(stderr, "unknown argument %s\n", a.c_str());
      usage();
      return 64;
    }
  }
  if (cfg.api_key.empty()) {
    usage();
    return 64;
  }
  while (!cfg.server.empty() && cfg.server.back() == '/') cfg.server.pop_back();
  if (cfg.server.rfind("https://", 0) == 0) {
    std::fprintf(stderr,
                 "https is not supported by this build (cpp-httplib without OpenSSL): run it through the local\n"
                 "TLS tunnel (scripts/run-champion.sh does this automatically for https:// servers):\n"
                 "  python scripts/tls_tunnel.py https://HOST --port 18443\n"
                 "  spicebot_cpp --server http://127.0.0.1:18443 --host-header HOST ...\n");
    return 64;
  }
  if (!nlohmann::json::accept(cfg.params)) {
    std::fprintf(stderr, "--params is not valid JSON: %s\n", cfg.params.c_str());
    return 64;
  }
#if defined(_WIN32)
  timeBeginPeriod(1);  // 1 ms sleeps for the sniper (default timer granularity is 15.6 ms)
#endif
  std::unique_ptr<spice::Policy> policy;
  // An announced game length must reach the policy too (its auction valuation uses it; before, the flag only
  // set the runtime's contract cap): --playing-ticks overrides "playing_ticks" in --params. Policies that do
  // not take the key (zoo_go, random, ...) keep their params unchanged.
  if (cfg.playing_ticks > 0) {
    auto p = nlohmann::json::parse(cfg.params);
    if (p.is_object()) {
      p["playing_ticks"] = cfg.playing_ticks;
      try {
        policy = spice::make_policy(cfg.policy, p.dump());
        cfg.params = p.dump();
      } catch (const std::exception&) {
        policy.reset();
      }
    }
  }
  try {
    if (!policy) policy = spice::make_policy(cfg.policy, cfg.params);
  } catch (const std::exception& e) {
    std::fprintf(stderr, "cannot create policy %s: %s\n", cfg.policy.c_str(), e.what());
    return 64;
  }
  std::string rec_path;
  if (!log_dir.empty())
    rec_path = log_dir + "/bot-" + std::to_string(SPICE_GETPID()) + "-" + std::to_string(std::time(nullptr)) + ".jsonl";
  spicebot::Recorder rec(rec_path);
  rec.note("start", {{"strategy", cfg.policy}, {"params", nlohmann::json::parse(cfg.params)},
                     {"server", cfg.server}, {"runtime", "cpp"}});
  int code = 1;
  try {
    spicebot::Runtime rt(cfg, rec, std::move(policy));
    code = rt.run();
  } catch (const std::exception& e) {
    std::fprintf(stderr, "fatal: %s\n", e.what());
    // a rejected API key will not fix itself: exit 2 so run-champion.sh's supervisor stops instead of retrying
    code = std::strstr(e.what(), "HTTP 401") ? 2 : 1;
  }
  rec.close();
  return code;
}
