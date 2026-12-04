"""Final-like field (organizers 2026-12-04, team/ORGANIZER_FACTS.md): 20 teams, ~40 stores, 2/team, SEQUENTIAL,
sampled hidden settings, 15 of our seats (rotating variants) + 5 zoo seats; score / champion median per game.

    uv run --project bots python bots/learn/final_field.py '{"name": {"name": "auction_a1", "params": {...}}}' GAMES TICKS
    OFF=50000 ...   # fresh seeds for validation (tuning used OFF=0)
"""
import sys, json, statistics as st, time
sys.path.insert(0, 'bots'); from sim import engine as E
A = json.load(open('docs/results/M7/m7a_confirm.json'))['params']
C = json.load(open('docs/results/M7/robust_regimes.json'))['safe_params']
POL = {'champion': {'name': 'baseline'}, 'A': {'name': 'auction_a1', 'params': A}, 'C': {'name': 'baseline', 'params': C}}
EXTRA = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
POL.update({k: v for k, v in EXTRA.items()})
ZOO = ['zoo_aggressive', 'zoo_passive', 'zoo_undercut', 'zoo_premium', 'zoo_go', 'zoo_random']
names = list(POL); res = {k: [] for k in names}; zoo = []
OFF = int(__import__('os').environ.get('OFF', '0'))
G = int(sys.argv[2]) if len(sys.argv) > 2 else 30; ticks = int(sys.argv[3]) if len(sys.argv) > 3 else 500
t0 = time.time()
for g in range(G):
    s = E.eval_kernel({'op': 'sample_settings', 'seed': OFF + 7000 + g})
    settings = {'playing_ticks': ticks, 'n_teams': 20, 'max_stores_per_team': 2, 'auction': 'SEQUENTIAL',
                'demand_per_customer': s['demand_per_customer'], 'elasticity_k': s['elasticity_k'],
                'cancel_penalty_pct': s['cancel_penalty_pct'], 'initial_rating': s['initial_rating']}
    n_ours = 20 - 5
    seats = [names[(i + g) % len(names)] for i in range(n_ours)] + ['zoo'] * 5
    pols = [POL[k] for k in seats[:n_ours]] + [{'name': ZOO[(g + j) % len(ZOO)]} for j in range(5)]
    r = E.run_one({'map': {'generate': OFF + 9000 + g, 'players': 13}, 'settings': settings, 'policies': pols, 'seed': g})
    base = st.median([sc for k, sc in zip(seats, r['scores']) if k == 'champion'] or [1])
    for k, sc in zip(seats, r['scores']):
        (zoo if k == 'zoo' else res[k]).append(sc / base)
print(f'{G} games, {ticks} ticks, {time.time()-t0:.0f}s  (score / champion median in the same game)')
for k in names + ['zoo']:
    v = sorted(res.get(k, zoo) if k != 'zoo' else zoo)
    print(f'{k:>10}: median {st.median(v):.3f} mean {st.mean(v):.3f} p10 {v[len(v)//10]:.3f}  n={len(v)}')
