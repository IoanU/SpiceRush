"""Low-latency auction sniper: a dedicated thread with a warm *synchronous* HTTP connection.

Why (measured with arena.latency on localhost): sync httpx ~1.0 ms per request (same as curl/C),
async httpx ~4.6 ms; `time.sleep` in a thread overshoots < 1 ms (high-resolution timers in
Python >= 3.11 on Windows).  The asyncio side decides *how much* (caps, priorities); this thread
decides *when* and sends.

Rules it obeys (GAME_MANUAL.md "AUCTION"): hard close (deadline never extends), acceptance must
land before `endsAtEpochMs` (server clock), 500 ms cooldown between admitted attempts (rejected
ones too) -> 429 with retryAfterMs, a bid must exceed the high bid, the leader cannot raise.

Timing model, per deadline group (rounds sharing a deadline, e.g. a ZONE_PARALLEL batch):
  local_deadline = endsAt - offset            (offset = server clock - local clock, conservative)
  slot j         = local_deadline - margin - j*(cooldown + gap)
The best round gets the last two slots (a pre-final bid that leaves time for one answer, then the
final word); the others one slot each, earlier.  `margin` adapts to the measured RTT.
"""

from __future__ import annotations

import math
from email.utils import parsedate_to_datetime
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

import httpx

HIGH_RE = re.compile(r"current high bid of (\d+)")
DEAD_CODES = {"ROUND_EXPIRED", "ROUND_CLOSED", "NO_OPEN_ROUND", "WRONG_ROUND", "STORE_LIMIT_REACHED",
              "NOT_PARTICIPANT", "WRONG_PHASE", "INSUFFICIENT_FUNDS", "BID_OUT_OF_RANGE", "OUTSIDE_GAME"}


def now_ms() -> float:
    return time.time() * 1000.0


@dataclass
class ClockSync:
    """Bounds on ``offset = server_time - local_time`` (ms).

    Always-valid evidence only:
      * a round's first OPEN event received at local r: server time at r >= start = endsAt - dur
        => offset >= start - r                                        (lower bound)
      * an ACCEPTED bid sent at local s: server time at s < endsAt     => offset < endsAt - s
      * an EXPIRED bid answered at local r: server time at r >= endsAt => offset >= endsAt - r
    Estimate used for timing (conservative = assume the server is ahead):
      * after >= 2 round openings: max lower bound + 2 x RTT + 20 ms.  Rounds opened inside the
        server's auction poll are broadcast in the same transaction, so their delay is ~one-way
        latency and the max lower bound is tight;
      * after only the first opening (opened by the organizer's start call, broadcast at the
        *next* poll — measured 266 ms later locally): lower bound + poll + 2 x RTT + 50 ms;
      * never above an accepted-bid upper bound.
    """
    lo: float = -math.inf
    hi: float = math.inf
    openings: set = field(default_factory=set)  # distinct opening instants (a parallel batch = 1)

    @property
    def n_open(self) -> int:
        return len(self.openings)

    def _fix(self) -> None:
        if self.lo > self.hi:  # inconsistent (clock jump): keep the newest lower bound
            self.hi = math.inf

    def observe_open(self, ends_at_ms: float, duration_ms: float, recv_local_ms: float) -> None:
        self.lo = max(self.lo, ends_at_ms - duration_ms - recv_local_ms)
        self.openings.add(int(ends_at_ms))  # rounds of one ZONE_PARALLEL batch share endsAt
        self._fix()

    def observe_date(self, date_ms: float, sent_local_ms: float, recv_local_ms: float) -> None:
        """HTTP `Date` (server time truncated to the second) of a response generated at some local
        instant g in [sent, recv]: D <= g + offset < D + 1000.  Each response is a 1 s-wide
        interval; responses at different sub-second phases intersect down to ~the RTT ("NTP over
        HTTP Date"). Fixes the case where the first round's OPEN event arrives ~1 s late."""
        self.lo = max(self.lo, date_ms - recv_local_ms)
        self.hi = min(self.hi, date_ms + 1000.0 - sent_local_ms)
        self._fix()

    def observe_accepted(self, ends_at_ms: float, sent_local_ms: float) -> None:
        self.hi = min(self.hi, ends_at_ms - sent_local_ms)
        self._fix()

    def observe_expired(self, ends_at_ms: float, recv_local_ms: float) -> None:
        self.lo = max(self.lo, ends_at_ms - recv_local_ms)
        self._fix()

    def estimate(self, poll_ms: float, rtt_ms: float) -> float:
        """Conservative offset: prefer the always-valid upper bound whenever it exists and the
        heuristic is not proven tight (a late first OPEN event made `lo + budget` too low by
        ~600 ms in a live run)."""
        if self.lo == -math.inf and self.hi == math.inf:
            return 0.0
        if self.hi == math.inf:  # only round-opening evidence
            budget = (2 * rtt_ms + 20) if self.n_open >= 2 else (poll_ms + 2 * rtt_ms + 50)
            return self.lo + budget
        if self.lo == -math.inf or self.hi - self.lo <= 150 or self.n_open < 2:
            return self.hi  # safe: at most (hi - lo) ms early
        return min(self.hi, self.lo + 2 * rtt_ms + 20)


