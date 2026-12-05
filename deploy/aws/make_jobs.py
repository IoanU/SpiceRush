"""Write the AWS batch configs (deploy/aws/jobs/*.json) from workflow/champion.json — no hand-copied params.

    python deploy/aws/make_jobs.py            # then: bash deploy/aws/run.sh deploy/aws/jobs/<job>.json <job>

Every job: Las Vegas maps (13-14 generated players -> 39-42 stores), Monte Carlo hidden settings, rotated seats,
common random numbers (every policy plays the same games), fresh seed blocks never used for tuning.
Candidates are defined as *diffs on top of the champion*, so the comparison is exactly "what changes".
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "jobs"

CANDIDATES = {  # label -> param diff on top of the champion
    "A_disc": {"price_discount_long": 5, "long_game_ticks": 250},
    "A_plus2": {"price_discount_long": 5, "long_game_ticks": 250, "max_supplier_premium": 6},
}
ZOO = ["zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"]


def base(seed0: int, games: int, settings: dict) -> dict:
    ch = json.loads((ROOT / "workflow" / "champion.json").read_text(encoding="utf-8"))
    pols = [{"label": "baseline", "name": "baseline"},
            {"label": "A", "name": ch["strategy"], "params": ch["params"]}]
    pols += [{"label": k, "name": ch["strategy"], "params": {**ch["params"], **d}} for k, d in CANDIDATES.items()]
    return {"seed0": seed0, "games": games, "shard_size": 1000, "threads": 1,  # run.sh sets threads per instance
            "map": {"generate_players": [13, 14]}, "sample_settings": True,
            "seats": 15, "rotate": True, "zoo": ZOO, "zoo_seats": 5, "policies": pols,
            "settings": {"max_stores_per_team": 2, "auction": "SEQUENTIAL", **settings}}


JOBS = {
    # X19 / AWS job 2: the large paired champion test (organizers: "around 500 ticks, may differ per match")
    "x19-paired-500": base(20_000_001, 100_000, {"playing_ticks": 500}),
    "x19-paired-mc": base(21_000_001, 100_000, {}),  # Monte Carlo game length (mapgen: normal around 500, 450-550)
    # AWS job 8: game-length robustness around the organizers' ~500 (and the 250-tick discount switch)
    **{f"len-{t}": base(22_000_001 + t * 1000, 20_000, {"playing_ticks": t})
       for t in (200, 240, 260, 300, 400, 450, 550, 600)},
}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name, cfg in JOBS.items():
        (OUT / f"{name}.json").write_text(json.dumps(cfg, indent=1), encoding="utf-8")
        print(f"{name}: {cfg['games']} games, seeds {cfg['seed0']}..{cfg['seed0'] + cfg['games'] - 1}")


if __name__ == "__main__":
    main()
