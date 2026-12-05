"""learn.compare field shapes: final-like 20 seats by default, legacy 8-team fields on request."""

from learn import compare


def test_final_shape_has_20_seats_and_legacy_keeps_8():
    for field in ("zoo", "self", "mix"):
        assert len(compare.field_of(field, "final")) + compare.N_SUBJECT == 20
    for field in ("zoo", "self"):
        assert len(compare.field_of(field, "legacy")) + compare.N_SUBJECT == 8


def test_final_shape_never_uses_the_default_map():
    calls = []
    orig = compare.engine.eval_kernel
    compare.engine.eval_kernel = lambda req: calls.append(req) or {"stores": []}
    try:
        assert compare._map(0, 20, "final") == {"stores": []}
        assert calls[-1]["players"] == 20 and calls[-1]["stores_per_player"] == 2
        assert compare._map(0, 8, "legacy") == "default"
    finally:
        compare.engine.eval_kernel = orig


def test_field_seat_seeds_are_pinned_to_session_1():
    assert compare.FIELD_SEED["self"] == 0 and compare.FIELD_SEED["zoo"] == 1
    assert set(compare.FIELD_SEED) == set(compare.FIELDS)
