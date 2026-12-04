"""M1 / ADR-1: the C++ baseline (engine/policies/baseline.cpp) makes exactly the decisions of the
Python champion (spicebot.strategy.baseline) on the same observations.

Engine games are recorded with the C++ "record" policy; every observation is replayed through the
real Python strategy (learn.py_baseline) and the decisions are compared: auction caps, prices,
orders, cancels, and the online-learned settings (dpc, k, cancel penalty, planned game length).
"""

import random

import pytest

from sim import engine

pytestmark = pytest.mark.skipif(not engine.lib_path().exists(), reason="C++ engine not built")


def _games(n: int, seed: int):
    rng = random.Random(seed)
    for _ in range(n):
        settings = {"demand_per_customer": round(rng.uniform(1.0, 2.2), 2),
                    "elasticity_k": round(rng.uniform(2.0, 4.0), 2),
                    "cancel_penalty_pct": rng.choice([10, 20, 30, 50]),
                    "playing_ticks": rng.choice([30, 50, 70, 100]),
                    "max_stores_per_team": rng.choice([1, 2, 3]),
                    "auction": rng.choice(["SEQUENTIAL", "ZONE_PARALLEL"])}
        yield settings, rng.choice([2, 4]), rng.choice([0, 2]), rng.randrange(1 << 30)


def test_baseline_cpp_equals_python(tmp_path):
    from learn.py_baseline import replay

    n_decisions = n_learned = 0
    for g, (settings, n_base, n_fixed, seed) in enumerate(_games(4, seed=2026)):
        paths = [tmp_path / f"g{g}_t{i}.jsonl" for i in range(n_base)]
        pols = [{"name": "record", "params": {"inner": "baseline", "path": str(p)}} for p in paths]
        engine.run_one({"map": "default", "settings": settings, "policies": pols + ["fixed"] * n_fixed,
                        "seed": seed})
        for p in paths:
            for d in replay(p):
                n_decisions += 1
                where = (settings, seed, p.name, d["type"], d.get("tick", d.get("round")))
                if d["type"] == "auction":
                    assert d["py"] == d["cpp"], where
                    continue
                for k in ("prices", "orders", "cancel_ids"):
                    assert d["py"][k] == d["cpp"][k], (where, k)
                ex, ln = d["explain"], d["py"]["learned"]
                # The learned dpc/k are floating-point fits: Python and C++ (and gcc vs MinGW) may sum in a
                # different order, so they agree to ~1e-14, not bit-for-bit (CI on Linux: 1.131028704223351
                # vs ...342). Decisions above (prices, orders, cancels, auction caps) stay exact.
                assert ex["dpc"] == pytest.approx(ln["dpc"], rel=1e-9, abs=1e-12), where
                assert ex["k"] == pytest.approx(ln["k"], rel=1e-9, abs=1e-12), where
                assert ex["penalty_pct"] == ln["penalty_pct"] and ex["plan_T"] == ln["plan_T"], where
                n_learned += ex["penalty_known"] > 0
    assert n_decisions > 500
    assert n_learned > 0  # the penalty learner actually fired


def test_baseline_registered():
    assert {"baseline", "record"} <= set(engine.policy_names())
