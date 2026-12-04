"""Windows long-path helper (paths > 260 chars fail without the \\\\?\\ prefix)."""

from __future__ import annotations

import os
from pathlib import Path


def longpath(p: str | Path) -> Path:
    ap = Path(os.path.abspath(p))
    if os.name == "nt":
        s = str(ap)
        if not s.startswith("\\\\?\\") and len(s) > 200:
            return Path("\\\\?\\" + s)
    return ap
