"""Measure request latency to a server: where does the time of a bid go?

    uv run python -m arena.latency --server http://127.0.0.1:8080 --api-key alpha-key-0000000100000000000000

Compares (1) our async Python client on a warm keep-alive connection, (2) curl (a C client,
a proxy for what a C++ bot would achieve), for GET /teams/me and a rejected POST /auction/bid
(roundId 0 -> 409, never executes anything). Run it against the production URL on competition
morning too: there the network RTT dominates.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import statistics
import subprocess
import time

import httpx


def stats(xs: list[float]) -> str:
    xs = sorted(xs)
    p = lambda q: xs[min(len(xs) - 1, int(q * len(xs)))]  # noqa: E731
    return f"p50={p(0.5):6.2f} ms  p90={p(0.9):6.2f} ms  p99={p(0.99):6.2f} ms  mean={statistics.mean(xs):6.2f} ms"


async def py_bench(server: str, key: str, n: int) -> tuple[list[float], list[float]]:
    async with httpx.AsyncClient(base_url=server, headers={"X-Api-Key": key}, timeout=5) as c:
        await c.get("/teams/me")  # warm the connection
        g, b = [], []
        for _ in range(n):
            t0 = time.perf_counter(); await c.get("/teams/me"); g.append((time.perf_counter() - t0) * 1e3)
        for _ in range(n):
            t0 = time.perf_counter()
            await c.post("/auction/bid", json={"roundId": 0, "amount": 1})
            b.append((time.perf_counter() - t0) * 1e3)
            await asyncio.sleep(0.01)
    return g, b


def curl_bench(server: str, key: str, n: int) -> list[float]:
    """One curl process making n requests on one connection (reuse); per-request time_total."""
    curl = shutil.which("curl")
    if not curl:
        return []
    sink = "NUL" if os.name == "nt" else "/dev/null"
    one = ["-s", "-o", sink, "-w", "%{time_total}\\n", "-H", f"X-Api-Key: {key}", f"{server}/teams/me"]
    args = [curl] + one
    for _ in range(n):
        args += ["--next"] + one
    out = subprocess.run(args, capture_output=True, text=True).stdout.split()
    return [float(x) * 1e3 for x in out[1:]]  # drop the first (connection setup)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="arena.latency")
    ap.add_argument("--server", default="http://127.0.0.1:8080")
    ap.add_argument("--api-key", default="alpha-key-0000000100000000000000")
    ap.add_argument("-n", type=int, default=200)
    a = ap.parse_args(argv)
    g, b = asyncio.run(py_bench(a.server, a.api_key, a.n))
    print(f"python httpx GET /teams/me      : {stats(g)}")
    print(f"python httpx POST /auction/bid  : {stats(b)}   (rejected bid, nothing executed)")
    c = curl_bench(a.server, a.api_key, min(a.n, 60))  # Windows command-line length limit
    if c:
        print(f"curl (C)     GET /teams/me      : {stats(c)}")


if __name__ == "__main__":
    main()
