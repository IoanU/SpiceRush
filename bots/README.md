# bots/ — our Spice Rush bot (`spicebot`) and local arena (`arena`)

Python 3.13 managed by `uv` (pinned in `pyproject.toml` / `uv.lock`). Run everything from `bots/`.
Start the server first: `bash ../scripts/run-server.sh` (local profile, port 8080).

```bash
uv run pytest -q                                          # model + state tests (manual examples)
uv run python -m spicebot --api-key alpha-key-0000000100000000000000 --playing-ticks 50 --log-dir ../runs/manual
uv run python -m arena.match --bots py:baseline "go:--contract-dur 5 --contract-qty 60" py:baseline
uv run python -m arena.tournament --games 4 --bots py:baseline 'py:baseline:{"use_cancel_trick":false}'
uv run python -m arena.analyze ../runs/<run-dir>         # tick-by-tick view of a py bot's flight record
```

| Module | Role |
|---|---|
| `spicebot/econ.py` | Exact ports of the server formulas (customer split, demand, stock allocation, ratings, refunds, score). |
| `spicebot/client.py` | REST client: integer coercion, 429 handling, `UncertainWrite` for network errors on writes. |
| `spicebot/sse.py` | `/stream` consumer with reconnect/backoff and resync signal. |
| `spicebot/state.py` | World model (what comes from where: see module docstring). |
| `spicebot/bot.py` | Runtime: phases, PLAYING detection before tick 1, contract-cap probe, per-tick scheduling. |
| `spicebot/strategy/` | `base.py` interface; `baseline.py` parameterized baseline (params = `BaselineParams`). |
| `spicebot/recorder.py` | JSONL flight recorder (every event + write + response). |
| `arena/` | `admin.py` organizer API, `match.py` one automated game, `tournament.py` rotated A/B, `analyze.py`. |

New strategy: subclass `Strategy`, register it in `STRATEGIES` (bot.py) or pass `--strategy pkg.mod:Class`.
Bot spec strings for arena: `py:<strategy>[:<json params>]`, `go[:<playbot flags>]`, `none`.
