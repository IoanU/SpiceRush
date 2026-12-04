"""Sniper timing and response handling (server responses copied from AuctionService codes)."""

import json
import math
import time

import httpx
import pytest

from spicebot.sniper import (ClockSync, Sniper, SniperConfig, Target, next_amount, next_probe_time,
                             plan_slots)


def test_next_amount():
    assert next_amount(0, 1, 0.02) == 1
    assert next_amount(100, 1, 0.02) == 102
    assert next_amount(10, 50, 0.02) == 50  # min bid wins


def test_clock_bounds_and_conservative_estimate():
    c = ClockSync()
    assert c.estimate(250, 5) == 0.0
    # server is 1000 ms ahead. First round opened at server 10_000 but broadcast at the next poll:
    # seen at local 9_266 (server 10_266) -> offset >= 734; the estimate must not fall below 1000
    c.observe_open(20_000, 10_000, 9_266)
    assert c.lo == 734 and c.estimate(250, 5) == 734 + 250 + 10 + 50 >= 1000
    # second round opened inside the poll, seen 3 ms later -> tight lower bound 997
    c.observe_open(30_000, 10_000, 19_003)
    assert c.lo == 997 and 1000 <= c.estimate(250, 5) == 997 + 30
    c.observe_accepted(30_000, 28_985)  # accepted -> offset < 1015
    assert c.estimate(250, 5) == 1015
    c.observe_expired(30_000, 29_002)  # expired at local 29_002 -> offset >= 998
    assert c.lo == 998


@pytest.mark.parametrize("true_offset", [0.0, 1234.5, -873.2])
def test_http_date_bounds_converge(true_offset):
    import random
    rnd = random.Random(3)
    c = ClockSync()
    now, last = 1_000_000.0, 0.0
    for _ in range(14):  # probes scheduled by the sniper's binary-search rule, RTT 2-8 ms
        t = next_probe_time(now, last, c.lo, c.hi, half_rtt=2.5, warm_ms=2000)
        rtt = 2 + rnd.random() * 6
        g = t + rtt * rnd.random()  # local instant the server generated the response
        date = math.floor((g + true_offset) / 1000) * 1000  # server Date, truncated to the second
        c.observe_date(date, t, t + rtt)
        now = last = t + rtt
    assert c.lo <= true_offset <= c.hi
    assert c.hi - c.lo < 20
    # the first opening arrives 1 s late: the Date bounds keep the estimate valid
    c.observe_open(5_000_000 + true_offset + 10_000, 10_000, 5_001_000)
    assert c.estimate(250, 8) >= true_offset


def test_parallel_batch_counts_as_one_opening():
    c = ClockSync()
    for _ in range(4):  # first ZONE_PARALLEL batch: 4 rounds, same endsAt, broadcast late
        c.observe_open(20_000, 10_000, 9_266)
    assert c.n_open == 1 and c.estimate(250, 5) >= 1000


def test_slots_sequential_best_gets_two_attempts():
    t = Target(1, ends_at_ms=10_000, high=0, leading=False, cap=100, priority=5)
    slots = plan_slots([t], offset_ms=0, margin_ms=40, cooldown_ms=500, gap_ms=25)
    assert [s for s, _ in slots] == [10_000 - 40 - 525]  # pre-final first
    t.attempts = 1
    assert [s for s, _ in plan_slots([t], 0, 40, 500, 25)] == [10_000 - 40]  # then the final word


def test_slots_parallel_batch_spread_by_priority():
    a = Target(1, 10_000, 0, False, 100, priority=9)
    b = Target(2, 10_000, 0, False, 100, priority=1)
    slots = plan_slots([a, b], 0, 40, 500, 25)
    by = {t.round_id: s for s, t in slots}
    assert by[2] < by[1]  # the low-priority round fires earlier, the best keeps the last word
    assert by[1] == 10_000 - 40 - 525  # best's first attempt; its final comes later


def _sniper(handler):
    rec = []
    sn = Sniper("http://server", "k", SniperConfig(), on_record=rec.append,
                transport=httpx.MockTransport(handler))
    return sn, rec


def test_fire_accept_updates_lead_and_clock():
    sn, rec = _sniper(lambda req: httpx.Response(200))
    t = Target(7, ends_at_ms=int(time.time() * 1000) + 5_000, high=10, leading=False, cap=100)
    sn.targets[7] = t
    sn._fire(t, offset=0)
    assert t.leading and t.high == 11 and rec[-1]["status"] == 200
    assert sn.clock.hi < math.inf


def test_fire_too_low_learns_high_bid():
    body = {"error": "Bid must exceed current high bid of 57", "code": "BID_TOO_LOW"}
    sn, rec = _sniper(lambda req: httpx.Response(400, json=body))
    t = Target(7, int(time.time() * 1000) + 5_000, 10, False, 100)
    sn._fire(t, 0)
    assert t.high == 57 and not t.leading and not t.dead


@pytest.mark.parametrize("code", ["ROUND_EXPIRED", "STORE_LIMIT_REACHED", "INSUFFICIENT_FUNDS"])
def test_fire_terminal_codes(code):
    sn, _ = _sniper(lambda req: httpx.Response(409, json={"error": "x", "code": code}))
    t = Target(7, int(time.time() * 1000) + 5_000, 10, False, 100)
    sn._fire(t, 0)
    assert t.dead


def test_fire_rate_limited_blocks():
    sn, _ = _sniper(lambda req: httpx.Response(429, json={"code": "BID_RATE_LIMITED", "retryAfterMs": 300}))
    t = Target(7, int(time.time() * 1000) + 5_000, 10, False, 100)
    sn._fire(t, 0)
    assert sn.blocked_until_ms > time.time() * 1000


def test_never_bids_above_cap_or_after_deadline():
    calls = []
    sn, _ = _sniper(lambda req: calls.append(json.loads(req.content)) or httpx.Response(200))
    t = Target(7, int(time.time() * 1000) + 5_000, 100, False, cap=101)  # next amount 102 > cap
    sn._fire(t, 0)
    late = Target(8, int(time.time() * 1000) - 1, 0, False, cap=100)
    sn._fire(late, 0)
    assert calls == []


def test_thread_fires_close_to_planned_time():
    sent = []
    def handler(req):
        if req.method == "POST":  # ignore the keep-alive GET pings
            sent.append(time.time() * 1000)
        return httpx.Response(200, json={})
    sn, rec = _sniper(handler)
    sn.cfg.min_margin_ms = sn.cfg.max_margin_ms = 50  # fixed margin for the test
    sn.rtts.extend([1.0] * 5)
    sn.start()
    ends = int(time.time() * 1000) + 1_200
    sn.update(1, ends, 0, False, 100, 1, 1.0)
    time.sleep(1.4)
    sn.stop()
    assert sent, "no bid sent"
    # pre-final at ends-50-525 (only one: the 200 makes us leader); within a few ms of the plan
    assert abs(sent[0] - (ends - 50 - 525)) < 15
