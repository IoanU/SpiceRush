---
name: spicerush-bot-development
description: Dezvoltă și validează boți SpiceRush, inclusiv rolul IOAN_REGELE. Folosește pentru serverul Java local, runtime-ul C++, arena Python, diagnosticarea meciurilor și comparația cu botul campion.
---

# SpiceRush bot development

## Orientare

Checkout-ul lui Ioan este `C:\Users\ioan\Documents\Codex\SpiceRush`. Verifică ramura cu `git status -sb`. Pentru sarcina curentă citește cel mai recent handoff pentru IOAN_REGELE, dacă există, apoi `team/status/`, `team/PLAN.md` și `team/ADR.md`. Planul descrie și funcții viitoare. Confirmă politicile efectiv înregistrate în `engine/policies/registry.cpp` și opțiunile din `engine/bot/main.cpp`.

## Server local rapid pe Windows

Din PowerShell 7, din checkout-ul SpiceRush, setează o dată pentru sesiunea de lucru:

```powershell
$repo = (git rev-parse --show-toplevel)
$server = Join-Path $repo '.agents/skills/spicerush-bot-development/scripts/server.ps1'
$port = 18084
$url = "http://127.0.0.1:$port"
Set-Location $repo
& $server start -Repo $repo -Port $port
```

`start` folosește direct JDK-ul din `.tools` și JAR-ul din `game-server/target`. Întoarce URL-ul și PID-ul când `/health` raportează `UP`. O a doua pornire reutilizează procesul pentru același checkout și port. Poți rula mai multe meciuri succesive pe aceeași instanță. `arena.match` anulează jocurile active de pe server la începutul fiecărui meci, deci dă fiecărei evaluări simultane un port dedicat. Un server pornit manual sau de alt checkout apare ca `OCCUPIED`. Folosește alt port pentru o sesiune paralelă.

```powershell
& $server status -Repo $repo -Port $port
Get-Content "$repo\runs\ioan-server-$port\server.out" -Tail 30
& $server stop -Repo $repo -Port $port
```

Oprește instanța după ultimul meci sau când ai nevoie de o bază H2 curată. Oprirea pierde starea în memorie. Fișierele meciurilor rămân în `runs/`. Dacă serverul a fost pornit în foreground cu `scripts/run-server.sh`, oprește-l cu Ctrl+C în terminalul lui. Pe Linux, din rădăcina repo-ului, `PORT=18084 bash scripts/run-server.sh` pornește serverul local.

## Setup și build incremental

- Checkout pregătit: folosește direct `bots/.venv/Scripts/python.exe`. Din `bots/`, verifică `.\.venv\Scripts\python.exe -c "import arena.match, arena.evaluate"`. Dacă mediul lipsește ori dependențele s-au schimbat, rulează din rădăcină `.\.tools\uv\uv.exe sync --project bots --locked`. Adaugă `--group ml` pentru antrenare sau analiză care folosește acele biblioteci.
- Checkout nou pe Windows: în Git Bash, din rădăcină, `bash scripts/setup-tools.sh` instalează toolchain-ul portabil. `bash scripts/build-server.sh` construiește JAR-ul. Recompilează-l dacă s-au schimbat sursele Java, resursele sau configurația Maven. Repornește instanța pentru a încărca noul JAR.
- Prima configurare C++ pe laptopul lui Ioan: `cmake -S engine -B engine/build -G Ninja` cu MinGW în PATH. Dacă există `engine/build/CMakeCache.txt` valid pentru acest checkout, păstrează generatorul existent. După mutarea repo-ului, dacă CMake raportează un cache cu vechea cale, redenumește directorul de build și configurează din nou în `engine/build`.
- Pentru un meci, `cmake --build engine/build --target spicebot_cpp -j 6` actualizează executabilul folosit de arena. Pentru suita completă, rulează `cmake --build engine/build -j 6`, apoi `ctest --test-dir engine/build --output-on-failure`. Comenzile pornesc din rădăcină.

## Alege testul după întrebare

Rulează comenzile Python din `bots/`. Folosește același `$url` ca la pornire.

```powershell
Set-Location "$repo\bots"
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pytest -q
& $python -m arena.match --server $url --bots cpp:fixed py:baseline --auction-strategy ZONE_PARALLEL --ticks 10 --round-s 1 --label ioan-smoke
```

