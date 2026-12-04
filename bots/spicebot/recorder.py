"""JSONL flight recorder: every SSE event received and every write + server response.

One file per bot run.  This is the raw material for post-match analysis
(`python -m arena.analyze`) and for checking our model against the real server.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from spicebot.paths import longpath


class Recorder:
    def __init__(self, path: str | Path | None):
        self._lock = threading.Lock()
        self._fh = None
        if path is not None:
            p = longpath(path)
            p.parent.mkdir(parents=True, exist_ok=True)
            self._fh = p.open("a", encoding="utf-8")

    def _write(self, rec: dict[str, Any]) -> None:
        if self._fh is None:
            return
        rec["t"] = round(time.time(), 3)
        line = json.dumps(rec, separators=(",", ":"), default=str)
        with self._lock:
            self._fh.write(line + "\n")
            self._fh.flush()

    def event(self, name: str, data: Any) -> None:
        self._write({"k": "event", "event": name, "data": data})

    def action(self, method: str, path: str, body: Any, status: int | None, resp: Any) -> None:
        self._write({"k": "action", "method": method, "path": path, "body": body,
                     "status": status, "resp": resp})

    def note(self, what: str, **kw: Any) -> None:
        self._write({"k": "note", "what": what, **kw})

    def close(self) -> None:
        if self._fh is not None:
            with self._lock:
                self._fh.close()
                self._fh = None
