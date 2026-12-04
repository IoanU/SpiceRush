"""State machine of the multi-machine agent loop (arena.board)."""

import shutil
import time

import pytest

from arena import board


@pytest.fixture
def cards(tmp_path, monkeypatch):
    wf = tmp_path / "workflow"
    (wf / "cards").mkdir(parents=True)
    shutil.copy(board.REPO / "workflow" / "card-template.md", wf / "card-template.md")
    monkeypatch.setattr(board, "REPO", tmp_path)
    monkeypatch.setattr(board, "CARDS", wf / "cards")
    return wf / "cards"


def test_new_move_and_role_enforcement(cards):
    c = board.new("Try something", '{"x": true}', 1)
    assert c.id == "C001" and c.status == "proposed" and not board.validate(board.load_all())
    with pytest.raises(SystemExit):  # engineer cannot make a card ready
        board.move("C001", "ready", None, "", "engineer")
    board.move("C001", "ready", None, "", "planner")
    assert board.next_for("engineer").id == "C001"
    with pytest.raises(SystemExit):  # illegal jump
        board.move("C001", "accepted", None, "", "evaluator")
    c = board.move("C001", "building", "engineer@pc1", "claimed", "engineer")
    assert c.meta["owner"] == "engineer@pc1" and c.meta["updated"].endswith("Z")
    assert "engineer@pc1: building — claimed" in c.path.read_text(encoding="utf-8")
    board.move("C001", "built", None, "", "engineer")
    assert board.next_for("evaluator").id == "C001"
    board.move("C001", "evaluating", None, "", "evaluator")
    board.move("C001", "accepted", None, "gain +3%", "evaluator")
    assert board.next_for("planner").id == "C001"
    board.move("C001", "closed", None, "", "planner")
    assert board.next_for("planner") is None


def test_planner_resets_stale_claim(cards):
    board.new("A", "{}", 1)
    board.move("C001", "ready", None, "", "planner")
    c = board.move("C001", "building", "engineer@dead-machine", "", "engineer")
    c.meta["updated"] = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(time.time() - 5 * 3600))
    board.write(c)
    assert board.next_for("planner").id == "C001"  # stale claims come first for the planner
    board.move("C001", "ready", None, "stale claim reset", "planner")
    assert board.find("C001").status == "ready"


def test_repo_cards_are_valid():
    assert board.validate(board.load_all()) == []
