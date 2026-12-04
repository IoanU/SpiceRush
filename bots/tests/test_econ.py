"""The worked examples from docs/GAME_MANUAL.md and the competitor slides, as tests.

If one of these fails, our model of the game is wrong — fix the model, not the test.
"""

import math

import pytest

from spicebot import econ
from spicebot.econ import EconParams, ShopStore, ShopZone


def test_java_round_is_half_up():
    assert econ.java_round(2.5) == 3
    assert econ.java_round(3.5) == 4
    assert econ.java_round(0.49999) == 0
    assert round(2.5) == 2  # Python's banker's rounding differs: never use it for server math


def test_manual_allocation_example():
    # "7 available units and zone demands of 40 and 60 ... allocated as 3 and 4 units"
    assert econ.allocate_stock(7, [40, 60]) == [3, 4]


def test_slide_shared_stock_example():
    # slide 29: demand 20 and 40, 30 in stock -> 10 and 20 sold
    assert econ.allocate_stock(30, [20, 40]) == [10, 20]


def test_allocation_ties_go_to_lower_zone():
    assert econ.allocate_stock(1, [10, 10]) == [1, 0]
    assert econ.allocate_stock(100, [3, 4]) == [3, 4]  # never more than demand


def test_slide_customer_split():
    # slide 19: ratings 4 and 2, 90 buyers -> 60 and 30
    assert econ.split_customers(90, [4.0, 2.0]) == [60, 30]


def test_manual_fulfillment_table():
    p = EconParams()
    assert econ.fulfillment_delta(100, 100, p) == pytest.approx(0.004)
    assert econ.fulfillment_delta(100, 90, p) == pytest.approx(0.002)
    assert econ.fulfillment_delta(100, 80, p) == pytest.approx(0.0)
    assert econ.fulfillment_delta(100, 50, p) == pytest.approx(-0.015)
    assert econ.fulfillment_delta(100, 0, p) == pytest.approx(-0.04)
    assert econ.fulfillment_delta(0, 0, p) == 0.0


def test_manual_rating_worked_example():
    # One zone of 200, two stores rated 3.0, avg wholesale 20, k=3 -> reservation 60.
    zones = [ShopZone(1, 200)]
    stores = [
        ShopStore(store_id=1, rating=3.0, price=20, stock=80, zone_ids=[1]),
        ShopStore(store_id=2, rating=3.0, price=40, stock=50, zone_ids=[1]),
    ]
    res = econ.shop_tick(zones, stores, avg_wholesale=20.0)
    a, b = res[1], res[2]
    assert a.pool[1] == b.pool[1] == 150
    assert a.willing[1] == 100 and b.willing[1] == 50
    assert a.total_sold == 80 and b.total_sold == 50
    assert a.revenue == 1600 and b.revenue == 2000
    assert a.new_rating == pytest.approx(3.013889, abs=1e-6)
    assert b.new_rating == pytest.approx(2.981778, abs=1e-6)


def test_single_seller_zone_has_no_price_effect():
    zones = [ShopZone(1, 200)]
    stores = [ShopStore(1, 3.0, 20, 1000, [1])]
    res = econ.shop_tick(zones, stores, avg_wholesale=20.0)
    # served 100% of willing demand -> +0.004, no price delta
    assert res[1].new_rating == pytest.approx(3.004)


def test_unpriced_stock_is_given_away():
    zones = [ShopZone(1, 100)]
    stores = [ShopStore(1, 3.0, 0, 500, [1])]
    res = econ.shop_tick(zones, stores, avg_wholesale=20.0)
    assert res[1].total_sold == 150 and res[1].revenue == 0


def test_manual_contract_refund_examples():
    # manual: 10/tick at 50 for 5 ticks after tick 10; activated at 11; cancelled after tick 13
    assert econ.contract_refund(50, 10, 5, end_tick=15, start_tick=11, current_tick=13) == 1200
    # queued, before endTick: full duration minus 20%
    assert econ.contract_refund(50, 10, 5, end_tick=15, start_tick=None, current_tick=12) == 2000
    # unstarted at/after endTick: zero
    assert econ.contract_refund(50, 10, 5, end_tick=15, start_tick=None, current_tick=15) == 0
    # slide 30: prepaid 1000, 20%: queued -> 800; active after 5 elapsed ticks of 10 -> 400
    assert econ.contract_refund(10, 10, 10, end_tick=20, start_tick=None, current_tick=3) == 800
    assert econ.contract_refund(10, 10, 10, end_tick=20, start_tick=5, current_tick=10) == 400


def test_refund_penalty_floor_rounding():
    # remainingCost 999 -> penalty floor(199.8) = 199 -> refund 800
    assert econ.contract_refund(333, 3, 1, end_tick=10, start_tick=None, current_tick=1) == 800


def test_manual_and_slide_net_worth_examples():
    assert econ.net_worth(10_000, 100, 18, [1_200]) == 13_000
    assert econ.net_worth(94_600, 10, 10, [400]) == 95_100


def test_max_contract_duration():
    assert econ.max_contract_duration(50, 0.1) == 5
    assert econ.max_contract_duration(1800, 0.1) == 180
    assert econ.max_contract_duration(5, 0.1) == 1
    assert econ.max_contract_duration(3, 1.0) == 3


def test_unit_cost_multipliers():
    assert econ.unit_cost_multiplier(5, None) == pytest.approx(1.25)
    assert econ.unit_cost_multiplier(5, 3) == pytest.approx(3.4 / 3)
    with pytest.raises(ValueError):
        econ.unit_cost_multiplier(5, 4)
    assert math.isinf(econ.unit_cost_multiplier(1, None))


def test_slide_price_volume_example():
    # slide 20: pool 100, cap 40 (k * wholesale), at price 20 -> 50 units, revenue 1000
    assert econ.willing_demand(100, 20, avg_wholesale=40 / 3) == 50
    assert econ.willing_demand(100, 40, avg_wholesale=40 / 3) == 0


def test_best_price_unconstrained_is_near_midpoint():
    # reservation 60, cost 20 -> optimum near (60+20)/2 = 40
    assert econ.best_price(300, 20.0, unit_cost=20.0) in (39, 40, 41)