- **Corectitudine locală.** Pentru o formulă, un parser sau o tranziție de stare, rulează întâi fișierul pytest relevant sau `ctest -R <nume>` în directorul de build. Niciuna dintre suitele unitare nu cere o repornire a serverului.
- **Integrare live.** În directorul indicat de smoke match, verifică `summary.json` pentru `FINISHED`, echipele și magazinele, apoi înregistrarea JSONL a botului pentru evenimentul final. Pentru un defect la licitație, compară evenimentele de deschidere/închidere, decizia de ofertă și proprietarul acordat de server. Pentru venit mic, urmărește cantitatea livrată, prețul, vânzările și ratingul de la primul tick divergent. Regulile sunt în `docs/GAME_MANUAL.md`; implementarea autoritativă este în `game-server/`.
- **Diagnostic comparativ.** Pentru un semnal rapid, folosește comanda evaluatorului de mai jos cu `--only default-50 --games 1` și o etichetă distinctă. Rezultatul descrie acel scenariu. Inspectează logurile înainte de o suită lungă.
- **Comparație cu campionul.** Citește `workflow/champion.json` și `workflow/scenarios.json`. Înlocuiește `cpp:fixed` cu politica testată. `arena.evaluate` încarcă referința și parametrii campionului, rotește locurile și aplică pragurile din repo. Implicit rulează patru meciuri per scenariu. Folosește o singură instanță de evaluator per server și lasă jocurile să termine.

```powershell
& $python -m arena.evaluate --candidate cpp:fixed --server $url --label ioan-fixed
```

Pentru un card existent, folosește `--card Cxxx --candidate cpp:<politica>`. Fără candidatul explicit, modul card construiește o specificație Python. Politicile C++ se lansează din binarul local; consemnează commit-ul și eventualele modificări locale. Pentru comparații între versiuni Python folosește `py@<ref>:<strategie>`. Opțiunea `--tell-bots` dezvăluie durata jocului și este utilă doar pentru experimente care cer asta.

## Dovezi și reluare

Evaluatorul scrie Markdown și JSON în `workflow/reports/`. Verifică existența raportului și verdictul. Codurile 0, 1 și 2 însoțesc respectiv ACCEPT, REJECT și INCONCLUSIVE când există un raport complet. O eroare de pornire poate de asemenea întoarce codul 1. Verifică numărul de jocuri terminate, scorurile mediane pe scenariu, locurile fără magazine, erorile și logurile de final. La reluare caută rapoartele și instanțele active înainte de a porni alt job. Pentru proiect, actualizează statusul rolului și salvează rezultatele reutilizabile în `docs/results/<id>/`. Distinge între un runtime care duce meciul la capăt și o strategie care câștigă la scor.

## Lotul de adversari pentru boți noi

Pentru a compara un bot nou cu campionul, rulează `arena.evaluate` din `bots/`. Arena încarcă automat lotul comun. Cele opt locuri standard sunt două pentru candidat, două pentru campion, două pentru profiluri de cercetare care se rotesc și două pentru adversarii clasați cel mai bine. Dacă ai clonat repo-ul cu `--depth`, descarcă istoricul Git înainte de evaluare (`git fetch --unshallow origin`).

```powershell
& $python -m arena.opponents
$rival = & $python -m arena.opponents --bot rating_investor
& $python -m arena.match --server $url --bots cpp:baseline $rival --label ioan-rating
& $python -m arena.evaluate --candidate 'cpp@HEAD:baseline:{"hold_price_until_stock":true}' --server $url --label ioan-baseline
```

`workflow/opponents.json` descrie variantele de strategie Python și mecanicile din `docs/research/IDEAS_DOSSIER.md` care au motivat parametrii. `cash_guard` protejează numerarul la licitație, `rating_investor` reduce prețul, `supply_pressure` mărește stocul tampon și prima maximă oferită furnizorului, iar `last_call` escaladează mai devreme când încă nu are magazin.

După o evaluare completă cu campionul configurat, toate scenariile standard, cel puțin patru jocuri per scenariu și fără adversari suplimentari, evaluatorul clasifică boții versionați după media rapoartelor dintre scorurile mediane proprii și cele ale campionului pe scenariu. Verifică toate scenariile, erorile și participările fără magazin. Următoarea evaluare preia automat cele două versiuni selectate din rapoartele JSON. Dacă sunt prea puține versiuni eligibile, păstrează ocupanți existenți pentru completare. Un test scurt lasă lotul intact. Promovarea în lot și promovarea drept campion au criterii separate.

Păstrează raportul JSON împreună cu Markdown în `workflow/reports/` când publici rezultatele. Pentru un adversar selectat de pe o ramură experimentală, păstrează commit-ul accesibil echipei printr-o ramură, un tag sau istoricul de pe main. Comanda `arena.opponents` arată lotul pe care checkout-ul îl poate reproduce. `py@<ref>` și `cpp@<ref>` rulează sursele din commit. Binarele C++ compilate se reutilizează în `runs/.cpp-snapshots/`.
