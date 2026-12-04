# Evaluation league-py-champion

**Decision: REJECT** — mean median gain +2.05%

- candidate: `py:baseline:{"hold_price_until_stock":true}` (working-tree)
- champion: `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true}` (043b96d4085f)
- zoo: -; games per scenario: 4

Research rotation: `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true,"reserve_cash":35000,"value_haircut":0.28}`, `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true,"price_discount":4}`, `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true,"max_supplier_premium":7,"stock_buffer_frac":0.35}`, `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true,"must_win_cap_frac":0.8,"must_win_rounds_left":6}`

Defending elite: `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true,"max_supplier_premium":7,"stock_buffer_frac":0.35}`, `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true,"reserve_cash":35000,"value_haircut":0.28}`

| Eligible opponent | Mean scenario score ratio |
|---|---:|
| `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true,"max_supplier_premium":7,"stock_buffer_frac":0.35}` | 1.044 |
| `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true}` | 1.000 |
| `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true,"reserve_cash":35000,"value_haircut":0.28}` | 0.941 |
| `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true,"price_discount":4}` | 0.906 |
| `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true,"must_win_cap_frac":0.8,"must_win_rounds_left":6}` | 0.863 |

Next elite: `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true,"max_supplier_premium":7,"stock_buffer_frac":0.35}`, `py@043b96d4085f1e50b3b6c2630549302f95564e74:baseline:{"hold_price_until_stock":true}`

Reasons:
- scenario hidden-70: median ratio 0.890

| scenario | cand median | champ median | ratio | cand min | champ min | zero-store c/h | errors c/h |
|---|---|---|---|---|---|---|---|
| default-50 | 223492 | 211554 | 1.056 | 171743 | 169786 | 0/0 | 0/0 |
| hidden-70 | 215357 | 242110 | 0.890 | 161582 | 176942 | 0/0 | 0/0 |
| parallel-60 | 316482 | 283706 | 1.116 | 243962 | 221581 | 0/0 | 0/0 |

Run directories (on the evaluator's machine, git-ignored):
- runs/20261204-153334-league-py-champion-default-50-g0
- runs/20261204-153502-league-py-champion-default-50-g1
- runs/20261204-153628-league-py-champion-default-50-g2
- runs/20261204-153755-league-py-champion-default-50-g3
- runs/20261204-153922-league-py-champion-hidden-70-g0
- runs/20261204-154059-league-py-champion-hidden-70-g1
- runs/20261204-154235-league-py-champion-hidden-70-g2
- runs/20261204-154413-league-py-champion-hidden-70-g3
- runs/20261204-154550-league-py-champion-parallel-60-g0
- runs/20261204-154655-league-py-champion-parallel-60-g1
- runs/20261204-154800-league-py-champion-parallel-60-g2
- runs/20261204-154905-league-py-champion-parallel-60-g3
