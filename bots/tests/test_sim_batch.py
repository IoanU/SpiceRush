"""X3: spice_run_batch through ctypes + sim.load (csv fallback and pandas)."""

import pytest

from sim import engine
from sim import load

pytestmark = pytest.mark.skipif(not engine.lib_path().exists() or engine.abi_version() < 3,
                                reason="engine/build not built with ABI >= 3")

CONFIG = {"games": 6, "seed0": 11, "shard_size": 4, "threads": 2,
          "map": {"generate_players": [5]}, "sample_settings": True,
          "settings": {"playing_ticks": 20, "max_stores_per_team": 2, "auction": "SEQUENTIAL"},
          "policies": [{"label": "base", "name": "baseline"}, {"label": "fix", "name": "fixed"}],
          "seats": 4, "rotate": True}


def test_batch_rows_and_loaders(tmp_path):
    out = engine.run_batch(CONFIG, tmp_path / "b")
    rows = load.load_rows(out)
    assert len(rows) == 6 * 4
    assert {r["label"] for r in rows} == {"base", "fix"}
    assert all(r["max_stores_per_team"] == 2 and r["playing_ticks"] == 20 for r in rows)
    # common random numbers: every seat of one game shares seed, map and sampled settings
    g0 = [r for r in rows if r["game"] == 0]
    assert len({(r["seed"], r["map_seed"], r["demand_per_customer"]) for r in g0}) == 1
    # ranks are 1..n within a game (ties share a rank)
    assert min(r["rank"] for r in g0) == 1
    pd = pytest.importorskip("pandas")
    df = load.load_shards(out)
    assert isinstance(df, pd.DataFrame) and len(df) == 24
    rel = load.relative_to(df, "base")
    assert rel[rel["label"] == "base"].groupby("game")["rel"].median().round(9).eq(1.0).all()


def test_batch_matches_run_one(tmp_path):
    """A batch game equals the same game played through spice_run_one (same seed, map, settings)."""
    out = engine.run_batch({**CONFIG, "games": 1, "sample_settings": False, "rotate": False}, tmp_path / "c")
    rows = sorted(load.load_rows(out), key=lambda r: r["seat"])
    one = engine.run_one({"map": {"generate": 11, "players": 5},
                          "settings": {"playing_ticks": 20, "max_stores_per_team": 2, "auction": "SEQUENTIAL"},
                          "policies": ["baseline", "fixed", "baseline", "fixed"], "seed": 11})
    assert [r["score"] for r in rows] == one["scores"]
    assert [r["stores_won"] for r in rows] == one["stores_won"]
