"""Estimators must recover NON-default organizer settings from data the bot can observe."""

import random
import time

import pytest

from spicebot import econ
from spicebot.estimate import (DemandEstimator, HorizonBelief, LiveContract, SalesObs,
                               infer_penalty_percent, predict_willing)

AVG_W = 153 / 7  # Default map average listed price


def _synth(dpc, k, prices, n=12, seed=1, zones=1, censor_every=0):
    rnd = random.Random(seed)
    est = DemandEstimator(AVG_W)
    for t in range(n):
        cust = [rnd.randint(60, 240) for _ in range(zones)]
        p = prices[t % len(prices)]
        willing = predict_willing(cust, p, dpc, k, AVG_W)
        censored = bool(censor_every) and t % censor_every == 0
        sold = willing - 7 if censored else willing
        est.add(SalesObs(t, 1, p, cust, max(0, sold), censored))
    return est


@pytest.mark.parametrize("dpc,k,prices", [(1.5, 3.0, [38, 44]), (2.1, 2.5, [30, 35]),
                                          (0.9, 4.2, [45, 52]), (3.0, 1.8, [24, 28])])
def test_recovers_dpc_and_k_with_two_prices(dpc, k, prices):
    e = _synth(dpc, k, prices=prices, n=12, zones=2, censor_every=5).estimate()
    assert e.confident
    assert e.dpc == pytest.approx(dpc, rel=0.03)
    assert e.k == pytest.approx(k, rel=0.03)


def test_zero_sales_above_reservation_price_pulls_k_down():
    # true k = 1.8 -> R ~= 39.3; the bot priced at 44 with the k=3 prior and sold nothing
    est = DemandEstimator(AVG_W)
    est.add(SalesObs(1, 1, 44, [150], 0, censored=False))
    e = est.estimate()
    assert not e.confident and e.k * AVG_W < 44
    # then a sale at 30 proves R > 30: k stays inside (30/w, 44/w)
    est.add(SalesObs(2, 1, 30, [150], predict_willing([150], 30, 1.5, 1.8, AVG_W), censored=False))
    e = est.estimate()
    assert 30 < e.k * AVG_W < 44


def test_single_price_fits_dpc_with_prior_k():
    e = _synth(2.0, 3.0, prices=[40], n=8).estimate()
    assert e.n_prices == 1 and e.k == 3.0
    assert e.dpc == pytest.approx(2.0, rel=0.03)


def test_no_exact_observation_keeps_priors():
    est = DemandEstimator(AVG_W)
    est.add(SalesObs(1, 1, 40, [100], 50, censored=True))
    e = est.estimate()
    assert not e.confident and (e.dpc, e.k) == (1.5, 3.0)


def test_estimate_is_fast_enough_for_500ms_ticks():
    est = _synth(2.1, 2.5, prices=[38, 44, 41], n=60, zones=2)
    t0 = time.perf_counter()
    est.estimate()
    assert time.perf_counter() - t0 < 0.5


@pytest.mark.parametrize("pi", [0, 20, 35, 50])
def test_penalty_inference(pi):
    cs = [LiveContract(18, 122, 5, 6, 2), LiveContract(19, 50, 5, 9, None)]
    refunds = sum(econ.contract_refund(c.offered_price, c.qty, c.duration, c.end_tick, c.start_tick, 4, pi)
                  for c in cs)
    score = 80_000 + 30 * 18 + refunds
    assert infer_penalty_percent(score, 80_000, 30, 18, cs, 4) == pi


def test_penalty_unknown_without_contracts():
    assert infer_penalty_percent(100, 100, 0, 18, [], 3) is None


def test_horizon_from_cap():
    h = HorizonBelief(prior=50, fraction=0.1)
    assert h.plan_T() == 50
    h.set_cap(5)  # T in [50, 59]
    assert h.bounds == (50, 59) and 50 <= h.plan_T() <= 59
    h.set_cap(180)  # T in [1800, 1809]
    assert 1800 <= h.plan_T() <= 1809
    h.observe_tick(1805)
    assert 1805 < h.plan_T() <= 1809


def test_horizon_wrong_fraction_does_not_end_early():
    h = HorizonBelief(prior=50, fraction=0.1)
    h.set_cap(2)  # believes T in [20, 29] but the real fraction was 0.05 and T = 50
    h.observe_tick(30)
    assert h.plan_T() >= 50


def test_horizon_exact_wins():
    h = HorizonBelief(exact=77)
    h.set_cap(5)
    assert h.plan_T() == 77
