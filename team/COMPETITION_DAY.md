# Competition-day checklist (task I5, owner IOAN_REGELE)

Goal: three clean rounds. One DNQ (no store) or one crashed bot costs more than any strategy gain:
combined standings sort by the **worst classification across rounds** first (GAME_MANUAL "FINISHED").

## Saturday evening (freeze)

- [ ] Pick the bot: `workflow/champion.json` — today combo A, the C++ bot `spicebot_cpp` + `auction_a1`
      (`"runtime": "cpp"`). Replace it only with a candidate that has an **ACCEPT** from `arena.evaluate` on the
      20-seat scenarios. Note: the A/A test (`workflow/reports/league-py-champion-*`) showed ±11% noise per
      scenario with 4 games — prefer the bot with more games behind it.
- [ ] Tag the frozen commit: `git tag comp-freeze && git push origin comp-freeze`. No code changes after
      this except a tested hotfix (Battlecode lesson: last-minute changes lose tournaments).
- [ ] On the competition laptop **and** a backup laptop: fresh clone at a short path
      (`C:\dev\SpiceRush`), `git checkout comp-freeze`, `bash scripts/setup-tools.sh`,
      `bash scripts/build-server.sh`, `cd bots && uv sync`, and the C++ champion:
      `cmake -S engine -B engine/build && cmake --build engine/build -j 8 --target spicebot_cpp`.
- [ ] Local dress rehearsal on each laptop: `PORT=8080 bash scripts/run-server.sh`, then
      `uv run python -m arena.preflight` (ALL GREEN), then the champion itself against the local server
      (`bash scripts/run-champion.sh --server http://localhost:8080 --api-key alpha-key-0000000100000000000000`
      in a game started from the admin page) and one full 20-bot game in the Simulation Dashboard
      (README §8b, default "Competition day" settings): no bot may show "crashed" or "⚠ old build".
- [ ] Laptop: power plan "never sleep", charger, wired network if possible, Windows Update paused,
      antivirus not scanning the repo folder.

## Sunday morning (production URL announced)

- [ ] Write down: production URL, our API key (keep it out of files and chat), round times, and any
      announced settings (playingTicks, tick interval, demand/rating values).
- [ ] PowerShell: `$env:SPICE_API_KEY = '<key>'`; Git Bash: `export SPICE_API_KEY='<key>'`.
- [ ] `cd bots; uv run python -m arena.preflight --server <URL>` → **ALL GREEN**.
      Latency p90 > 250 ms → increase the sniper margin:
      `--params` with `"snipe_min_margin_ms": <2 x p90 + 50>` (add it to the champion params).
      Clock offset > 2 s → sync the Windows clock (Settings → Time → Sync now) and re-run.

## Before each round (in the LOBBY)

- [ ] `git status` clean, still on `comp-freeze`.
- [ ] Start the bot **before** the auction starts:
      `bash scripts/run-champion.sh --server <URL> --api-key "$SPICE_API_KEY"`
      - **https:// URL:** nothing extra to do. The C++ bot has no OpenSSL, so run-champion.sh starts
        `scripts/tls_tunnel.py` (plain 127.0.0.1:18443 -> TLS to the server, system CA store, SNI) and passes
        `--host-header`. Tested end to end 2026-12-05 (4-bot match, 24/36 snipes accepted, 0 errors, ~4 ms RTT
        on kept-alive connections). If TLS inspection breaks verification: `TUNNEL_ARGS="--cafile <corp CA.pem>"`.
      - Exit code 2 = API key rejected (supervisor stops; fix the key). Any other non-zero exit = auto-restart.
      (+ `--playing-ticks N` only if the organizers announced it). Flight record: `runs/live/`.
- [ ] Confirm in the bot log: identified (team name), stream connected, phase LOBBY.

## During the round (hands off)

- [ ] Do not touch the keyboard/network. The bot reconnects by itself; watch the log only.
- [ ] If the process dies: restart the same command immediately (it resyncs: contracts, prices, phase).
      Late identification is allowed for roster teams; closed auction rounds do not reopen.
- [ ] If the laptop dies: start the bot on the backup laptop with the same key (one stream per key:
      the new one replaces the old).

## Between rounds (≈ the break)

- [ ] Save the round: copy `runs/live/` to `runs/live-round<N>/`; note our score and rank in
      `team/status/IOAN_REGELE.md`.
- [ ] Quick look: `uv run python -m arena.analyze runs/live-round<N>` — stores won and price paid,
      stockouts, leftover stock, errors. Change only if something is clearly broken, and only with a
      tested hotfix (pytest + one local match) — otherwise keep the freeze.

## After the last round

- [ ] Final scores of all three rounds + flight records → `docs/results/live/` for the pitch (I3).
- [ ] Stop the bot; `git tag comp-final`.

## Between rounds (10-15 min): review, decide, relaunch (X20)
Format: 3 scored rounds on 3 maps, net worth summed; between rounds we may edit → test → reconnect (`team/ORGANIZER_FACTS.md`).

1. Stop nothing yet — wait for FINISHED (the bot exits by itself; its record is in `runs/live/bot-*.jsonl`).
2. Review + what-if (about 1.5 min for 8 variants × 300 games at 500 ticks):
   ```
   cd bots
   uv run python -m learn.between_rounds ../runs/live/bot-<this round>.jsonl --round <1|2> --next-ticks <next T>
   ```
   It prints map / teams / length / what the bot learned (demand, elasticity, penalty) / auction / our rank, then
   each variation of the champion vs the champion on the same games (half sniper, half mixed auctions, 20 teams).
   `A_again` (the champion with a 1-credit jump change) is the noise floor. `--summary-only` for the summary alone;
   `--games 600` if there is time.
3. Decide (humans): it says KEEP or SWITCH to '<variant>' and never switches by itself. A switch needs the gate
   (median ≥ +1.5 %, CI above 1, no extra zero-store games) AND to clear the noise floor. Main lever: `carry-over`
   (play_dpc / play_k / play_penalty_pct = what round N taught us) — only useful if the organizers keep the hidden
   settings between rounds. Test run (practice record, 500 ticks): every variant ≤ the champion → KEEP.
4. Relaunch (the game-length flag follows the team's decision on `--playing-ticks`, see the board's open items):
   - keep:   `bash scripts/run-champion.sh --server <URL> --api-key "$SPICE_API_KEY" --playing-ticks <T>`
   - switch: `CHAMPION_FILE=runs/between/<run>/champion_candidate.json bash scripts/run-champion.sh --server <URL> --api-key "$SPICE_API_KEY" --playing-ticks <T>`
   (`workflow/champion.json` is not changed; the candidate file is a copy with the variant's params.)
5. Confirm the bot is in the LOBBY before the next round starts (log line "sync ... phase LOBBY").
