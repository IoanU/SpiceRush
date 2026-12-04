"""Async REST client for the Spice Rush server.

Rules baked in (docs/GAME_MANUAL.md + README):
  * Auth is ONLY the ``X-Api-Key`` header (URL credentials are rejected).
  * All numeric write fields must be JSON integers -> we coerce with ``int()``.
  * 429 responses carry ``Retry-After`` / ``retryAfterMs``; a 429'd request was NOT executed.
  * A write that fails with a *network* error is "uncertain": it may have been executed.
    We never blindly retry writes; callers reconcile from SSE / REST state instead.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

import httpx

from spicebot.recorder import Recorder

log = logging.getLogger("spicebot.client")

PRODUCT = {"productCategory": "PRODUCE", "qualityTier": "STANDARD"}


@dataclass
class ApiError(Exception):
    status: int
    code: str | None
    message: str
    retry_after_s: float | None = None
    body: Any = None

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"HTTP {self.status} {self.code or ''} {self.message}".strip()


class UncertainWrite(Exception):
    """A write whose outcome is unknown (timeout / connection drop)."""


def _parse_retry_after(resp: httpx.Response, body: Any) -> float | None:
    if isinstance(body, dict) and isinstance(body.get("retryAfterMs"), (int, float)):
        return body["retryAfterMs"] / 1000.0
    ra = resp.headers.get("Retry-After")
    if ra:
        try:
            return float(ra)
        except ValueError:
            return None
    return None


class GameClient:
    def __init__(self, base_url: str, api_key: str, timeout_s: float = 5.0,
                 recorder: Recorder | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.recorder = recorder
        self._http = httpx.AsyncClient(
            base_url=self.base_url,
            headers={"X-Api-Key": api_key, "Accept": "application/json"},
            timeout=httpx.Timeout(timeout_s, connect=3.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    # ------------------------------------------------------------------ core
    async def _request(self, method: str, path: str, json: Any = None, *,
                       read_retries: int = 3) -> Any:
        is_read = method == "GET"
        attempt = 0
        while True:
            attempt += 1
            try:
                resp = await self._http.request(method, path, json=json)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                if self.recorder:
                    self.recorder.action(method, path, json, None, {"transport_error": repr(e)})
                if is_read and attempt <= read_retries:
                    await asyncio.sleep(0.2 * attempt)
                    continue
                if is_read:
                    raise
                raise UncertainWrite(f"{method} {path}: {e!r}") from e
            try:
                body = resp.json() if resp.content else None
            except ValueError:
                body = resp.text
            if self.recorder and not is_read:
                self.recorder.action(method, path, json, resp.status_code, body)
            if resp.status_code < 400:
                return body
            code = body.get("code") if isinstance(body, dict) else None
            msg = (body.get("error") or str(body.get("errors"))) if isinstance(body, dict) else str(body)
            err = ApiError(resp.status_code, code, msg, _parse_retry_after(resp, body), body)
            # Generic rate limiting (not the auction bid cooldown) on reads: wait & retry.
            if resp.status_code == 429 and is_read and attempt <= read_retries:
                await asyncio.sleep(err.retry_after_s or 0.5)
                continue
            raise err

    # ----------------------------------------------------------------- reads
    async def me(self) -> dict:
        """Also *identifies* the team (marks it active) in LOBBY/AUCTION/PLAYING."""
        return await self._request("GET", "/teams/me")

    async def state(self) -> dict:
        return await self._request("GET", "/game/state")

    async def store(self, store_id: int) -> dict:
        return await self._request("GET", f"/stores/{int(store_id)}")

    async def suppliers(self) -> list[dict]:
        return await self._request("GET", "/suppliers")

    async def leaderboard(self) -> list[dict]:
        return await self._request("GET", "/leaderboard")

    async def game_map(self) -> dict:
        return await self._request("GET", "/game/map")

    # ---------------------------------------------------------------- writes
    async def set_display_name(self, name: str) -> dict:
        return await self._request("PUT", "/teams/me", {"displayName": name})

    async def bid(self, round_id: int, amount: int) -> dict:
        return await self._request("POST", "/auction/bid", {"roundId": int(round_id), "amount": int(amount)})

    async def submit_contract(self, supplier_id: int, store_id: int, quantity_per_tick: int,
                              offered_price: int, duration_ticks: int) -> dict:
        return await self._request("POST", "/contracts", {
            "supplierId": int(supplier_id), "storeId": int(store_id),
            "quantityPerTick": int(quantity_per_tick), "offeredPrice": int(offered_price),
            "durationTicks": int(duration_ticks),
        })

    async def cancel_contract(self, contract_id: int) -> Any:
        return await self._request("DELETE", f"/contracts/{int(contract_id)}")

    async def set_price(self, store_id: int, price: int) -> dict:
        return await self._request("PUT", f"/stores/{int(store_id)}/pricing", {**PRODUCT, "price": int(price)})
