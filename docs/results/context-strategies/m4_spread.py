import importlib.util, math, statistics as S, sys
sys.path.insert(0, ".")
s = importlib.util.spec_from_file_location("sr", r"..\docs\results\context-strategies\second_reserve.py"); sr = importlib.util.module_from_spec(s); s.loader.exec_module(sr)
ga = sr.ga
specs = [ga.rival("value_bidder_dnq"), ga.rival("bid_live3_snipe")]
rows = [sr.play((g, "big", specs)) for g in range(26_000_000, 26_000_250)]
r = sorted(x[1][0] / x[0][0] for x in rows)
print(f"M4 final snipe vs VB-11, best-bots field, {len(r)} games: geo x{math.exp(S.mean(math.log(v) for v in r)):.3f}  "
      f"better in {sum(v > 1 for v in r) / len(r):.0%}  more than x1.2 in {sum(v > 1.2 for v in r) / len(r):.0%}  "
      f"p10 {r[len(r)//10]:.3f}  median {S.median(r):.3f}  p90 {r[9*len(r)//10]:.3f}  best x{r[-1]:.2f}  worst x{r[0]:.2f}")
print("1-store seats: M4", sum(x[1][2] for x in rows), "VB-11", sum(x[0][2] for x in rows), "| 0-store: M4", sum(x[1][1] for x in rows), "VB-11", sum(x[0][1] for x in rows), f"(of {4*len(rows)} seats)")
