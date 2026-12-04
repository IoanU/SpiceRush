"""Strategy interface.  A strategy only decides; the runtime (spicebot.bot) owns I/O."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from spicebot.client import GameClient
from spicebot.econ import EconParams
from spicebot.estimate import HorizonBelief
from spicebot.recorder import Recorder
from spicebot.state import AuctionRound, WorldState


@dataclass
class GameSettings:
    """Game settings players cannot read from the API.

    Assume they are UNKNOWN until play reveals them:
      * ``max_contract_duration``: probed at PLAYING start (Runtime.probe_contract_cap);
      * game length: ``horizon`` (estimate.HorizonBelief) — exact only if announced
        (``playing_ticks``), otherwise a range from the cap + ticks observed;
      * ``econ`` (demand per customer, k, cancel penalty, ...): defaults are only *priors*;
        the strategy re-estimates dpc, k and the penalty online when ``learn`` is True.
    """
    playing_ticks: int | None = None
    tick_interval_ms: int | None = None
    max_contract_fraction: float = 0.1
    max_contract_duration: int | None = None
    econ: EconParams = field(default_factory=EconParams)
    horizon: HorizonBelief = field(default_factory=HorizonBelief)
    learn: bool = True


@dataclass
class Context:
    client: GameClient
    state: WorldState
    rec: Recorder
    settings: GameSettings
    log: logging.Logger
    params: dict[str, Any] = field(default_factory=dict)


class Strategy:
    name = "base"

    def __init__(self, ctx: Context):
        self.ctx = ctx

    async def on_start(self) -> None:
        """Called once after the initial REST sync (any phase)."""

    async def on_auction_poll(self, now_ms: int) -> None:
        """Called every ~50 ms during AUCTION (for deadline-driven bidding)."""

    async def on_auction_event(self, rnd: AuctionRound) -> None:
        """Called on every `auction` SSE event (OPEN updates and CLOSED)."""

    async def on_playing_start(self) -> None:
        """Called once when PLAYING is first observed."""

    async def on_tick(self, tick: int) -> None:
        """Called once per PLAYING tick, after that tick's market/contracts arrived."""

    async def on_finished(self) -> None:
        """Called once when FINISHED is observed."""
