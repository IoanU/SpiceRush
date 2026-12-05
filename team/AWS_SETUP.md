# AWS setup — LATER phase (local first)

Do **not** start here. Everything runs locally first (20 cores on X's laptop). Move to AWS only once
the engine, the batch runner and the learning loop work end to end locally. This guide follows the
`neuromorphic-gestures/deploy` pattern: `setup.sh` on the server, and `push.sh`/`pull.sh` that move
files with ssh + tar. A git-ignored `server.env` holds `HOST` and `KEY`.

## 1. When to use AWS

| Run on AWS | Stays local |
|---|---|
| Big `spicesim` batches (≥ 1M games, map × settings sweeps) | **The live bot on competition day.** It runs on our laptop by the rules, and the RTT to the organizers' server matters. |
| Optuna / CMA-ES self-improvement studies that run for hours | Real-server evaluation (`arena.evaluate` with the Java game server) |
| LightGBM / XGBoost training on 100k+ game shards, NN arm sweeps | Development, unit tests, small batches |

Rule: AWS is a throughput box. Results come back as files (`data/sims/**`, `team/hypotheses.jsonl`
summaries). Nothing on AWS is the source of truth; git is.

## 2. Path A — X reuses the existing account and instance (neuromorphic-gestures)

The instance already runs the paper-trading services (`paper*.service`, `watchdog`, timers).
**Do not touch them.** SpiceRush gets its own folder and its own env file:

```bash
# laptop, in the SpiceRush repo
mkdir -p deploy/aws
cat > deploy/aws/server.env <<'EOF'      # git-ignored (add deploy/aws/server.env to .gitignore)
HOST=ubuntu@<EXISTING_INSTANCE_IP>
KEY=<PATH_TO_EXISTING_KEY.pem>           # same key as neuromorphic-gestures, kept OUTSIDE both repos
EOF
. deploy/aws/server.env && ssh -i "$KEY" "$HOST" 'mkdir -p ~/spicerush && nproc && free -h && systemctl list-units --type=service --state=running | grep -E "paper|watchdog|live"'
```

**Capacity warning.** A `t4g.small` has 2 vCPU and 2 GB RAM, and it is shared with the traders.
A spicesim batch with `--threads 2` would starve them. Options:
1. Run batches with `nice -n 19` and `--threads 1`. This is a smoke test only.
2. **Resize** (console: EC2 → instance → *Stop* → *Actions → Instance settings → Change instance
   type* → e.g. `c7g.2xlarge` → *Start*). The traders are down while the instance is stopped. The
   public IP changes unless it has an Elastic IP, so update `server.env` in both repos. Resize back
   afterwards, because cost runs while it is big.
3. **Better: a temporary second instance** in the same account (Path B steps 4–7). It does not touch
   the traders. Terminate it when the batch is done.

**arm64 (Graviton) build notes:** use `cmake -S engine -B engine/build -DCMAKE_BUILD_TYPE=Release`.
The `-static` link is MinGW-only (CMake applies it only `if(MINGW)`), and plain dynamic linking is
fine on Linux. Use `-O3 -mcpu=native` instead of `-march=native` on aarch64. `uv` installs Python
3.13, and lightgbm, xgboost, numpy and pyarrow all ship aarch64 wheels. torch CPU wheels exist too
and are large, so install the `nn` group only if needed.

## 3. Path B — MATEI / IOAN_REGELE: new account and project

1. **Account.** Pick one:
   - *Free tier:* sign up at aws.amazon.com with a card. New accounts get free-tier credits; check
     the current offer.
   - *University (AWS Academy Learner Lab):* log in through the course link and press **Start Lab**
     first. Every session has a time limit (~4 h): instances stop when it ends and must be restarted.
     The credits are fixed (e.g. $100) and gone when spent. Regions are usually limited to
     `us-east-1`/`us-west-2`, and some instance types are blocked (big ones, sometimes spot). The
     temporary credentials (`AWS details` → CLI) **rotate every session**: never save them in files.
     Use the lab's `vockey` key pair (download `labsuser.pem`).
2. **Budget alarm first.** Billing → Budgets → *Create budget* → monthly cost budget, e.g. $10,
   with an email alert at 50% / 80% / 100%. Learner Lab shows the credits left on its page instead.
3. **Region.** Pick one close to you (e.g. `eu-central-1` Frankfurt or `eu-north-1`
   Stockholm), or the lab's allowed region.
4. **Key pair.** EC2 → Key Pairs → *Create* (ED25519, `.pem`). Store it outside every repo, e.g.
   `~/.ssh/spicerush.pem`, then run `chmod 600 ~/.ssh/spicerush.pem`.
5. **Security group.** Allow inbound SSH (22) **from My IP only**. Nothing else is needed: results
   come back over ssh.
6. **Launch an instance.** Ubuntu Server 24.04 LTS. Pick the type by the job:
   - `t4g.small`/`t4g.medium` (arm64, free-tier eligible): setup and smoke tests.
   - `c7g.4xlarge` (16 vCPU arm64) or `c7i.4xlarge` (x86): batches and training.
   - **Spot** (*Advanced → Purchasing option → Spot*): about 60–70% cheaper for batches. It can be
     interrupted, which is fine because the runner resumes from its shards.
   - 30 GB gp3 disk.
7. **ssh config** (laptop, `~/.ssh/config`):
   ```
   Host spicerush-aws
     HostName <PUBLIC_IP>
     User ubuntu
     IdentityFile ~/.ssh/spicerush.pem
   ```
   Then create the env file: `printf 'HOST=spicerush-aws\nKEY=%s\n' ~/.ssh/spicerush.pem > deploy/aws/server.env`
8. **Repo access.** Either sync with `push.sh` (simplest: no GitHub credentials on the box), or
   clone with a **fine-grained GitHub token** (read-only *Contents* on `IoanU/SpiceRush` only, short
   expiry) or a read-only **deploy key**:
   `git clone https://<TOKEN>@github.com/IoanU/SpiceRush.git ~/spicerush`, then
   `git -C ~/spicerush remote set-url origin https://github.com/IoanU/SpiceRush.git` so the token
   is not left in `.git/config`.
9. Run `bash deploy/aws/push.sh`, then on the server `bash ~/spicerush/deploy/aws/setup.sh`.

## 4. Common scripts (proposed `deploy/aws/`)

**`setup.sh`** (runs ON the server, once):
```bash
#!/usr/bin/env bash
set -euo pipefail
cd ~/spicerush
sudo apt-get update -qq && sudo apt-get install -y -qq build-essential cmake tmux git curl
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
(cd bots && uv sync --group ml)
CXXFLAGS="-O3 -mcpu=native" cmake -S engine -B engine/build -DCMAKE_BUILD_TYPE=Release
cmake --build engine/build -j"$(nproc)" && (cd engine/build && ctest --output-on-failure)
mkdir -p data/sims logs
echo "setup done. Nothing started."
```

**`push.sh`** (laptop → server: code only, never the data back over the server's):
```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."; . deploy/aws/server.env
git ls-files -z | tar czf - --null -T - | ssh -i "$KEY" "$HOST" 'mkdir -p ~/spicerush && tar xzf - -C ~/spicerush'
echo "pushed $(git rev-parse --short HEAD)"
```

**`pull.sh`** (server → laptop: results only):
```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."; . deploy/aws/server.env
mkdir -p data/aws
ssh -i "$KEY" "$HOST" 'cd ~/spicerush && tar czf - data/sims logs team/hypotheses.jsonl 2>/dev/null || true' \
  | tar xzf - -C data/aws
echo "pulled into data/aws/ ($(du -sh data/aws | cut -f1))"
```

**`run_batch.sh`** (on the server, in tmux so it survives ssh drops):
```bash
#!/usr/bin/env bash
# usage: bash deploy/aws/run_batch.sh <run-name> <games> [policies]
set -euo pipefail
cd ~/spicerush
RUN=$1; N=$2; POL=${3:-baseline,zoo_aggressive,zoo_passive,zoo_undercut}
T=$(( $(nproc) > 2 ? $(nproc) - 1 : 1 ))
nice -n 10 engine/build/spicesim --games "$N" --threads "$T" --policies "$POL" \
  --out "data/sims/$RUN" --seed "$(date +%s)" 2>&1 | tee "logs/$RUN.log"
```
Start it with `tmux new -d -s batch 'bash deploy/aws/run_batch.sh mc1 1000000'`. Watch it with
`tmux attach -t batch` and detach with `Ctrl-b d`. For multi-day Optuna studies, use a
`spicerush-improve.service` systemd unit (copy the `paper.service` pattern: `User=ubuntu`,
`WorkingDirectory=/home/ubuntu/spicerush`, `Restart=on-failure`, `Nice=10`). On the shared Path A
instance, add `CPUQuota=50%`.

**Cost control:** stop instances when idle (`aws ec2 stop-instances --instance-ids <ID>`, or from
the console). Disks still cost a little; terminate temporary instances. Use spot for batches. Keep
the budget alarm on. In Learner Lab, press **End Lab** when done.

**Security:**
- No secrets in the repo: `server.env`, `*.pem` and tokens stay git-ignored and outside the repo.
- SSH is open to your IP only. Update the security group when your IP changes; don't open it to
  `0.0.0.0/0`.
- Learner Lab credentials are temporary: export them only in the shell, and never commit them.
- The competition API key never goes to AWS (the live bot runs locally).

## 6. Ready-made scripts (X, 2026-12-04) — `deploy/aws/`

Needs only `deploy/aws/server.env` (git-ignored): `HOST=ubuntu@<ip>` and `KEY=<path to .pem>`.

```bash
bash deploy/aws/setup.sh                      # once: g++, cmake, tmux
bash deploy/aws/push.sh                       # git-tracked engine/ -> instance, Release build of spicesim
bash deploy/aws/run.sh cfg.json final-1m      # spicesim batch in tmux (resumable shards, all cores)
bash deploy/aws/pull.sh final-1m              # shards + manifest -> data/aws/final-1m (bots/sim/load.py)
```
Batch config format: `engine/src/batch.hpp` (example: `bots/viz/figures_x3.py final_like`). Shards are
deterministic per game number, so a run killed mid-way resumes with the same command.


## 7. Run on the existing instance (user decision 2026-12-05) — step by step
1. Laptop on the **phone hotspot** (office blocks SSH). Find its public IP: `curl -s https://api.ipify.org`.
2. AWS console → EC2 → Instances → the neuromorphic-gestures instance → *Security* tab → its security group →
   *Edit inbound rules* → *Add rule*: SSH, TCP 22, Source **My IP** → Save. (Re-do when the hotspot IP changes.)
3. Test: `bash deploy/aws/status.sh` → prints load, memory and the paper services (must stay `active`).
4. Once: `bash deploy/aws/setup.sh` (g++, cmake, tmux) → `bash deploy/aws/push.sh` (sources + Release build).
5. Jobs (configs are generated from workflow/champion.json): `python deploy/aws/make_jobs.py`, then e.g.
   `bash deploy/aws/run.sh deploy/aws/jobs/x19-paired-500.json x19-paired-500`
   (nice 19 + idle I/O, threads = CPUs − 1, so the traders keep priority; `THREADS=1` to be gentler).
6. Watch: `bash deploy/aws/status.sh x19-paired-500`. Results: `bash deploy/aws/pull.sh x19-paired-500` →
   `cd bots && uv run python -m learn.gates ../data/aws/x19-paired-500 A_disc A --base baseline`.
7. A 2-vCPU t4g.small does ~3 games/s on 1 thread → 100k games ≈ 9 h. For hours instead of nights: *Stop* →
   *Change instance type* (e.g. c7g.4xlarge) → *Start* (traders are down only while stopped), or a 2nd instance.
