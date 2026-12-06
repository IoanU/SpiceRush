"""VB-12: measure the bid-path latency with probe bids, then aim the final shot at a tail quantile.  python probe_quantile.py

True one-way latency per request ~ lognormal (right-skewed, as real networks), median `med`, log-sigma `s`, plus rare
spikes (2 % x 3). Each round we take K probe measurements (invalid bids: amount <= high -> rejected, same server path),
estimate the latency distribution, and set   lead = clock_uncertainty/2 + quantile_q(one-way latency).
Policies:
  current   : the shipped rule, lead = clamp(2 x p90(RTT) + 25, 30, 400) + conservative clock (up to the full uncertainty)
  normal z  : user's idea, normal fit on the K samples, lead = mean + z x sd   (z = 2.33 -> 1 %, 3.09 -> 0.1 %)
  lognorm z : normal fit on log(latency) (handles the right tail), lead = exp(mu + z x sd)
Reported: P(miss the close) and P(a reactive rival can still answer) [same rival model as timing_model.py].
"""
import math, random, statistics

N, K = 60_000, 10
Q_REACT = 0.45


def lat(rng, med, s):
    x = med * math.exp(rng.gauss(0, s))
    return x * 3 if rng.random() < 0.02 else x


def run(policy, z, med, s, clk, rng):
    miss = react = 0
    for _ in range(N):
        probes = [lat(rng, med, s) for _ in range(K)]
        if policy == "current":
            rtts = sorted(2 * p for p in probes)
            lead = min(400, max(30, 2 * rtts[int(0.9 * (K - 1))] + 25)) + rng.uniform(0, clk)  # early by clock slack
        elif policy == "normal":
            lead = statistics.mean(probes) + z * statistics.stdev(probes) + clk / 2
        else:
            lg = [math.log(p) for p in probes]
            lead = math.exp(statistics.mean(lg) + z * statistics.stdev(lg)) + clk / 2
        # real arrival: we send at close - lead (assuming 0 latency), the bid needs `lat` to arrive; clock error +-clk/2
        margin = lead - lat(rng, med, s) - rng.uniform(-clk / 2, clk / 2)
        if margin <= 0:
            miss += 1
        elif rng.random() < Q_REACT and rng.uniform(0, 250) + rng.uniform(60, 160) + lat(rng, med, s) < margin:
            react += 1
    return miss / N, react / N


def main():
    rng = random.Random(11)
    for med, s, clk in ((40, 0.3, 60), (80, 0.4, 120), (150, 0.5, 200)):
        print(f"\none-way median {med} ms, log-sigma {s}, clock uncertainty {clk} ms, K = {K} probes")
        print(f"{'policy':22} {'P(miss)':>8} {'P(reactive answer)':>19} {'P(keep|highest)':>16}")
        for pol, z in (("current", 0), ("normal", 1.64), ("normal", 2.33), ("normal", 3.09),
                       ("lognorm", 1.64), ("lognorm", 2.33), ("lognorm", 3.09)):
            m, r = run(pol, z, med, s, clk, rng)
            print(f"{pol + (f' z={z}' if z else ''):22} {m:>8.3f} {r:>19.3f} {1 - m - r:>16.3f}")


if __name__ == "__main__":
    main()
