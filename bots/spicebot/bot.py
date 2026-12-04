"""Bot runtime: connects, keeps the world model in sync, drives a Strategy.

Usage (from bots/):
    uv run python -m spicebot --api-key alpha-key-0000000100000000000000
    uv run python -m spicebot --server https://HOST --api-key KEY --playing-ticks 50

Lifecycle (docs/GAME_MANUAL.md "Phases"):
  LOBBY   : GET /teams/me (identify) + open /stream (connected).  Optional display name.
  AUCTION : `auction` events -> Strategy.on_auction_event / on_auction_poll (every 50 ms)
  PLAYING : detected by polling /game/state once no round is open (gains one tick over
            waiting for tick 1), then Strategy.on_tick once per tick after that tick's
            `contracts` event (fallback timer if it never comes).
  FINISHED: final `tick` event -> Strategy.on_finished -> exit 0.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import logging
import os
import re
import sys
import time
from dataclasses import replace
from pathlib import Path

from spicebot.client import ApiError, GameClient, UncertainWrite
from spicebot.econ import EconParams
from spicebot.estimate import HorizonBelief
from spicebot.recorder import Recorder
from spicebot.sse import FatalStreamError, stream_events
from spicebot.state import WorldState
from spicebot.strategy.base import Context, GameSettings, Strategy

STRATEGIES = {
    "baseline": "spicebot.strategy.baseline:BaselineStrategy",
}

CAP_RE = re.compile(r"limit of (\d+) ticks")


def load_strategy(spec: str):
    target = STRATEGIES.get(spec, spec)
    mod, _, cls = target.partition(":")
    return getattr(importlib.import_module(mod), cls)


class Runtime:
    def __init__(self, ctx: Context, strategy: Strategy, server: str, api_key: str):
        self.ctx = ctx
        self.strategy = strategy
        self.server = server
        self.api_key = api_key
        self.stop = asyncio.Event()
        self.lock = asyncio.Lock()
        self.queue: asyncio.Queue = asyncio.Queue()
        self.playing_started = False
        self.finished = False
        self.last_tick_handled = -1
        self.pending_tick: int | None = None
        self.no_open_since: float | None = None
        self.pending_since = 0.0

    @property
    def s(self) -> WorldState:
        return self.ctx.state

    # ---------------------------------------------------------------- sync
    async def full_sync(self) -> None:
        c, s = self.ctx.client, self.s
        me = await c.me()  # also identifies the team
        s.team_name, s.balance = me["teamName"], int(me["balance"])
        s.apply_game_state(await c.state())
        s.apply_suppliers(await c.suppliers())
        try:
            s.apply_map(await c.game_map())
        except ApiError:
            pass
        for sid in list(s.stores):
            if s.stores[sid].shelf_capacity is None:
                try:
                    s.apply_store_detail(await c.store(sid))
                except ApiError:
                    pass
        self.ctx.rec.note("sync", phase=s.phase, tick=s.tick, balance=s.balance, stores=len(s.stores),
                          zones=len(s.zones), suppliers=len(s.suppliers), topology=s.topology_complete)

    # --------------------------------------------------------------- tasks
    async def reader(self) -> None:
        try:
            async for name, data in stream_events(self.server, self.api_key, self.stop):
                await self.queue.put((name, data, time.time() * 1000.0))  # receipt time, before queueing
                if self.stop.is_set():
                    return
        except FatalStreamError as e:
            self.ctx.log.error("fatal stream error: %s", e)
            self.stop.set()

    async def processor(self) -> None:
        while not self.stop.is_set():
            try:
                name, data, recv_ms = await asyncio.wait_for(self.queue.get(), timeout=0.25)
            except asyncio.TimeoutError:
                await self.maybe_fallback_tick()
                continue
            if name != "heartbeat":
                self.ctx.rec.event(name, data)
            try:
                self.s.last_event_recv_ms = recv_ms
                await self.handle(name, data)
            except Exception:  # never let one bad event kill the bot
                self.ctx.log.exception("error handling %s", name)

    async def handle(self, name: str, data) -> None:
        s = self.s
        if name == "_connected":
            async with self.lock:
                await self.full_sync()
            if s.phase == "PLAYING":
                await self.start_playing()
            return
        if name in ("_disconnected", "heartbeat"):
            return
        s.apply_event(name, data)
        if name == "auction":
            if s.phase in ("LOBBY", "UNKNOWN"):
                s.phase = "AUCTION"
                try:
                    me = await self.ctx.client.me()
                    s.balance = int(me["balance"])  # starting balance is assigned at auction start
                except Exception:
                    pass
            rnd = s.auctions.get(int(data["roundId"])) or s.closed_auctions.get(int(data["roundId"]))
            if data.get("status") == "CLOSED":
                try:
                    s.balance = int((await self.ctx.client.me())["balance"])
                except Exception:
                    pass
            async with self.lock:
                await self.strategy.on_auction_event(rnd)
        elif name == "tick":
            tick, phase = int(data["tick"]), str(data["phase"])
            if phase == "FINISHED":
                await self.finish()
                return
            if phase == "PLAYING":
                await self.start_playing()
                self.pending_tick = tick
                self.pending_since = time.monotonic()
        elif name == "contracts":
            await self.run_tick_if_pending()

    async def run_tick_if_pending(self) -> None:
        t = self.pending_tick
        if t is None or t <= self.last_tick_handled or not self.playing_started:
            return
        self.last_tick_handled = t
        self.pending_tick = None
        async with self.lock:
            await self.strategy.on_tick(t)

    async def maybe_fallback_tick(self) -> None:
        if self.pending_tick is not None and time.monotonic() - self.pending_since > 0.4:
            await self.run_tick_if_pending()

    async def start_playing(self) -> None:
        if self.playing_started:
            return
        self.playing_started = True
        self.s.phase = "PLAYING"
        async with self.lock:
            try:
                self.s.apply_game_state(await self.ctx.client.state())
                self.s.apply_suppliers(await self.ctx.client.suppliers())
                self.s.balance = int((await self.ctx.client.me())["balance"])
            except Exception as e:
                self.ctx.log.warning("sync at PLAYING start failed: %r", e)
            await self.probe_contract_cap()
            self.ctx.rec.note("playing_start", tick=self.s.tick, balance=self.s.balance,
                              settings={k: v for k, v in self.ctx.settings.__dict__.items()
                                        if k not in ("econ", "horizon")})
            await self.strategy.on_playing_start()
            self.last_tick_handled = max(self.last_tick_handled, self.s.tick)

    async def probe_contract_cap(self) -> None:
        """Learn the contract duration cap (and so playingTicks) with a request that is
        always rejected by validation before any charge: durationTicks = 100001 exceeds
        every legal cap (cap <= playingTicks <= 100000)."""
        st = self.ctx.settings
        if st.max_contract_duration is not None:
            return
        mine = self.s.my_stores()
        if not mine or not self.s.suppliers:
            return
        sp = min(self.s.suppliers.values(), key=lambda x: x.price)
        try:
            await self.ctx.client.submit_contract(sp.id, mine[0].id, 1, sp.price, 100_001)
            self.ctx.log.error("contract-cap probe was ACCEPTED (unexpected)")
        except ApiError as e:
            m = CAP_RE.search(e.message or "")
            if m:
                st.max_contract_duration = int(m.group(1))
                # N = max(1, min(T, floor(T*f)))  =>  a range for T (see estimate.HorizonBelief)
                st.horizon.set_cap(st.max_contract_duration)
            self.ctx.rec.note("cap_probe", status=e.status, message=e.message,
                              cap=st.max_contract_duration, horizon_bounds=st.horizon.bounds,
                              plan_T=st.horizon.plan_T(), exact_T=st.playing_ticks)
        except UncertainWrite:
            pass

    async def auction_poller(self) -> None:
        while not self.stop.is_set():
            await asyncio.sleep(0.05)
            s = self.s
            if s.phase != "AUCTION" or self.playing_started:
                continue
            if s.auctions:
                self.no_open_since = None
                if not self.lock.locked():
                    async with self.lock:
                        try:
                            await self.strategy.on_auction_poll(int(time.time() * 1000))
                        except Exception:
                            self.ctx.log.exception("auction poll failed")
            else:
                # No open round: the auction may have just ended -> detect PLAYING early.
                now = time.monotonic()
                self.no_open_since = self.no_open_since or now
                if now - self.no_open_since > 0.5:
                    try:
                        gs = await self.ctx.client.state()
                        if gs.get("phase") == "PLAYING":
                            await self.start_playing()
                    except Exception:
                        pass
                    await asyncio.sleep(0.2)

    async def finish(self) -> None:
        if self.finished:
            return
        self.finished = True
        self.s.phase = "FINISHED"
        async with self.lock:
            try:
                await self.strategy.on_finished()
            except Exception:
                self.ctx.log.exception("on_finished failed")
        me = next((e for e in self.s.leaderboard if e.get("teamName") == self.s.team_name), None)
        rank = next((i + 1 for i, e in enumerate(self.s.leaderboard)
                     if e.get("teamName") == self.s.team_name), None)
        self.ctx.rec.note("finished", rank=rank, me=me, leaderboard=self.s.leaderboard)
        self.ctx.log.info("FINISHED rank=%s entry=%s", rank, me)
        self.stop.set()

    async def run(self, display_name: str | None) -> None:
        await self.full_sync()
        if display_name and self.s.phase == "LOBBY":
            try:
                await self.ctx.client.set_display_name(display_name)
            except ApiError as e:
                self.ctx.log.warning("display name rejected: %s", e)
        await self.strategy.on_start()
        tasks = [asyncio.create_task(self.reader()), asyncio.create_task(self.processor()),
                 asyncio.create_task(self.auction_poller())]
        await self.stop.wait()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(prog="spicebot", description="Spice Rush bot")
    ap.add_argument("--server", default="http://127.0.0.1:8080")
    ap.add_argument("--api-key", required=True)
    ap.add_argument("--strategy", default="baseline", help="registry name or module:Class")
    ap.add_argument("--params", default="{}", help="JSON object of strategy parameters")
    ap.add_argument("--playing-ticks", type=int, default=None,
                    help="ONLY if announced by the organizers; otherwise it is inferred online")
    ap.add_argument("--prior-playing-ticks", type=int, default=50,
                    help="assumption used before the contract-cap probe (e.g. during the auction)")
    ap.add_argument("--tick-interval-ms", type=int, default=None)
    ap.add_argument("--max-contract-fraction", type=float, default=0.1,
                    help="assumed fraction to turn the probed contract cap into a game-length range")
    ap.add_argument("--econ", default="{}",
                    help="JSON priors for EconParams; dpc/k/penalty are re-estimated online anyway")
    ap.add_argument("--no-learn", action="store_true", help="disable online parameter estimation")
    ap.add_argument("--display-name", default=None)
    ap.add_argument("--log-dir", default=None, help="write <team>.jsonl flight record here")
    ap.add_argument("--log-level", default="INFO")
    return ap.parse_args(argv)


async def amain(argv=None) -> int:
    a = parse_args(argv)
    logging.basicConfig(level=a.log_level.upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("spicebot")
    rec_path = None
    if a.log_dir:
        rec_path = Path(a.log_dir) / f"bot-{os.getpid()}-{int(time.time())}.jsonl"
    rec = Recorder(rec_path)
    client = GameClient(a.server, a.api_key, recorder=rec)
    settings = GameSettings(playing_ticks=a.playing_ticks, tick_interval_ms=a.tick_interval_ms,
                            max_contract_fraction=a.max_contract_fraction,
                            econ=replace(EconParams(), **json.loads(a.econ)),
                            horizon=HorizonBelief(exact=a.playing_ticks, prior=a.prior_playing_ticks,
                                                  fraction=a.max_contract_fraction),
                            learn=not a.no_learn)
    ctx = Context(client=client, state=WorldState(), rec=rec, settings=settings, log=log,
                  params=json.loads(a.params))
    strategy = load_strategy(a.strategy)(ctx)
    rt = Runtime(ctx, strategy, a.server, a.api_key)
    rec.note("start", strategy=a.strategy, params=ctx.params, server=a.server)
    try:
        await rt.run(a.display_name)
    finally:
        await client.aclose()
        rec.close()
    return 0


def main() -> None:
    try:
        sys.exit(asyncio.run(amain()))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
