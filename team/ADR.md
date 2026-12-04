# Architecture decisions (ADR) — tick the box you agree with; edit + push to change one

Decided 2026-12-04 by the team (X) with Claude. A decision changes only by editing this file
(new date + reason) and announcing it in `team/status/<you>.md`.

## ADR-1 Language of the live bot
- [ ] Staged: C++ kernels called from the Python runtime; C++ runtime later
- [x] **Full C++ rewrite now** — the live bot (runtime + strategy) is rewritten in C++20 under
      `engine/bot/**`; the strategy is the *same* `Policy` classes the simulator runs
      (`engine/policies/**`), so what we train in 100k sims is exactly what plays live.
- [ ] C++ only for simulation, Python live bot

Consequences: the Python bot (`bots/spicebot`) stays in the repo as the **reference and fallback**
(it is live-validated) until the C++ bot passes the real-server evaluator (`arena.evaluate`
accepts any executable bot spec). Its tests remain the oracle for the C++ formulas.

## ADR-2 Python ↔ C++ binding (must run on Linux and Windows)
- [x] **C ABI + ctypes + `spicesim` CLI** — plain-C exported functions returning JSON into
      caller buffers (`engine/src/capi.cpp`), loaded with `ctypes` (`bots/sim/engine.py`):
      `spicesim.dll` on Windows (MinGW, `-static`), `spicesim.so` on Linux (gcc). No compiler/ABI
      coupling with the Python build — the reason pybind11 was rejected (MinGW extension vs
      MSVC-built Python 3.13 is fragile).
- [ ] pybind11 / nanobind
- [ ] CLI + files only

Verified: Windows (MinGW g++ 16, CMake 4): `ctest` + `pytest` (incl. `test_sim_binding.py`) green.
Linux: WSL Ubuntu run + GitHub Actions matrix `ubuntu-latest` + `windows-latest`
(`.github/workflows/ci.yml`) on every push to `main`.

## ADR-3 Git flow
- [x] **Everything on `main`** until IOAN_REGELE joins (disjoint file ownership, PLAN §4; small
      commits; `git pull --rebase`; never `--force`).
- [x] **After IOAN_REGELE joins:** branches for niche tasks (`<name>/<topic>`), merged by the
      integrator after CI is green.

## ADR-4 The existing real-server improvement loop (`workflow/`)
- [x] **Keep it as the final judge.** Simulations find promising changes fast; the loop then
      plays them on the real game server against the current best version (the "champion") and
      only adopts them if they really win there.
- [ ] Pause it during the sprint
- [ ] Retire it

## ADR-5 Scheduling
- [x] **Signals, not clock times** (PLAN §6): dependencies are `SIGNAL …` lines in
      `team/status/*.md`; blocked → next item or a backlog item; nobody waits.

## ADR-6 Compute
- [x] **Local first** (20 cores here); AWS only when the project is complete (`team/AWS_SETUP.md`).

## Open (decide later)
- [ ] GBDT inference in C++: `m2cgen`/`treelite` code generation vs LightGBM C API (MATEI benchmarks, B9)
- [ ] Dataset format from C++: binary + JSON manifest vs CSV (X decides with the batch runner)
- [ ] `ponytail` skill: not installed; check with find-skills, install only after a human OK
