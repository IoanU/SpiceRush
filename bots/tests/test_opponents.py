import json

import pytest

from arena import evaluate, opponents
from arena.admin import LOCAL_TEAM_KEYS, LOCAL_TEAM_NAMES


def test_seats_and_scores_are_attributed_by_role(monkeypatch, tmp_path):
    visits = {name: 0 for name in LOCAL_TEAM_KEYS}
    fields = []

    def match(seats, **kwargs):
        assert len(seats) == 8
        fields.append(seats)
        rows = []
        for team, spec in zip(LOCAL_TEAM_KEYS, seats):
            if spec == "candidate":
                visits[team] += 1
            rows.append(dict(team=team, bot=spec, score=75, stores=1))
        return dict(status="FINISHED", standings=rows[::-1], out=str(tmp_path))

    monkeypatch.setattr(evaluate, "run_match", match)
    res = evaluate.evaluate("candidate", "defender", [], [{"name": "a", "ticks": 5}],
                            4, "unused", "test", research=["a", "b", "c", "d"],
                            elite=["defender", "elite"])
    record = res["scenarios"]["a"]
    assert set(visits.values()) == {1}
    assert len(record["cand"]) == len(record["champ"]) == 8
    assert len(record["panel_stats"]["opponent:defender"]["scores"]) == 4
    for bot in "abcd":
        assert sum(bot in seats for seats in fields) == 2


def test_rank_combines_equivalent_sources_and_rejects_bad_runs(monkeypatch):
    old, equivalent, winner, broken = ("py@old:a", "py@new:a", "cpp@winner:b", "py@broken:c")
    monkeypatch.setattr(opponents, "identity", lambda spec: spec.split(":")[1])
    roles = {"old": old, "champ": equivalent, "cand": winner, "err": broken, "dirty": "cpp:local"}
    def sample(score, errors=0):
        return {"scores": [score], "zero": 0, "errors": errors}
    record = {"champ": [100], "panel_stats": {"old": sample(80), "champ": sample(100),
              "cand": sample(120), "err": sample(200, 1), "dirty": sample(300)}}
    after, scores = opponents.rank_elite({"a": record, "b": record}, roles, [old, broken])
    assert after == [winner, old]
    assert scores == {old: 0.9, winner: 1.2}
    record["panel_stats"]["cand"]["zero"] = 1
    assert winner not in opponents.rank_elite({"a": record}, roles, [old, broken])[1]


def test_pool_replays_only_applicable_reports(tmp_path, monkeypatch):
    reports = tmp_path / "reports"
    reports.mkdir()
    cfg = {"research_ref": "base", "research": [{"params": {"x": i}} for i in range(4)],
           "initial_elite": ["a", "b"]}
    (tmp_path / "opponents.json").write_text(json.dumps(cfg))
    monkeypatch.setattr(opponents, "pinned", lambda spec: spec)
    monkeypatch.setattr(opponents, "_available", lambda spec: spec != "missing")
    research, start = opponents.pool(tmp_path)
    for t, before, after in [(1,start,["c","b"]), (2,start,["d","b"]),
                             (3,["c","b"],["c","missing"]), (4,["c","b"],["c","e"])]:
        update = dict(finished_ns=t, before=before, after=after, research=research)
        (reports / f"{5-t}.json").write_text(json.dumps({"opponent_update": update}))
    (reports / "diagnostic.json").write_text('{"decision":"ACCEPT"}')
    assert opponents.pool(tmp_path)[1] == ["c", "e"]


@pytest.mark.parametrize(('games', 'updates'), [(1, False), (4, True)])
def test_new_candidate_cli_promotes_only_after_full_suite(monkeypatch, tmp_path, games, updates):
    (tmp_path / "scenarios.json").write_text(json.dumps([{"name":"a","ticks":4}]))
    monkeypatch.setattr(evaluate, "WORKFLOW", tmp_path)
    monkeypatch.setattr(evaluate, "REPO", tmp_path)
    monkeypatch.setattr(opponents, "identity", lambda spec: spec)
    monkeypatch.setattr(evaluate, "champion", lambda: dict(ref="main", strategy="baseline", params={}))
    monkeypatch.setattr(opponents, "pool", lambda: (["a","b","c","d"], ["e","f"]))
    monkeypatch.setattr(opponents, "zoo", lambda: ["z1", "z2"])
    monkeypatch.setattr(opponents, "zoo_copies", lambda: 2)
    monkeypatch.setattr(opponents, "freeze", lambda s: s)
    monkeypatch.setattr(evaluate, "resolve_ref", lambda ref: "0" * 40)
    def match(seats, **kwargs):
        return dict(status="FINISHED", out=str(tmp_path),
                    standings=[dict(team=t, bot=s, stores=1, score=100)
                               for t, s in zip(LOCAL_TEAM_KEYS, seats)])
    monkeypatch.setattr(evaluate, "run_match", match)
    monkeypatch.setattr(evaluate, "count_errors", lambda *args: 0)
    with pytest.raises(SystemExit) as result:
        evaluate.main(["--candidate","cpp:fixed","--games",str(games),
                       "--scenarios",str(tmp_path / "scenarios.json")])
    assert result.value.code == 2
    report = json.loads(next((tmp_path / "reports").glob("*.json")).read_text())
    assert report["opponent_pool"]["elite"] == ["e","f"]
    assert ("opponent_update" in report) == updates


