"""Evaluation reports show how much each bot makes in absolute numbers (not only the ratio)."""

from arena.evaluate import money_tables, report_md


def _res():
    return {"candidate": "py:baseline", "champion": "py@main:baseline", "zoo": [], "games_per_scenario": 2,
            "gain": 0.1, "decision": "ACCEPT", "reasons": [],
            "scenarios": {"s1": {"cand": [220_000, 240_000], "champ": [200_000, 210_000], "ratio": 1.1,
                                 "cand_zero": 0, "champ_zero": 0, "cand_err": 0, "champ_err": 0, "runs": []}}}


def test_money_table_has_exact_scores_and_profit():
    text = "\n".join(money_tables(_res()))
    assert "| **candidate** | 2 | 230,000 | 230,000 | 220,000 | 240,000 | +130,000 | +130,000 |" in text
    assert "| **champion** | 2 | 205,000 | 205,000 | 200,000 | 210,000 | +105,000 | +105,000 |" in text
    assert "| s1 | 230,000 | 230,000 | +130,000 | 205,000 | 205,000 | +105,000 | +25,000 |" in text


def test_report_puts_money_right_under_the_decision():
    md = report_md(_res(), "x")
    assert md.index("How much each bot makes") < md.index("| scenario | cand median")


def test_scenario_starting_balance_is_respected():
    res = _res()
    res["scenarios"]["s1"]["starting_balance"] = 50_000
    assert "+180,000" in "\n".join(money_tables(res))
