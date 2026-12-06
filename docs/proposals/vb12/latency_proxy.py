"""TCP proxy that adds one-way latency in both directions, for VB-12 real-server tests.
    python latency_proxy.py LISTEN_PORT TARGET_PORT MEDIAN_MS [LOG_SIGMA] [ARRIVALS_JSONL]
    python latency_proxy.py LISTEN_PORT TARGET_PORT random|shared [SEED|-] [ARRIVALS_JSONL]
- shared: like random, but ONE draw for all teams (every variant sees the same network; the next game draws a new one).
- fixed: log-normal one-way delay around MEDIAN_MS, 2 % spikes x3.
- random: every TEAM (X-Api-Key, hashed in memory, never logged) draws its own unknown network once: median U[10, 300] ms,
  log-sigma U[0.2, 0.8], spikes 1-5 % x U[2, 5]. All connections of a team (bids, probes, SSE) share it, like a real link.
- Order is kept per connection (a chunk waits max(its own delay, the previous chunk's release)).
- ARRIVALS_JSONL: one line per POST /auction/bid at the instant it is handed to the server (same machine as the server):
  {"t_ms": wall ms, "round": id, "amount": n, "team": 8-hex hash}  -> ground truth of the real arrival margin;
  {"map": 8-hex hash, "teamName": name} from the reply to the bot's own GET /teams/me (team join for the analysis).
"""
import asyncio, hashlib, json, math, random, re, sys, time

LISTEN, TARGET = int(sys.argv[1]), int(sys.argv[2])
RANDOM = sys.argv[3] in ("random", "shared")
SHARED = sys.argv[3] == "shared"  # one random network for every team (paired comparisons)
MED = 0.0 if RANDOM else float(sys.argv[3])
SIG = float(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] != "-" and not RANDOM else 0.4
SEED = int(sys.argv[4]) if RANDOM and len(sys.argv) > 4 and sys.argv[4] != "-" else None
OUT = open(sys.argv[5], "a", encoding="utf-8") if len(sys.argv) > 5 else None
rng = random.Random(SEED)
profiles: dict[str, tuple] = {}
KEY_RE = re.compile(rb"\r\nx-api-key:\s*([^\r\n]+)", re.I)
NAME_RE = re.compile(rb'"teamName"\s*:\s*"([^"]+)"')
mapped: set = set()


def profile(team: str):
    if SHARED:
        team = "all"
    if team not in profiles:
        profiles[team] = ((rng.uniform(10, 300), rng.uniform(0.2, 0.8), rng.uniform(0.01, 0.05), rng.uniform(2, 5))
                          if RANDOM else (MED, SIG, 0.02, 3.0))
        if RANDOM:
            m, s, p, k = profiles[team]
            print(f"team {team}: median {m:.0f} ms, log-sigma {s:.2f}, spikes {p:.1%} x{k:.1f}", flush=True)
    return profiles[team]


def delay_s(p):
    med, sig, p_spike, k = p
    d = med * math.exp(rng.gauss(0, sig))
    return (d * k if rng.random() < p_spike else d) / 1000.0


def bid_requests(buf: bytearray):
    """Complete POST /auction/bid requests at the start of buf -> [(end offset, body json)]; leaves the rest."""
    out = []
    pos = 0
    while True:
        he = buf.find(b"\r\n\r\n", pos)
        if he < 0:
            break
        head = bytes(buf[pos:he])
        m = re.search(rb"content-length:\s*(\d+)", head, re.I)
        n = int(m.group(1)) if m else 0
        end = he + 4 + n
        if end > len(buf):
            break
        if head.startswith(b"POST /auction/bid"):
            try:
                out.append((end, json.loads(bytes(buf[he + 4:end]))))
            except ValueError:
                out.append((end, {}))
        else:
            out.append((end, None))
        pos = end
    return out, pos


async def pipe(reader, writer, state, upstream):
    last = 0.0
    q: asyncio.Queue = asyncio.Queue()
    buf = bytearray()

    async def sender():
        while True:
            release, data, bids = await q.get()
            if data is None:
                break
            wait = release - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            writer.write(data)
            await writer.drain()
            if OUT and bids:
                t_ms = time.time() * 1000.0
                for b in bids:
                    OUT.write(json.dumps({"t_ms": round(t_ms, 1), "round": b.get("roundId"), "amount": b.get("amount"),
                                          "team": state.get("team", "?")}) + "\n")
                OUT.flush()
        writer.close()

    task = asyncio.create_task(sender())
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            bids = []
            if not upstream and state.get("last_path") == b"/teams/me" and state.get("team") not in mapped and OUT:
                m = NAME_RE.search(data)
                if m:
                    mapped.add(state["team"])
                    OUT.write(json.dumps({"map": state["team"], "teamName": m.group(1).decode()}) + "\n")
                    OUT.flush()
            if upstream:
                pm = re.match(rb"(GET|POST|PUT|DELETE) (\S+)", data)
                if pm:
                    state["last_path"] = pm.group(2)
                if "team" not in state:
                    m = KEY_RE.search(data)
                    if m:
                        state["team"] = hashlib.sha256(m.group(1).strip()).hexdigest()[:8]
                        state["prof"] = profile(state["team"])
                buf += data
                reqs, used = bid_requests(buf)
                del buf[:used]
                bids = [b for _, b in reqs if b is not None]
            prof = state.get("prof") or profile("?")
            last = max(time.monotonic() + delay_s(prof), last)
            await q.put((last, data, bids))
    except (ConnectionError, OSError):
        pass
    await q.put((0, None, None))
    await task


async def handle(cr, cw):
    try:
        sr, sw = await asyncio.open_connection("127.0.0.1", TARGET)
    except OSError:
        cw.close()
        return
    state: dict = {}
    # the first client chunk carries the key; the downstream pipe reads state["prof"] once it is set
    await asyncio.gather(pipe(cr, sw, state, True), pipe(sr, cw, state, False), return_exceptions=True)


async def main():
    srv = await asyncio.start_server(handle, "127.0.0.1", LISTEN)
    print(f"proxy :{LISTEN} -> :{TARGET}, " + ("random latency per team" if RANDOM else f"one-way median {MED} ms, log-sigma {SIG}"),
          flush=True)
    async with srv:
        await srv.serve_forever()

asyncio.run(main())
