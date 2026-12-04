# bots/ — Python bot (`spicebot`), local arena, simulator bindings and research tools

Python 3.13 managed by `uv` (pinned in `pyproject.toml` / `uv.lock`). Run everything from `bots/`.
Start the server first: `bash ../scripts/run-server.sh` (local profile, port 8080).

The **competition champion is the C++ live bot** (`engine/`, `spicebot_cpp` with the `auction_a1` policy and the
params in `workflow/champion.json`, `"runtime": "cpp"`); run it with `bash ../scripts/run-champion.sh`. The Python
bot here is the reference implementation of the rules and the baseline the C++ policies were ported from.

```bash
uv run pytest -q                                          # model, state, arena and sim tests
uv run python -m spicebot --api-key alpha-key-0000000100000000000000 --playing-ticks 50 --log-dir ../runs/manual
uv run python -m arena.match --bots cpp:auction_a1 cpp:zoo_aggressive py:baseline go
uv run python -m arena.tournament --games 4 --bots py:baseline 'py:baseline:{"use_cancel_trick":false}'
uv run python -m arena.evaluate --card C001 --server http://127.0.0.1:8081   # candidate vs champion (workflow/)
uv run python -m arena.opponents                         # the 20-seat evaluation field
uv run python -m arena.analyze ../runs/<run-dir>         # tick-by-tick view of a py bot's flight record
```

Bot specs (one per seat; seats map onto Team Alpha … Team Upsilon in order):

| Spec | Bot |
|---|---|
| `py:<strategy>[:<json>]` | Python bot from this checkout |
| `py@<git ref>:<strategy>[:<json>]` | Python bot as of a commit/branch (snapshot under `runs/.snapshots/`) |
| `cpp[:<policy>[:<json>]]` | C++ live bot `engine/build/spicebot_cpp` (`cmake --build engine/build`) |
| `cpp@<git ref>:<policy>[:<json>]` | C++ bot built once from that revision |
| `go[:<flags>]` | organizers' Go reference bot (`scripts/build-playbot.sh`) |
| `none` | seat on the roster, no bot connects (DNS handling) |

| Package | Role |
|---|---|
| `spicebot/econ.py` | Exact ports of the server formulas (customer split, demand, stock allocation, ratings, refunds, score). |
| `spicebot/client.py`, `sse.py` | REST client (integer coercion, 429 handling, `UncertainWrite`); `/stream` consumer with reconnect. |
| `spicebot/state.py`, `bot.py` | World model; runtime (phases, PLAYING detection, contract-cap probe, per-tick scheduling). |
| `spicebot/strategy/` | `base.py` interface; `baseline.py` parameterized baseline (`BaselineParams`). |
| `spicebot/recorder.py` | JSONL flight recorder (every event + write + response). |
| `arena/` | Live games on the real server: `match`, `tournament`, `evaluate` (champion gate), `opponents` (field), `maps` (40-store maps), `board` (workflow cards), `admin`, `analyze`, `preflight`, `latency`. |
| `sim/` | ctypes bindings to the C++ engine (`engine/build/spicesim.dll`/`.so`): fast offline games, replay parity. |
| `learn/` | Offline experiments on the engine: policy comparisons, data generation, gates, the LOOP studies. |
| `nn/`, `viz/` | Model benchmarks; figures for the reports. |

New strategy: subclass `Strategy`, register it in `STRATEGIES` (bot.py) or pass `--strategy pkg.mod:Class`.
To watch bots play instead of scripting games, use the Simulation Dashboard (root `README.md`, section 8b).
