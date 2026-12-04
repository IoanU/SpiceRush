"""Thin synchronous organizer (admin) client for local test orchestration."""

from __future__ import annotations

from typing import Any

import httpx

# Seeded by the `local` profile (README section 2).  Team ids 1-5,7,8,9; 6 = Spectator.
LOCAL_TEAM_KEYS = {
    "Team Alpha": "alpha-key-0000000100000000000000",
    "Team Beta": "beta-key-00000000200000000000000",
    "Team Gamma": "gamma-key-0000000300000000000000",
    "Team Delta": "delta-key-0000000400000000000000",
    "Team Epsilon": "epsilon-key-00000050000000000000",
    "Team Zeta": "zeta-key-00000006000000000000000",
    "Team Eta": "eta-key-000000007000000000000000",
    "Team Theta": "theta-key-0000000800000000000000",
}
# Competition day has 20 teams. The local server seeds the 8 above; these 12 are created through the
# admin API on first use and get a fresh server-generated key for every match (local test keys only).
EXTRA_TEAM_NAMES = ["Team Iota", "Team Kappa", "Team Lambda", "Team Mu", "Team Nu", "Team Xi",
                    "Team Omicron", "Team Pi", "Team Rho", "Team Sigma", "Team Tau", "Team Upsilon"]
LOCAL_TEAM_NAMES = [*LOCAL_TEAM_KEYS, *EXTRA_TEAM_NAMES]  # seat order, 20 seats
SPECTATOR_KEY = "spectator00000000000000000000000"
LOCAL_ADMIN_SECRET = "changeme-local"


class AdminError(Exception):
    pass


class Admin:
    def __init__(self, server: str = "http://127.0.0.1:8080", secret: str = LOCAL_ADMIN_SECRET):
        self.http = httpx.Client(base_url=server.rstrip("/"), timeout=15.0,
                                 headers={"X-Admin-Secret": secret})

    def _req(self, method: str, path: str, json: Any = None, ok=(200, 201, 204)) -> Any:
        r = self.http.request(method, path, json=json)
        if r.status_code not in ok:
            raise AdminError(f"{method} {path} -> {r.status_code}: {r.text[:500]}")
        return r.json() if r.content else None

    def health(self) -> bool:
        try:
            return self.http.get("/health").json().get("status") == "UP"
        except Exception:
            return False

    def teams(self) -> list[dict]:
        return self._req("GET", "/admin/teams")

    def games(self) -> list[dict]:
        return self._req("GET", "/admin/games")

    def status(self) -> dict:
        return self._req("GET", "/admin/status")

    def lobby(self) -> dict:
        return self._req("GET", "/admin/lobby")

    def init_game(self, body: dict) -> int:
        return int(self._req("POST", "/admin/game/init", body)["gameId"])

    def publish(self, game_id: int) -> Any:
        return self._req("POST", f"/admin/game/{game_id}/publish")

    def start_auction(self, game_id: int) -> Any:
        return self._req("POST", f"/admin/game/{game_id}/start-auction")

    def cancel(self, game_id: int) -> Any:
        return self._req("POST", f"/admin/game/{game_id}/cancel")

    def game_status(self, game_id: int) -> dict:
        return self._req("GET", f"/admin/game/{game_id}/status")

    def results(self, game_id: int) -> dict:
        return self._req("GET", f"/admin/game/{game_id}/results")

    def upload_map(self, zip_path: str) -> dict:
        with open(zip_path, "rb") as fh:
            r = self.http.post("/admin/map/upload", files={"file": (zip_path, fh, "application/zip")})
        if r.status_code >= 300:
            raise AdminError(f"map upload -> {r.status_code}: {r.text[:500]}")
        return r.json()

    def team_keys(self, n: int) -> dict[str, str]:
        """API keys for the first n seats of LOCAL_TEAM_NAMES (creates/re-keys the extra teams)."""
        if n > len(LOCAL_TEAM_NAMES):
            raise AdminError(f"at most {len(LOCAL_TEAM_NAMES)} local seats")
        keys = {name: LOCAL_TEAM_KEYS[name] for name in LOCAL_TEAM_NAMES[:n] if name in LOCAL_TEAM_KEYS}
        extra = [name for name in LOCAL_TEAM_NAMES[:n] if name not in LOCAL_TEAM_KEYS]
        if not extra:
            return keys
        ids = {t["name"]: int(t["id"]) for t in self.teams()}
        missing = [name for name in extra if name not in ids]
        if missing:
            for cred in self._req("POST", "/admin/teams/named-bulk", {"names": missing}):
                keys[cred["name"]] = cred["apiKey"]
        for name in extra:
            if name not in keys:  # existing team: its key is shown only once, so mint a new one
                keys[name] = self._req("POST", f"/admin/teams/{ids[name]}/reset-key")["apiKey"]
        return {name: keys[name] for name in LOCAL_TEAM_NAMES[:n]}

    def map_id(self, zip_path: str) -> int:
        """Id of the uploaded map named in the zip's map.yaml; uploads it on first use."""
        import re
        import zipfile

        with zipfile.ZipFile(zip_path) as z:
            name = re.search(r"^name:\s*(.+?)\s*$", z.read("map.yaml").decode("utf-8"), re.M).group(1).strip("'\"")
        for m in self._req("GET", "/admin/maps"):
            if m.get("name") == name:
                return int(m.get("id", m.get("mapId")))
        return int(self.upload_map(zip_path)["mapId"])

    def cancel_running_games(self) -> None:
        for g in self.games():
            if g.get("status") in ("AUCTION", "PLAYING"):
                self.cancel(int(g["gameId"]))
