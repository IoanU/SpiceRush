# Linux check of the competition bot (MATEI, 2026-12-05, Arch Linux, zsh)

Fresh `git pull` (2f8c7dd), rebuilt engine + `spicebot_cpp` (Ninja), Java server (`build-server.sh`).

| check | result |
|---|---|
| `ctest` | 14/14 |
| `pytest` | 97 passed (90 + 7 new referee-rule tests) |
| 20-seat match, `final20-s1.zip`, 500 ticks x 500 ms, 2 x champion (cpp `auction_a1`, champion.json params) + 2 x each C++ zoo bot + 6 x cpp baseline | FINISHED, 0 errors in all 20 bot logs, 0 crashes, champion 2 stores in both seats; lobby sync `topology: true` (40 stores, 13 zones) |
| HTTPS: `run-champion.sh --server https://localhost:8443` (self-signed TLS front -> local server, `TUNNEL_ARGS="--cafile cert.pem"`) | `tls_tunnel.py` started by the script, identified in LOBBY, 8-team 60-tick match FINISHED rank 1, 2 stores, the only 4xx = the intended tick-1 contract-cap probe |
| `arena.preflight` (http://127.0.0.1:8080 and https://localhost:8443 with `SSL_CERT_FILE`) | ALL GREEN both (p90 2.9 ms, clock +4 ms) |

Gotcha: the server rejects `--tick-ms` < 500 (`tickIntervalMs must be at least 500`).

## Finding from the 20-seat match (one game, direction only)
Champion seats ranked 9 and 11, all six C++ baseline seats 2-7. Not the auction (every store went for 1-5
credits under last-second bidding; population shares comparable) and not pricing level (median 42 for all).
Cause: **rating death spiral**. Our Store 24 shares Zone 07 with a `zoo_undercut` store selling at 25 while we
sell at 43; the per-zone price term (`(zone avg - our price) / avg x 0.05`, sales-weighted) takes rating every
tick although the shelf is full (fulfilment fine), 2.96 -> 0.5 by tick ~250; the low rating also loses the
store's customers in its other zone (Zone 02). A baseline seat (Sigma, Store 53) suffered the same -> a shared
weakness of the P1 pricing rule, not of A's auction. Rivals' prices are hidden, but our own rating is visible:
"rating falls while fulfilment is ~1" is a direct signal that we are above the zone average.