@dataclass
class Target:
    round_id: int
    ends_at_ms: int  # server clock
    high: int
    leading: bool
    cap: int
    min_bid: int = 1
    priority: float = 0.0
    attempts: int = 0  # attempts sent inside the final window
    dead: bool = False


def next_amount(high: int, min_bid: int, inc_frac: float) -> int:
    return max(min_bid, high + max(1, math.ceil(high * inc_frac)))


def plan_slots(targets: list[Target], offset_ms: float, margin_ms: float, cooldown_ms: float,
               gap_ms: float = 25.0, attempts_best: int = 1) -> list[tuple[float, Target]]:
    """(local fire time, target) for every remaining attempt; pure, unit-tested.
    ONE bid per round, never a re-bid (team rule, MATEI 2026-12-05): a single slot per round, the best round of a
    deadline group in the last one; attempts_best > 1 only for tests."""
    groups: dict[int, list[Target]] = {}
    for t in targets:
        groups.setdefault(t.ends_at_ms, []).append(t)
    out: list[tuple[float, Target]] = []
    for ends_at, ts in groups.items():
        deadline_local = ends_at - offset_ms
        ts = sorted(ts, key=lambda t: -t.priority)
        j = 0
        for idx, t in enumerate(ts):
            n = attempts_best if idx == 0 else 1
            slots = [deadline_local - margin_ms - (j + k) * (cooldown_ms + gap_ms) for k in range(n)]
            j += n
            slots.sort()  # earliest first: attempt 0 uses slots[0]
            if t.attempts < len(slots):
                out.append((slots[t.attempts], t))
    out.sort(key=lambda x: x[0])
    return out



def next_probe_time(now: float, last_ping: float, lo: float, hi: float, half_rtt: float,
                    warm_ms: float, min_gap_ms: float = 120.0) -> float:
    """When to send the next keep-alive/clock probe (local ms).

    While the offset interval [lo, hi] is wider than ~20 ms, aim the probe so that the server
    generates the response exactly at a second boundary *if* the offset were the interval's
    midpoint: the truncated `Date` then tells on which side the truth lies (binary search, each
    probe halves the interval).  Otherwise just keep the connection warm every `warm_ms`.
    """
    earliest = max(now, last_ping + min_gap_ms)
    if not (math.isfinite(lo) and math.isfinite(hi)):
        return max(earliest, last_ping + 370.0)  # odd spacing gives varied phases to start
    if hi - lo <= 20.0:
        return max(earliest, last_ping + warm_ms)
    mid = (lo + hi) / 2
    k = math.ceil((earliest + half_rtt + mid) / 1000.0)
    return k * 1000.0 - mid - half_rtt


