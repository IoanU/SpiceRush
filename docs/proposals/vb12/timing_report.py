"""Final-shot timing per bot from referee run logs: VB-12 seats (they send probes / have snipe_lead_model) vs the others.
    python timing_report.py RUNS_GLOB_PREFIX      e.g. ../../../runs/*vb12-lat80*
"""
import glob, json, os, statistics, sys


def main():
    rows = {"VB-12": {"lead": [], "expired": 0, "accepted": 0, "shots": 0, "probes": 0, "probe_ok": 0, "seats": 0},
            "VB-11": {"lead": [], "expired": 0, "accepted": 0, "shots": 0, "probes": 0, "probe_ok": 0, "seats": 0}}
    for run in sorted(glob.glob(sys.argv[1])):
        res = {}
        rp = os.path.join(run, "result.json")
        for f in glob.glob(os.path.join(run, "*", "bot-*.jsonl")):
            text = open(f, encoding="utf-8", errors="ignore").read()
            if "snipe_lead_model" in text or '"probe": true' in text:
                kind = "VB-12"
            elif "rr_ceiling" in text and "startup_short_d" in text:
                kind = "VB-11"  # same params minus the VB-12 keys
            else:
                continue
            r = rows[kind]
            r["seats"] += 1
            for line in text.splitlines():
                try:
                    j = json.loads(line)
                except Exception:
                    continue
                d = j.get("data", j) if isinstance(j, dict) else {}
                if not isinstance(d, dict):
                    continue
                if d.get("probe"):
                    r["probes"] += 1
                    r["probe_ok"] += d.get("status") != 200
                elif "to_deadline_ms" in d:
                    r["shots"] += 1
                    r["lead"].append(d["to_deadline_ms"])
                    r["accepted"] += d.get("status") == 200
                    r["expired"] += d.get("code") == "ROUND_EXPIRED"
    for k, r in rows.items():
        L = sorted(r["lead"])
        q = (lambda p: L[min(len(L) - 1, int(p * len(L)))]) if L else (lambda p: float("nan"))
        print(f"{k}: seats {r['seats']}, shots {r['shots']}, accepted {r['accepted']}, MISSED CLOSE (expired) {r['expired']}, "
              f"probes {r['probes']} (rejected {r['probe_ok']}); planned lead to close ms p10/median/p90: "
              f"{q(0.1):.0f} / {q(0.5):.0f} / {q(0.9):.0f}")


if __name__ == "__main__":
    main()
