"""Between-rounds kit: parsing a (synthetic) C++ flight record, the variants, the judging (no engine needed)."""
import json

from learn.between_rounds import (Verdict, judge, observed_settings, parse_round, recommend, sim_spec, summary,
                                  variants)

CHAMPION = {"runtime": "cpp", "strategy": "auction_a1",
            "params": {"a1_haircut": 0.2, "hold_price_until_stock": True, "select_top_mult": 1.5, "select_min_owned": 1,
                       "price_discount_long": 5, "snipe_jump_min": 1500, "snipe_jump_max": 3000}}


def _record(tmp_path, *, with_explain=True, finished=True):
    recs = [
        {"k": "note", "what": "start", "strategy": "auction_a1", "params": {}, "t": 1},
        {"k": "event", "event": "auction", "t": 2, "data": {"status": "CLOSED", "storeName": "S1", "currentHighBid": 120,
                                                           "currentLeader": "Us", "zoneNames": ["Z1"]}},
        {"k": "event", "event": "auction", "t": 3, "data": {"status": "CLOSED", "storeName": "S2", "currentHighBid": 300,
                                                           "currentLeader": "Them", "zoneNames": ["Z2"]}},
        {"k": "event", "event": "auction", "t": 4, "data": {"status": "CLOSED", "storeName": "S3", "currentHighBid": 0,
                                                           "currentLeader": None, "zoneNames": ["Z2"]}},
        {"k": "note", "what": "cap_probe", "cap": 50, "t": 5},
        {"k": "note", "what": "world", "t": 6, "team": "Us", "n_teams": 3,
         "zones": [{"name": "Z1", "population": 400, "stores": 2}, {"name": "Z2", "population": 300, "stores": 2}],
         "suppliers": [{"id": 1, "price": 10, "capacity": 50}, {"id": 2, "price": 14, "capacity": 30}],
         "stores": [{"id": i} for i in range(1, 4)]},
    ]
    recs += [{"k": "event", "event": "tick", "t": 10 + t, "data": {"phase": "PLAYING", "tick": t,
              "leaderboard": [{"teamName": n} for n in ("Us", "Them", "Other")]}} for t in range(1, 507)]
    recs.append({"k": "event", "event": "tick", "t": 600, "data": {"phase": "FINISHED", "tick": 507, "leaderboard": []}})
    if with_explain:
        recs.append({"k": "note", "what": "explain", "t": 601, "tick": 507,
                     "values": {"dpc": 1.62, "k": 2.4, "penalty_pct": 15, "penalty_known": 1, "demand_confident": 1,
                                "demand_obs": 60}})
    if finished:
        lb = [{"teamName": "Them", "score": 900000}, {"teamName": "Us", "score": 800000}, {"teamName": "Other", "score": 1}]
        recs.append({"k": "note", "what": "finished", "t": 602, "rank": 2, "me": lb[1], "leaderboard": lb})
    f = tmp_path / "bot-1-1.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in recs) + "\n{\"half-written", encoding="utf-8")
    return f


def test_parse_round_reads_everything(tmp_path):
    rd = parse_round([_record(tmp_path)])
    assert rd.team == "Us" and rd.n_teams == 3 and rd.n_stores == 3
    assert rd.cap == 50 and rd.length_bounds() == (500, 509) and rd.playing_ticks() == 507
    assert rd.learned["dpc"] == 1.62 and rd.rank == 2 and rd.score == 800000
    assert [a["ours"] for a in rd.auctions] == [True, False, False]
    s = summary(rd)
    assert "rank 2 of 3" in s and "we won 1" in s and "1 unsold" in s and "length 500-509" in s


def test_unfinished_round_uses_probe_bounds(tmp_path):
    rd = parse_round([_record(tmp_path, finished=False)])
    assert rd.playing_ticks() == 507 and "no FINISHED" in summary(rd)


def test_observed_settings_fix_length_demand_and_penalty(tmp_path):
    st = observed_settings(parse_round([_record(tmp_path)]))
    assert st == {"playing_ticks": 507, "demand_per_customer": 1.62, "elasticity_k": 2.4, "cancel_penalty_pct": 15}


def test_not_confident_demand_is_left_to_sampling(tmp_path):
    rd = parse_round([_record(tmp_path, with_explain=False)])
    assert observed_settings(rd) == {"playing_ticks": 507}
    assert "carry-over" not in variants(CHAMPION, rd)


def test_variants_are_steps_around_the_champion(tmp_path):
    vs = variants(CHAMPION, parse_round([_record(tmp_path)]))
    p = CHAMPION["params"]
    assert vs["A"] == p
    assert vs["A_again"] == {**p, "snipe_jump_min": 1501, "snipe_jump_max": 3001}
    assert vs["carry-over"] == {**p, "play_dpc": 1.62, "play_k": 2.4, "play_penalty_pct": 15}
    assert vs["select 2.0"]["select_top_mult"] == 2.0 and vs["min owned 2"]["select_min_owned"] == 2
    assert vs["jump high"]["snipe_jump_max"] == 6000 and vs["discount off"]["price_discount_long"] == 0
    assert all(v["hold_price_until_stock"] for v in vs.values())


def test_sim_spec_emulates_the_live_jump_and_knows_the_length():
    s = sim_spec("auction_a1", CHAMPION["params"], 507)
    assert s["name"] == "sniper" and s["params"]["jump"] == 1500 and s["params"]["jump_max"] == 3000
    inner = s["params"]["inner_params"]
    assert inner["playing_ticks"] == 507 and not any(k.startswith("snipe_jump") for k in inner)


def _v(label, med, lo, hi, p10=0.9, accept=None):
    return Verdict(label, 300, med, lo, hi, 0.5, p10, 0, accept if accept is not None else (lo > 1 and med >= 1.015), [])


def test_recommend_needs_the_noise_floor_cleared():
    ctl = _v("A_again", 1.0, 0.98, 1.03)
    assert recommend([ctl, _v("x", 1.04, 1.02, 1.06)]) is None           # CI low 1.02 inside the noise (+-3 %)
    assert recommend([ctl, _v("x", 1.08, 1.05, 1.10), _v("y", 1.05, 1.04, 1.07)]) == "x"
    assert recommend([ctl, _v("x", 1.08, 1.05, 1.10, p10=0.5)]) is None  # worse tail than the control
    assert recommend([_v("A_again", 1.03, 1.01, 1.05), _v("x", 1.2, 1.1, 1.3)]) is None  # control passed: too noisy


def test_judge_applies_the_gate_rules():
    rows = [{"cand": 110 + i % 3, "base": 100, "cand_zero": 0, "base_zero": 0} for i in range(60)]
    v = judge("x", rows)
    assert v.accept and 1.10 <= v.median <= 1.12 and v.better == 1.0
    rows[0]["cand_zero"] = 1
    assert not judge("x", rows).accept
