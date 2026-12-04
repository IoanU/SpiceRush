"""Load X3 batch shards (engine/src/batch.hpp) into a DataFrame (pandas, `ml` group) or plain rows.

    from sim.load import load_shards
    df = load_shards("data/x3/final-5k")          # one row per team per game
    df.groupby("label")["score"].median()
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

INT_COLS = ("game", "seed", "map_seed", "players", "n_stores", "seat", "score", "stores_won", "rank",
            "playing_ticks", "n_teams", "max_stores_per_team", "cancel_penalty_pct")
FLOAT_COLS = ("demand_per_customer", "elasticity_k", "initial_rating")


def shard_files(out_dir: str | Path) -> list[Path]:
    """Shards listed in manifest.json (finished ones only), in shard order."""
    d = Path(out_dir)
    m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    return [d / s["file"] for s in sorted(m["shards"], key=lambda s: s["shard"])]


def load_rows(out_dir: str | Path) -> list[dict]:
    """All rows as dicts with typed values (no pandas needed)."""
    rows: list[dict] = []
    for f in shard_files(out_dir):
        with f.open(newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                for c in INT_COLS:
                    r[c] = int(r[c])
                for c in FLOAT_COLS:
                    r[c] = float(r[c])
                rows.append(r)
    return rows


def load_shards(out_dir: str | Path):
    """pandas DataFrame of every finished shard (see `relative_to` for per-game ratios)."""
    import pandas as pd

    files = shard_files(out_dir)
    if not files:
        return pd.DataFrame()
    return pd.concat((pd.read_csv(f) for f in files), ignore_index=True)


def relative_to(df, label: str):
    """Add `rel` = score / median score of `label` seats in the same game (common random numbers)."""
    base = df[df["label"] == label].groupby("game")["score"].median().rename("base")
    out = df.join(base, on="game")
    out["rel"] = out["score"] / out["base"]
    return out
