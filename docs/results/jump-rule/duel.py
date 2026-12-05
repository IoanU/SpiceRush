"""Final-second duel model for the jump J (why: the sim's cap auction ignores J).

Live round, last second: a leader L sits at the visible high H and cannot raise. Us and one rival R, both not
leading, each send ONE blind final shot (no answer fits in the 500 ms cooldown). The larger shot wins and pays
its own amount (ties: random). Each bot's shot is capped by its own private cap (what the store is worth to it).

Our rules (shot = min(cap, H + J)):
  rand      J ~ U[1500, 3000]                         (current champion)
  prop a    J = max(1500, a * (cap - H))               (a fraction of our headroom; private, since cap is private)
  prop a+b  J = max(1500, a * (cap - H), b * H)        (plus a share of the price level)
Rivals:
  plain     H + max(2% H, 1)                           (typical +increment sniper)
  fixed     J ~ U[1500, 3000]                          (a copy of our current rule)
  learner   H + (largest jump it saw from us in the last 20 rounds) + 1   (the counterexample)
  learnerP  learns our jump AS A FRACTION OF H and bids H * (1 + max frac seen) + 1
Rounds: H log-uniform in [2k, 2M]; our cap = H * U[1.05, 3]; rival cap = H * U[1.05, 3].
Reported per rule x rival: win rate, mean surplus (cap - price on a win) in units of H, wins where we value more.
Run: python duel.py   (deterministic: fixed seed)
"""
import math
import random

ROUNDS = 200_000


def our_shot(rule, H, cap, rng):
    kind = rule[0]
    if kind == "rand":
        j = rng.randint(1500, 3000)
    else:
        a, b = rule[1], rule[2]
        j = max(1500, a * (cap - H), b * H)
    return min(cap, H + j)


def run(rule, rival, seed=7):
    rng = random.Random(seed)
    seen = []  # our jumps the rival observed (absolute) / as a fraction of H
    wins = surplus = eff = 0
    for _ in range(ROUNDS):
        H = math.exp(rng.uniform(math.log(2e3), math.log(2e6)))
        cu, cr = H * rng.uniform(1.05, 3), H * rng.uniform(1.05, 3)
        u = our_shot(rule, H, cu, rng)
        if rival == "plain":
            r = H + max(0.02 * H, 1)
        elif rival == "fixed":
            r = H + rng.randint(1500, 3000)
        elif rival == "learner":
            r = H + (max(j for j, _ in seen[-20:]) + 1 if seen else 2000)
        else:  # learnerP
            r = H * (1 + max(f for _, f in seen[-20:])) + 1 if seen else H + 2000
        r = min(cr, r)
        if u > r or (u == r and rng.random() < 0.5):
            wins += 1
            surplus += (cu - u) / H
            eff += cu >= cr
        seen.append((u - H, (u - H) / H))
    return wins / ROUNDS, surplus / ROUNDS, eff / ROUNDS


RULES = [("rand",), ("prop", 0.1, 0), ("prop", 0.25, 0), ("prop", 0.5, 0), ("prop", 0.75, 0), ("prop", 1.0, 0),
         ("prop", 0.25, 0.05), ("prop", 0.5, 0.05)]
RIVALS = ["plain", "fixed", "learner", "learnerP"]


def label(rule):
    return "rand U[1500,3000]" if rule[0] == "rand" else f"prop a={rule[1]}" + (f" b={rule[2]}" if rule[2] else "")


if __name__ == "__main__":
    print(f"{'rule':22}" + "".join(f"{r:>26}" for r in RIVALS))
    print(f"{'':22}" + "".join(f"{'win  surplus  eff':>26}" for _ in RIVALS))
    for rule in RULES:
        cells = [run(rule, rv) for rv in RIVALS]
        print(f"{label(rule):22}" + "".join(f"{w:>11.3f} {s:>7.3f} {e:>6.3f}" for w, s, e in cells))
