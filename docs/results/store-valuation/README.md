# Store valuation from data (2026-12-05): how good is the mechanics formula, and what can data add?

**Question.** The auction values a store with an analytic formula (A1: customers -> willing demand -> optimal
margin, shelf cap, x (T - 2), competition expected from scarcity). Is a formula derived from simulated data,
including the hidden map / game parameters, better?

**Data** (`gen_data.py`, 30 000 sim games, ascending model = cap auction): players 12-20, 2-3 stores per player,
generated maps with their hidden generator parameters (new engine op `generate_map_gen`: the same map as
`generate_map` + the parameters drawn for it), sampled hidden game settings, random lineups (>= half our-PLAYING
bots). Target: `store_profit`, the store's exact contribution to its owner's final score. 675 456 stores owned by
our-PLAYING seats (`features.py`); split by game, 30 % held out. Within-game Spearman = how well a model orders
the stores of one game (what selection and the value-relative cap use).

## 1. What can be predicted (held-out, `fit.py`)

| Model | R2 | within-game |
|---|---|---|
| mechanics value, prior dpc / k, scarcity q (what the bot computes) | 0.478 | 0.749 |
| gradient-boosted trees on every auction-time feature (upper bound) | 0.495 | 0.754 |
| power-law formula found by LassoCV over 16 factors (auction-time) | 0.498 | 0.754 |
| mechanics value with the TRUE hidden dpc / k | 0.705 | 0.749 |
| trees + hidden map / game parameters (upper bound) | 0.733 | 0.754 |
| mechanics value with the true final competition | 0.896 | **0.902** |

* The mechanics formula is already at the limit of what auction-time information explains: trees and an
  automatic formula search add +0.02 R2 and +0.005 ordering.
* The hidden settings move the absolute value a lot (R2 0.48 -> 0.71) but not the ordering (0.749 -> 0.749):
  dpc and k scale every store of a game alike. They matter for HOW MUCH to pay (budget, must-win), not for WHICH
  store; the value-relative cap (`cap_rel_gamma`) cancels them.
* The only lever for ordering is the competition each store will face (0.75 -> 0.90).

## 2. Expected competition (`competition.py`)

Only 72 % of the stores get an owner, but which ones stay unsold barely depends on their value (owned 68 % in the
weakest quarter, 83 % in the best). Learned logistic P(sold) (1.2M stores):
`logit = -2.416 - 1.893 pct + 2.399 pct^2 + 3.072 q + 0.285 pct q + 0.301 zones - 0.032 members + 0.031 ln v`.

| Competition estimate at the store's auction | R2 | within-game |
|---|---|---|
| static: every store at its learned P | 0.482 | 0.758 |
| earlier stores known + static scarcity q for later ones | 0.536 | 0.799 |
| **earlier stores known + dynamic q_t (= what A1 does)** | 0.541 | **0.802** |
| earlier stores known + learned P for later ones | 0.549 | 0.816 |
| true final owners | 0.896 | 0.902 |

## 3. In games (`field_asc.py`, game-4-like field, 600 paired games, seeds 1.3M+)

`a1_learned_p` (new A1 param, default off: a not-yet-auctioned rival store counts as P(sold) instead of q):

| | median | p10 | better |
|---|---|---|---|
| Value bidder + learned P vs Value bidder | 0.990 [0.985, 0.997] | 0.81 | 42 % |
| same, 9 rival copies | 0.865 | 0.54 | 30 % |
| champion + learned P vs champion | 1.029 | 0.78 | 57 % |

**Conclusion.** Not adopted. Against the bot's own dynamic scarcity the learned P adds +0.014 ordering offline and
loses in games (it uses a static scarcity and drops the bot's q_t as the auction unfolds). The analytic
valuation is close to the limit of what can be known at auction time; what remains (0.80 -> 0.90) is which
stores rivals end up owning, which the map does not tell. Possible next step: refit P(sold) on the auction state
at each moment (q_t, rounds left, free slots) instead of static map features.

Scripts (run from `bots/` with numpy + scikit-learn): `gen_data.py OUT.jsonl GAMES`, `features.py data.jsonl
features.npz`, `fit.py features.npz`, `competition.py data.jsonl features.npz`.