@dataclass
class SniperConfig:
    inc_frac: float = 0.02
    min_margin_ms: float = 30.0  # never aim closer than this to the deadline
    max_margin_ms: float = 400.0
    safety_ms: float = 25.0  # added to 2 x p90 RTT
    min_send_before_ms: float = 5.0  # do not send if the local deadline is closer than this
    warm_every_s: float = 2.0  # keep the connection warm and the RTT fresh
    broadcast_delay_ms: float = 250.0  # server auction poll interval (auctionSettings.pollIntervalMs)
    cooldown_ms: float = 500.0


class Sniper:
    def __init__(self, base_url: str, api_key: str, cfg: SniperConfig | None = None,
                 on_record: Callable[[dict], None] | None = None,
                 transport: httpx.BaseTransport | None = None):
        self.cfg = cfg or SniperConfig()
        self.on_record = on_record or (lambda r: None)
        self.http = httpx.Client(base_url=base_url.rstrip("/"), timeout=httpx.Timeout(2.0, connect=2.0),
                                 headers={"X-Api-Key": api_key}, transport=transport)
        self.lock = threading.Lock()
        self.targets: dict[int, Target] = {}
        self.clock = ClockSync()
        self.rtts: deque[float] = deque(maxlen=30)
        self.last_attempt_ms = 0.0
        self.blocked_until_ms = 0.0
        self.last_io = 0.0
        self.last_ping_ms = 0.0
        self._stop = threading.Event()
        self._wake = threading.Event()
        self.thread = threading.Thread(target=self._run, name="sniper", daemon=True)

    # ------------------------------------------------------------ public (asyncio side)
    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def update(self, round_id: int, ends_at_ms: int, high: int, leading: bool, cap: int,
               min_bid: int, priority: float) -> None:
        with self.lock:
            t = self.targets.get(round_id)
            if t is None:
                t = Target(round_id, ends_at_ms, high, leading, cap, min_bid, priority)
                self.targets[round_id] = t
            else:
                t.ends_at_ms = ends_at_ms
                if high >= t.high:  # SSE can be staler than our own responses
                    t.high = high
                    t.leading = leading
                t.cap, t.min_bid, t.priority = cap, min_bid, priority
        self._wake.set()

    def remove(self, round_id: int) -> None:
        with self.lock:
            self.targets.pop(round_id, None)

    def observe_open(self, ends_at_ms: float, duration_ms: float, recv_local_ms: float) -> None:
        with self.lock:
            self.clock.observe_open(ends_at_ms, duration_ms, recv_local_ms)

    def margin_ms(self) -> float:
        if not self.rtts:
            return self.cfg.max_margin_ms / 2
        xs = sorted(self.rtts)
        p90 = xs[min(len(xs) - 1, int(0.9 * len(xs)))]
        return min(self.cfg.max_margin_ms, max(self.cfg.min_margin_ms, 2 * p90 + self.cfg.safety_ms))

    def offset_ms(self) -> float:
        rtt = max(self.rtts) if self.rtts else 50.0
        return self.clock.estimate(self.cfg.broadcast_delay_ms, rtt)

    # ------------------------------------------------------------ thread
    def _run(self) -> None:
        while not self._stop.is_set():
            with self.lock:
                live = [t for t in self.targets.values() if not t.dead and not t.leading
                        and next_amount(t.high, t.min_bid, self.cfg.inc_frac) <= t.cap]
                offset, margin = self.offset_ms(), self.margin_ms()
                # slot spacing must cover the RTT, since the cooldown counts from response receipt
                gap = max(25.0, (max(self.rtts) if self.rtts else 50.0) + 10.0)
                slots = plan_slots(live, offset, margin, self.cfg.cooldown_ms, gap_ms=gap)
            now = now_ms()
            due = None
            for fire_at, t in slots:
                deadline_local = t.ends_at_ms - offset
                if deadline_local - now < self.cfg.min_send_before_ms:
                    with self.lock:
                        t.dead = True
                    continue
                # the server stamps the cooldown when the request ARRIVES: anywhere up to the moment
                # our response came back -> count from response receipt (last_attempt_ms) + 5 ms
                due = (max(fire_at, self.last_attempt_ms + self.cfg.cooldown_ms + 5, self.blocked_until_ms), t)
                break
            ping_at = self.next_ping_at()
            if due is None:
                if now_ms() >= ping_at:
                    self._ping()
                self._wake.wait(max(0.001, min(0.05, (ping_at - now_ms()) / 1000)))
                self._wake.clear()
                continue
            wait = due[0] - now_ms()
            if wait > 30:  # coarse sleep, but stay responsive to updates
                if wait > 300 and now_ms() >= ping_at:  # never ping right before a bid
                    self._ping()
                    continue
                self._wake.wait(max(0.001, min(wait - 20, 100, max(1.0, ping_at - now_ms()))) / 1000)
                self._wake.clear()
                continue
            if wait > 0:
                time.sleep(wait / 1000)
            self._fire(due[1], offset)
        self.http.close()

    def _observe_date(self, r: httpx.Response, sent: float, recv: float) -> None:
        d = r.headers.get("date")
        if not d:
            return
        try:
            date_ms = parsedate_to_datetime(d).timestamp() * 1000.0
        except (TypeError, ValueError):
            return
        with self.lock:
            self.clock.observe_date(date_ms, sent, recv)

    def next_ping_at(self) -> float:
        with self.lock:
            lo, hi = self.clock.lo, self.clock.hi
        rtt = sorted(self.rtts)[len(self.rtts) // 2] if self.rtts else 4.0
        return next_probe_time(now_ms(), self.last_ping_ms, lo, hi, rtt / 2, self.cfg.warm_every_s * 1000)

    def _ping(self) -> None:
        t0 = time.perf_counter()
        sent = now_ms()
        self.last_ping_ms = sent
        try:
            r = self.http.get("/teams/me")
            recv = now_ms()
            self.rtts.append((time.perf_counter() - t0) * 1000)
            self._observe_date(r, sent, recv)
        except httpx.HTTPError:
            pass
        self.last_io = time.monotonic()

    def _fire(self, t: Target, offset: float) -> None:
        with self.lock:
            if t.dead or t.leading:
                return
            amount = next_amount(t.high, t.min_bid, self.cfg.inc_frac)
            if amount > t.cap:
                return
            t.attempts += 1
            if t.ends_at_ms - offset - now_ms() < self.cfg.min_send_before_ms:
                return  # cooldown pushed this attempt past the deadline: skip it
        sent = now_ms()
        t0 = time.perf_counter()
        rec = {"round": t.round_id, "amount": amount, "sent_ms": round(sent, 1),
               "to_deadline_ms": round(t.ends_at_ms - offset - sent, 1), "offset_ms": round(offset, 1)}
        try:
            r = self.http.post("/auction/bid", json={"roundId": int(t.round_id), "amount": int(amount)})
        except httpx.HTTPError as e:
            self.last_attempt_ms = now_ms()  # no response: assume it arrived just now
            self.last_io = time.monotonic()
            self.on_record({**rec, "error": repr(e)})
            return
        recv = now_ms()
        rtt = (time.perf_counter() - t0) * 1000
        self.rtts.append(rtt)
        self.last_io = time.monotonic()
        self.last_attempt_ms = recv  # upper bound of the server-side admission time
        self._observe_date(r, sent, recv)
        try:
            body = r.json() if r.content else {}
        except ValueError:
            body = {}
        code = body.get("code") if isinstance(body, dict) else None
        with self.lock:
            if r.status_code == 200:
                t.leading, t.high = True, amount
                self.clock.observe_accepted(t.ends_at_ms, sent)
            elif code == "BID_TOO_LOW":
                m = HIGH_RE.search(str(body.get("error", "")))
                if m:
                    t.high = max(t.high, int(m.group(1)))
                t.leading = False
            elif code == "ALREADY_LEADING":
                t.leading = True
            elif r.status_code == 429:
                ra = body.get("retryAfterMs") if isinstance(body, dict) else None
                self.blocked_until_ms = recv + float(ra or 500)
            elif code in DEAD_CODES:
                t.dead = True
                if code == "ROUND_EXPIRED":
                    self.clock.observe_expired(t.ends_at_ms, recv)
        self.on_record({**rec, "status": r.status_code, "code": code, "rtt_ms": round(rtt, 2)})
