"""Print the bot spec of a candidate, for arena.evaluate / match / the live bot.
    python docs/proposals/vb12/spec.py value_bidder_vb12 [--ref main] [--params-only]
-> cpp@<ref>:auction_a1:{champion params + candidate params}   (or only the params JSON with --params-only)
"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
label = sys.argv[1]
ref = sys.argv[sys.argv.index("--ref") + 1] if "--ref" in sys.argv else "main"
ch = json.loads((ROOT / "workflow/champion.json").read_text())
if label == "champion":
    params = ch["params"]
else:
    c = json.loads((ROOT / f"workflow/candidates/{label}.json").read_text())
    params = {**({} if c.get("base") == "none" else ch["params"]), **c["params"]}
out = json.dumps(params, separators=(",", ":"))
print(out if "--params-only" in sys.argv else f"cpp@{ref}:{ch.get('strategy', 'auction_a1')}:{out}")
