"""Resilient SSE consumer for GET /stream.

* Auth with the X-Api-Key header (URL credentials are rejected).
* One stream per key: opening a new one replaces the old one server-side.
* Streams end after ~30 min (server setting); heartbeats every ~15 s.
* Reconnect budget per team: 12/min, burst 12, refill 1 per 5 s -> exponential backoff.
* Every (re)connect delivers a fresh snapshot (tick, market, contracts, open auctions),
  and the caller is told via the synthetic event ``("_connected", {"n": k})`` so it
  can re-read REST state (missed events may have changed the phase).
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, AsyncIterator

import httpx

log = logging.getLogger("spicebot.sse")


class FatalStreamError(Exception):
    pass


def parse_sse_lines(lines: list[str]) -> tuple[str, str] | None:
    """Turn one SSE frame (lines between blank lines) into (event, data)."""
    event = "message"
    data: list[str] = []
    for line in lines:
        if not line or line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if field == "event":
            event = value
        elif field == "data":
            data.append(value)
    if not data and event == "message":
        return None
    return event, "\n".join(data)


async def stream_events(base_url: str, api_key: str, stop: asyncio.Event,
                        max_backoff_s: float = 10.0) -> AsyncIterator[tuple[str, Any]]:
    backoff = 0.5
    n_connects = 0
    timeout = httpx.Timeout(connect=5.0, read=45.0, write=5.0, pool=5.0)  # read > heartbeat (15s)
    async with httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout) as http:
        while not stop.is_set():
            try:
                async with http.stream("GET", "/stream", headers={
                        "X-Api-Key": api_key, "Accept": "text/event-stream"}) as resp:
                    if resp.status_code == 401:
                        raise FatalStreamError("401: invalid API key")
                    if resp.status_code == 429:
                        wait = float(resp.headers.get("Retry-After", "5"))
                        log.warning("stream open rate-limited, waiting %.1fs", wait)
                        await asyncio.sleep(wait)
                        continue
                    if resp.status_code != 200:
                        body = (await resp.aread())[:300]
                        raise httpx.HTTPStatusError(f"stream HTTP {resp.status_code}: {body!r}",
                                                    request=resp.request, response=resp)
                    n_connects += 1
                    backoff = 0.5
                    yield "_connected", {"n": n_connects}
                    frame: list[str] = []
                    async for line in resp.aiter_lines():
                        if stop.is_set():
                            return
                        if line == "":
                            parsed = parse_sse_lines(frame)
                            frame = []
                            if parsed is None:
                                continue
                            name, raw = parsed
                            try:
                                payload = json.loads(raw) if raw else None
                            except json.JSONDecodeError:
                                payload = raw
                            yield name, payload
                        else:
                            frame.append(line)
                log.info("stream closed by server; reconnecting")
                await asyncio.sleep(0.5)
            except FatalStreamError:
                raise
            except (httpx.HTTPError, OSError) as e:
                log.warning("stream error %r; reconnect in %.1fs", e, backoff)
                yield "_disconnected", {"error": repr(e)}
                await asyncio.sleep(backoff)
                backoff = min(max_backoff_s, backoff * 2)