def test_live_zoo_takes_one_rotating_seat(monkeypatch, tmp_path):
    monkeypatch.setattr(opponents, "identity", lambda spec: (spec,))
    fields = [opponents.field(["a", "b", "c", "d"], ["e", "f"], [], g, ["z1", "z2", "z3"]) for g in range(6)]
    assert [f[1] for f in fields] == ["z1", "z2", "z3", "z1", "z2", "z3"]
    assert [f[0] for f in fields] == ["a", "b", "c", "d", "a", "b"]
    assert all(f[2:] == ["e", "f"] for f in fields)
    # and evaluate still fills 8 seats: 2 candidate + 2 champion + research + zoo + 2 elite
    seen = []
    monkeypatch.setattr(evaluate, "run_match", lambda seats, **kw: seen.append(seats) or dict(
        status="FINISHED", out=str(tmp_path),
        standings=[dict(team=t, bot=s, score=100, stores=1) for t, s in zip(LOCAL_TEAM_KEYS, seats)]))
    evaluate.evaluate("cand", "champ", [], [{"name": "a", "ticks": 5}], 2, "unused", "t",
                      research=["a", "b"], elite=["e", "f"], live_zoo=["z1", "z2"])
    assert all(len(s) == 8 and s.count("cand") == 2 and s.count("champ") == 2 for s in seen)
    assert [sum(x.startswith("z") for x in s) for s in seen] == [1, 1]


def test_zoo_specs_are_pinned_cpp_policies(monkeypatch):
    # No git lookup here: CI checks out with depth 1, so the pinned zoo_ref commit isn't in the clone.
    monkeypatch.setattr(opponents, "resolve_ref", lambda ref: ref)
    config = json.loads((opponents.WORKFLOW / "opponents.json").read_text(encoding="utf-8"))
    assert len(config["zoo_ref"]) == 40
    specs = opponents.zoo()
    assert specs == [f"cpp@{config['zoo_ref']}:{name}" for name in config["zoo"]]
    assert set(config["zoo"]) == {"zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"}


def test_twenty_seats_play_the_whole_field(monkeypatch, tmp_path):
    """Competition day: 20 teams. 2 seats per zoo bot + 2 elite every game, 2 rotating research bots,
    2 candidate + 2 champion seats."""
    monkeypatch.setattr(opponents, "identity", lambda spec: (spec,))
    research, elite, live_zoo = ["r1", "r2", "r3", "r4"], ["e1", "e2"], [f"z{i}" for i in range(6)]
    seen, maps = [], []

    def match(seats, **kw):
        seen.append(seats)
        maps.append(kw["map_zip"].name)
        return dict(status="FINISHED", out=str(tmp_path),
                    standings=[dict(team=t, bot=s, score=100, stores=1) for t, s in zip(LOCAL_TEAM_NAMES, seats)])

    monkeypatch.setattr(evaluate, "run_match", match)
    monkeypatch.setattr(evaluate, "count_errors", lambda *a: 0)
    res = evaluate.evaluate("cand", "champ", [], [{"name": "a", "ticks": 5, "teams": 20,
                                                   "maps": ["m1", "m2"]}], 4, "unused", "t",
                            research=research, elite=elite, live_zoo=live_zoo, zoo_copies=2)
    for s in seen:
        assert len(s) == 20 and s.count("cand") == 2 and s.count("champ") == 2
        assert all(s.count(z) == 2 for z in live_zoo) and all(s.count(e) == 1 for e in elite)
        assert sum(x in research for x in s) == 2
    assert [sorted(x for x in s if x in research) for s in seen] == [["r1", "r2"], ["r3", "r4"]] * 2
    assert maps == ["m1.zip", "m2.zip", "m1.zip", "m2.zip"]
    assert len(res["scenarios"]["a"]["cand"]) == 8


def test_standard_scenarios_are_competition_shaped():
    from arena.maps import map_path
    for sc in json.loads((evaluate.WORKFLOW / "scenarios.json").read_text(encoding="utf-8")):
        assert sc["teams"] == 20 and sc["auction_strategy"] == "SEQUENTIAL"
        assert sc["game"]["auctionMaxStoresPerTeam"] == 2
        for name in sc["maps"]:
            text = __import__("zipfile").ZipFile(map_path(name)).read("stores.yaml").decode()
            assert text.count("- name:") == 40
