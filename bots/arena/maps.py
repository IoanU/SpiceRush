"""Competition-day maps for the referee: 20 teams, 40 stores (2 per team).

The world comes from the engine's generator (engine/src/mapgen.cpp), which follows the organizers'
generation.json ("algorithm c": zones of ~4 stores, 79/21 one-/two-zone stores, 335 people per
player, 7 suppliers with ±20% prices and 1.13x capacity), with storesPerPlayer = 2. It is written as a
zip in the server's upload format (map.yaml, stores.yaml, zones.yaml, suppliers.yaml) so the real Java
server plays it. The zips are committed (workflow/maps/), so every evaluation uses the same worlds.

    uv run python -m arena.maps --seeds 1 2 3 4        # (re)build workflow/maps/final20-s<seed>.zip
"""
from __future__ import annotations

import argparse
import io
import json
import zipfile
from pathlib import Path

from arena.match import REPO

MAPS_DIR = REPO / "workflow" / "maps"
PLAYERS, STORES_PER_PLAYER = 20, 2


def map_name(seed: int) -> str:
    return f"final20-s{seed}"


def map_path(name: str) -> Path:
    return MAPS_DIR / f"{name}.zip"


def to_zip(spec: dict, name: str, description: str) -> bytes:
    """Engine map JSON -> server upload zip. Names carry the map name, so they never collide."""
    store = {s["id"]: f"{name} Store {s['id']:02d}" for s in spec["stores"]}
    lines = {"map.yaml": [f"name: {name}", f"description: {json.dumps(description)}"],  # quoted: may contain ": "
             "stores.yaml": ["stores:"], "zones.yaml": ["zones:"], "suppliers.yaml": ["suppliers:"]}
    for s in spec["stores"]:
        lines["stores.yaml"] += [f"  - name: {store[s['id']]}", f"    shelfCapacity: {s['shelf_capacity']}"]
    for z in spec["zones"]:
        lines["zones.yaml"] += [f"  - name: {name} Zone {z['id']:02d}", f"    population: {z['population']}",
                                "    stores:"]
        lines["zones.yaml"] += [f"      - {store[s['id']]}" for s in spec["stores"] if z["id"] in s["zones"]]
    for k in spec["suppliers"]:
        lines["suppliers.yaml"] += [f"  - name: {name} Supplier {k['id']}", "    productCategory: PRODUCE",
                                    "    qualityTier: STANDARD", f"    pricePerUnit: {k['price']}",
                                    f"    capacityPerTick: {k['capacity']}"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for fname, body in lines.items():
            info = zipfile.ZipInfo(fname, date_time=(2026, 12, 4, 0, 0, 0))  # byte-identical rebuilds
            z.writestr(info, "\n".join(body) + "\n")
    return buf.getvalue()


def build(seed: int) -> Path:
    from sim import engine

    spec = engine.eval_kernel({"op": "generate_map", "seed": seed, "players": PLAYERS,
                               "stores_per_player": STORES_PER_PLAYER})
    assert len(spec["stores"]) == PLAYERS * STORES_PER_PLAYER, len(spec["stores"])
    name = map_name(seed)
    MAPS_DIR.mkdir(parents=True, exist_ok=True)
    path = map_path(name)
    path.write_bytes(to_zip(spec, name, f"Competition-day shape: {PLAYERS} teams, {len(spec['stores'])} stores, "
                                        f"{len(spec['zones'])} zones (engine generator, seed {seed})"))
    return path


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="arena.maps", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3, 4])
    for seed in ap.parse_args(argv).seeds:
        print(build(seed))


if __name__ == "__main__":
    main()
