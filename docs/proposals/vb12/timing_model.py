"""VB-12 timing model: how late should the final shot land?  python timing_model.py

The engine sim cannot test this (its auction has no clock), so this is a Monte Carlo of ONE contested round's last second,
calibrated on docs/results/trial3 (rival bids that arrived after our shot: T-1.2 s -> 12 of 16 and 2 of 4 rounds;
T-0.4 s -> 1 of 5 and 2 of 4; late blind snipers land 0.07-0.2 s before the close).

Actors per round:
  * us: aim our shot to ARRIVE `lead` ms before the close. Real arrival = aim - clock error - (one-way latency - expected).
  * blind late sniper (prob Q_BLIND): fires at T-U[70, 200] ms whatever we do -> timing cannot beat it, only the amount.
  * reactive bidder (prob Q_REACT): sees our bid after the broadcast delay U[0, 250] ms (pollIntervalMs) + its own
    reaction (one-way + processing ~ 60-160 ms) and answers if its answer still lands before the close.
Outputs per lead: P(our shot misses the close), P(a reactive rival answers), P(we keep the store | we were highest).
"""
import random

N = 200_000
Q_BLIND, Q_REACT = 0.30, 0.45  # trial 2/3: ~1/3 of silent rounds had a blind late bid; reactive counters at T-1.2 s


def one_way(rng, med):
    return med * rng.lognormvariate(0, 0.35)


def simulate(lead, med_ms, clock_err_ms, rng):
    miss = react = keep = 0
    for _ in range(N):
        # we aim at close - lead, assuming latency = med; clock error symmetric (midpoint estimate) +-clock_err/2
        arrive_before_close = lead - rng.uniform(-clock_err_ms / 2, clock_err_ms / 2) - (one_way(rng, med_ms) - med_ms)
        if arrive_before_close <= 0:
            miss += 1
            continue
        countered = False
        if rng.random() < Q_REACT:
            t_react = rng.uniform(0, 250) + rng.uniform(60, 160) + one_way(rng, med_ms)
            if t_react < arrive_before_close:
                countered = True
                react += 1
        if not countered:
            keep += 1
    return miss / N, react / N, keep / N


def main():
    rng = random.Random(7)
    for med, clk in ((40, 60), (80, 120), (150, 200)):
        print(f"\none-way latency median {med} ms, clock uncertainty {clk} ms")
        print(f"{'lead ms':>8} {'P(miss)':>8} {'P(reactive answer)':>19} {'P(keep|highest)':>16}")
        for lead in (1300, 1000, 700, 500, 400, 300, 250, 200, 150, 120, 100, 80):
            m, r, k = simulate(lead, med, clk, rng)
            print(f"{lead:>8} {m:>8.3f} {r:>19.3f} {k:>16.3f}")


if __name__ == "__main__":
    main()
