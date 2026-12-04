import random

from learn.gates import bootstrap_median_ci, gate, sign_test_p


def _rows(gain: float, n: int = 400, noise: float = 0.2, seed: int = 1):
    rng = random.Random(seed)
    rows = []
    for g in range(n):
        world = rng.uniform(0.5, 2.0)  # common random numbers: same world for all labels
        for label, mult in (("base", 1.0), ("ref", 1.0), ("cand", 1.0 + gain)):
            rows.append({"game": g, "label": label, "score": world * mult * rng.uniform(1 - noise, 1 + noise),
                         "stores_won": 2})
    return rows


def test_real_gain_is_accepted():
    r = gate(_rows(0.10), "cand", "ref", "base")
    assert r.accept and r.ci_low > 1.0 and 1.05 < r.median_ratio < 1.15


def test_no_gain_is_rejected():
    r = gate(_rows(0.0), "cand", "ref", "base")
    assert not r.accept and r.ci_low <= 1.0


def test_zero_store_increase_is_rejected():
    rows = _rows(0.10)
    rows[2]["stores_won"] = 0  # game 0, cand seat
    r = gate(rows, "cand", "ref", "base")
    assert not r.accept and any("zero-store" in x for x in r.reasons)


def test_sign_test_and_ci_basics():
    assert sign_test_p(5, 10) == 1.0
    assert sign_test_p(10, 10) < 0.01
    lo, hi = bootstrap_median_ci([1.0] * 50)
    assert lo == hi == 1.0


def test_reference_equal_to_base_skips_p10():
    r = gate(_rows(0.10), "cand", "base", "base")
    assert r.p10_ref is None and r.accept
