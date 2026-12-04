# Competition situations → what they predict for Spice Rush → what we tested

Each item: plain-language sentence first, then the evidence. ★ = good to show the audience.
Checked against `docs/results/LOOP/hypotheses.jsonl` (X, 20:30). Test bed: `bots/learn/loop_final.py` / `final_field.py` (20 teams, ~40 stores, 2/team, SEQUENTIAL, 500 ticks
unless stated, hidden settings sampled, zoo rivals). Ratios = score / champion median in the same game.

- **★ Long horizon pays for rating** (Power TAC: TacTex looked ahead when pricing [PTAC-13]; "Harvesting
  Ratings", Management Science 2024; Vanin: low prices as a reputation investment).
  In a long game, a slightly lower price buys rating that keeps paying. Prediction: price below the myopic
  optimum when the game is long. Test: discount of 4 credits only when the known horizon ≥ 300 ticks
  (`price_discount_long`): median vs A at 500 ticks +23 % (tuning seeds), +8.4 % and +13.3 % (two fresh seed
  blocks, 300 games each); neutral at 50 and 150 ticks. Discounts 3/6 (long only) and 2/6/9 (always on) are worse;
  a discount at every game length hurts short games (50 ticks: 1.36 → 1.11–1.31); pricing *above* the optimum
  loses 11 % (+2) and 33 % (+5) vs A.
- **★ Cash, not store value, is the limit** (TAC SCM day-0 procurement rush [DM-VAL]; budget-constrained
  sequential auctions [AFTERNOON]). Raising the bid-time game-length guess from 50 to 500 halves the score
  (0.94M vs 1.70M mean, 1.1 vs 2.0 stores won): bidding near the whole balance leaves no working capital.
  Keep the guess at 50; the tick-1 contract-cap probe reveals the real length.
- **Prices fall in later rounds of sequential auctions with budgets** [AFTERNOON]. Prediction: waiting pays.
  With 40 stores for 40 team slots it does not: waiting (`a1_wait` 0.5) lost 3 % per game.
- **Many teams compete for supplier capacity** (TAC SCM procurement). Prediction: paying for queue priority
  pays. Premium cap 6 (was 3): +2.7 % on fresh seeds (weak); cap 10 overpays.
- **★ Simple robust strategies win** (ANAC: MiCRO; IMC Prosperity: pick flat robust regions; Battlecode /
  Halite: overfitting to self-play and last-minute changes). The strict loop rejected 26 of 27 tweaks and
  both big tuning wins (+5.8 %, +3.4 %) vanished on fresh seeds — evidence we chose robustness over noise.
- **Rating before the first delivery** (our C001: +4.9 % in 50-tick games). Prediction: holding the price at
  the max until stock arrives pays more in 500-tick games. It did not: +0.0 % on fresh seeds.
- **★ Never DNQ** (slides: standings sum the three rounds; one zero-store round dominates). Must-win guard:
  0 zero-store games in every variant tested; moving the guard earlier/later loses.
- **Late sniping is an equilibrium with a hard close** [ROTH]. Our live bots bid at the deadline. Measured on
  localhost (true offset ≈ 0): the C++ sniper's server-clock offset estimate is 7 ms vs 47–480 ms for the Python
  sniper → the C++ bot (now the champion) times its last bid more precisely. In the sim, a sniper-regime
  emulation matched live within 0.3 pp (+2.7 % sim vs +3.0 % live, MATEI M7).
- **Tacit collusion in duopolies** (cwiBroker, Calvano 2020). Not testable: rival prices are hidden in the
  final and our zones are not duopolies.

Sources: SOURCES.md tags, plus [Harvesting Ratings (Management Science)](https://pubsonline.informs.org/doi/full/10.1287/mnsc.2024.06335),
[Reputation and Pricing Dynamics in Online Markets](https://arxiv.org/pdf/2103.16100),
[Vanin, Competition, Reputation and Cheating](https://www.eco.uc3m.es/docencia/MicroReadingGroup/Michelangelo.pdf),
[TacTex'13](https://www.cs.utexas.edu/~pstone/Papers/bib2html-links/AAAI14-urieli.pdf),
[cwiBroker](https://ir.cwi.nl/pub/22392/10.1007_978-3-319-13218-1_8.pdf).
