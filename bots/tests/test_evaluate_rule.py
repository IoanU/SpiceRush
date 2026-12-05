"""Referee decision rules: the old unpaired-median rule vs the paired per-game rule (MATEI 2026-12-05)."""

import pytest

from arena import evaluate


def _rec(games, zero=(0, 0), err=(0, 0)):
    """games: list of (cand scores, champ scores) per game."""
    return {"cand": [x for c, _ in games for x in c], "champ": [x for _, h in games for x in h],
            "games": [{"cand": list(c), "champ": list(h)} for c, h in games],
            "runs": [f"r{i}" for i in range(len(games))],
            "cand_zero": zero[0], "champ_zero": zero[1], "cand_err": err[0], "champ_err": err[1]}


def _noisy_equal(n=8, base=200_000, spread=0.4):
    """Candidate = champion, but game levels swing +-40% (map/rivals) and one candidate seat per game is
    unlucky: the unpaired median sees noise, the paired ratio sees ~1.0."""
    games = []
    for g in range(n):
        lvl = base * (1 + spread * ((g * 37 % n) / n - 0.5))
        games.append(([lvl * 1.01, lvl * 0.99], [lvl, lvl]))
    return games


def test_paired_rule_does_not_reject_identical_bots_on_noise():
    # scenario b: the candidate's seats swing -6 % / +6 % from game to game (seat luck), mean ratio 1.0
    a = _noisy_equal()
    b = [([c[0] * f, c[1] * f], h) for (c, h), f in zip(_noisy_equal(), [0.94, 1.06] * 4)]
    per = {"a": _rec(a), "b": _rec(b)}
    res = evaluate.decide(per, "paired")
    assert res["decision"] != "REJECT"
    assert res["by_rule"]["paired"]["decision"] == "INCONCLUSIVE"


def test_unpaired_noise_rejects_but_paired_does_not():
    # game levels differ a lot; the candidate happened to sit in the poorer games' lower seats
    games = [([100_000, 300_000], [300_000, 310_000]),  # unpaired: cand median pulled down
             ([310_000, 290_000], [300_000, 300_000]),
             ([105_000, 95_000], [100_000, 100_000]),
             ([102_000, 98_000], [100_000, 100_000])]
    per = {"s": _rec(games)}
    res = evaluate.decide(per, "median")
    assert res["decision"] == "REJECT"  # unpaired medians: 199,000 vs 200,000 ... plus the seat swing
    paired = res["by_rule"]["paired"]
    assert paired["decision"] != "REJECT"


def test_paired_rule_accepts_a_consistent_gain_and_rejects_a_clear_loss():
    win = [([1.10 * x, 1.08 * x], [x, x]) for x in (150_000, 220_000, 300_000, 180_000, 260_000, 200_000)]
    lose = [([0.85 * x, 0.88 * x], [x, x]) for x in (150_000, 220_000, 300_000, 180_000, 260_000, 200_000)]
    res = evaluate.decide({"a": _rec(win), "b": _rec(win)}, "paired")
    assert res["decision"] == "ACCEPT"
    assert res["by_rule"]["paired"]["gain_ci"][0] > 0
    res = evaluate.decide({"a": _rec(win), "b": _rec(lose)}, "paired")
    assert res["decision"] == "REJECT"
    assert any("scenario b" in r for r in res["reasons"])


def test_common_vetoes_apply_to_both_rules():
    win = [([1.2 * x, 1.2 * x], [x, x]) for x in (150_000, 220_000, 300_000, 180_000)]
    for kw, needle in ((dict(err=(1, 0)), "errors"), (dict(zero=(1, 0)), "zero-store")):
        res = evaluate.decide({"a": _rec(win, **kw)}, "paired")
        assert res["decision"] == "REJECT" and any(needle in r for r in res["reasons"])
        assert res["by_rule"]["median"]["decision"] == "REJECT"


def test_old_reports_without_games_are_split_by_run():
    games = [([110, 112], [100, 100]), ([220, 224], [200, 200])]
    rec = _rec(games)
    del rec["games"]
    assert evaluate.game_ratios(rec) == pytest.approx([1.11, 1.11])


def test_default_rule_is_unchanged_until_approved():
    assert evaluate.DEFAULT_RULE == "median"
    with pytest.raises(ValueError):
        evaluate.decide({"a": _rec(_noisy_equal())}, "bogus")


def test_report_shows_both_rules():
    res = evaluate.decide({"a": _rec(_noisy_equal())}, "paired")
    res.update(candidate="c", champion="h", zoo=[], games_per_scenario=8)
    md = evaluate.report_md(res, "x")
    assert "rule `paired`" in md and "rule `median`" in md and "paired ratio" in md
