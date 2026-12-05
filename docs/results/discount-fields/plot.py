import json, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
r = json.load(open("../docs/results/discount-fields/confirm/summary.json"))
fields = ["D8-zoo", "D8-X", "D8-A", "G20-zoo", "G20-mix", "G20-A"]
names = {"D8-zoo": "8 teams, zoo rivals", "D8-X": "8 teams, X's rival set", "D8-A": "8 teams, 7 x A",
         "G20-zoo": "20 teams, zoo rivals", "G20-mix": "20 teams, mixed", "G20-A": "20 teams, 19 x A"}
series = [("A_disc", "A-disc (discount always on)", "#257de0"), ("G12_r45k2", "A-disc + guard (rating < 4.5, >= 2 rivals)", "#f47230")]
fig, ax = plt.subplots(figsize=(8, 4.6), dpi=150)
for k, (lab, title, col) in enumerate(series):
    for i, f in enumerate(fields):
        g = r["gates"][f"{f}/{lab}"]
        y = i + (k - 0.5) * 0.28
        ax.plot([g["ci"][0], g["ci"][1]], [y, y], color=col, lw=2, solid_capstyle="round")
        ax.plot(g["median"], y, "o", color=col, ms=7, mec="white", mew=1.5, label=title if i == 0 else None)
ax.axvline(1.0, color="#9c9c9c", lw=1, zorder=0)
ax.set_yticks(range(len(fields)), [names[f] for f in fields], color="#333333")
ax.invert_yaxis()
ax.set_xlabel("score vs champion A, same seat (median ratio, 95% CI)", color="#555555")
fig.suptitle("The long-game discount pays only in crowded fields; the guard removes its losses", x=0.01, ha="left", fontsize=10.5, color="#222222")
for s in ("top", "right", "left"): ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color("#bbbbbb"); ax.tick_params(colors="#555555", length=0)
ax.grid(axis="x", color="#eeeeee"); ax.set_axisbelow(True)
ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, frameon=False, fontsize=8.5)
fig.text(0.01, 0.01, "sim, 500 ticks, fresh seeds 41,000,001+, 800 paired games per field (default + Monte Carlo settings); auction identical in every pair", fontsize=7, color="#777777")
fig.tight_layout(rect=(0, 0.03, 1, 1))
fig.savefig("../docs/results/discount-fields/discount_guard.png")
