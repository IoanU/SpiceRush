"""C001: with no stock the bot posts an unsellable price (no stockout penalty); default unchanged."""

import logging

from spicebot import econ
from spicebot.recorder import Recorder
from spicebot.state import WorldState
from spicebot.strategy.base import Context, GameSettings
from spicebot.strategy.baseline import BaselineStrategy


def _strategy(params):
    ctx = Context(client=None, state=WorldState(), rec=Recorder(None), settings=GameSettings(),
                  log=logging.getLogger("t"), params=params)
    return BaselineStrategy(ctx)


def test_default_keeps_champion_behaviour():
    assert _strategy({}).empty_shelf_price(42) == 42


def test_hold_price_when_empty():
    s = _strategy({"hold_price_until_stock": True})
    assert s.empty_shelf_price(42) == 1_000_000


def test_hold_price_means_zero_willing_demand_hence_no_penalty():
    # price >= reservation price -> willing demand 0 -> fulfilment term 0 (manual: "A store with no
    # willing demand that tick gets zero")
    assert econ.willing_demand(300, 1_000_000, avg_wholesale=153 / 7) == 0
    assert econ.fulfillment_delta(0, 0) == 0.0
