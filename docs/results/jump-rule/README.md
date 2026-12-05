# Final-shot jump J: fixed random vs proportional to our headroom

**Question.** The champion's last shot in a round was `min(cap, max(high + J, floor))` with J ~ U[1500, 3000]. A rival that
watches our jumps can learn "they add at most 3000" and send `high + 3001`; randomizing J inside a fixed range does not help.

**Why a separate model.** The sim's cap auction (winner pays runner-up + 1) has no J in it. In a live round the last second
is what J decides: the leader cannot raise, and every other bot sends one blind shot (no reply fits the 500 ms cooldown),
so it is a sealed-bid duel on top of the visible high. [duel.py](duel.py) simulates exactly that, 200 000 rounds per cell,
with H log-uniform in [2k, 2M] and private caps H x U[1.05, 3].

**Rivals.** plain = high + 2 %; fixed = our old rule; learner = high + (largest jump it saw from us in 20 rounds) + 1;
learnerP = the same, learned as a fraction of the price.

**Result** ([duel_output.txt](duel_output.txt); surplus = cap - price on a win, in units of H):

| our rule | vs plain | vs fixed | vs learner | vs learnerP | worst surplus |
|---|---|---|---|---|---|
| J ~ U[1500, 3000] (old) | win 58 %, 0.457 | 50 %, 0.453 | **10 %, 0.077** | 9 %, 0.050 | 0.050 |
| J = 0.25 x (cap - high) | 99 %, 0.738 | 79 %, 0.647 | 16 %, 0.158 | 16 %, 0.146 | 0.146 |
| **J = 0.5 x (cap - high)** | 100 %, 0.502 | 88 %, 0.478 | 27 %, 0.183 | 27 %, 0.185 | **0.183** |
| J = 0.75 x (cap - high) | 100 %, 0.253 | 92 %, 0.248 | 39 %, 0.132 | 38 %, 0.131 | 0.131 |
| J = cap - high (bid cap) | 100 %, 0 | 94 %, 0 | 51 %, 0 | 50 %, 0 | 0 |

- A fixed J is lost to a learner (10 % wins) and, at high prices, even to plain +2 % snipers (3000 is tiny next to 2 M).
- A share of our own headroom cannot be copied: the cap is private, so the observed jumps look arbitrary from outside.
- 0.5 has the best worst case (max-min surplus). A component proportional to the price (b x high) changed nothing.

**Change.** Param `snipe_jump_headroom` (live runtime, sniper): last-shot J = max(drawn J, headroom x (cap - high)).
Default 0 = old rule; champion (and the value bidder, which inherits it) use 0.5. The policy floors stay
(final_frac_target 0.5 x cap is already below the new shot; must-win stays 1.0 x cap).

**Limits.** A model, not a measured game: it assumes one other shooter per round and caps that are true values.
Paying more per store (vs plain snipers) is the price of not losing stores; the real check is a live A/B at 1x.
