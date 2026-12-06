# Strategiile din `docs/research/PLAN_STRATEGII_GA.md` + trial 3, testate pe Value bidder ++ (VB-07)

Baseline și referință: **VB-07 Value bidder ++** (`workflow/candidates/value_bidder_plus_plus.json`). Fiecare variantă
este VB-07 plus un overlay de parametri. Comparația e pereche: același meci (hartă, setări ascunse, locuri, seed),
jucat o dată cu varianta și o dată cu VB-07 în aceleași locuri. Metrica e „× VB-07", adică media geometrică a
raportului de scor. Seed-urile sunt noi în fiecare etapă.

**Rezultat: VB-08 „Value bidder ++ startup"** (`workflow/candidates/value_bidder_startup.json`) = VB-07 +
`startup_reserve` + `startup_short_d` 12 + `rr_ceiling` 4,9.

## Ce am implementat

- **Codul din trial 3** (Matei, commit 7624aad, cherry-pick): `startup_reserve` și `startup_short_d` (aprovizionare
  coordonată la pornire), `floor_only_contested`.
- **Portofoliu** (familia A din plan, nou, implicit oprit), în `engine/policies/baseline.cpp`, `single_cap`:
  - `premium_band_lo/hi`, `secondary_band_lo/hi`: rangul de valoare al magazinului printre cele încă nevândute
    (1 = cel mai bun) trebuie să cadă în bandă, pentru primul, respectiv al doilea magazin;
  - `premium_budget_share`: primul magazin primește cel mult această cotă din cash-ul cheltuibil;
  - `secondary_price_cap`: al doilea magazin costă cel mult această fracție din cash-ul de start;
  - fallback-urile din plan sunt respectate: în ultimele runde de first-pick, sub never-DNQ și la fallback-ul pentru
    al doilea magazin se acceptă orice magazin;
  - are test doctest.

## Screening (`screen.py`, 400 de meciuri × 2 câmpuri, 500 de tick-uri)

| Familie | Variantă | 20 echipe / 40 magazine | 12 echipe / 24 magazine | Verdict |
|---|---|---|---|---|
| L1 pornire | rezervă | ×1,012 | ×1,016 | trece |
| | contracte scurte 5 | ×0,989 | ×0,984 | respins (prea scurte) |
| | scurte 8 | ×1,010 | ×1,012 | trece |
| | rezervă + scurte 8 (Matei) | ×1,011 | ×1,014 | trece |
| | **rezervă + scurte 12** | **×1,016** | **×1,018** | **cea mai bună** |
| L3 portofoliu | premium 1–4 + ieftin 7–10 (plafon 15%) | ×0,922 | ×0,976 | respins |
| | premium 2–4 + ieftin 7–10 | ×0,910 | ×0,947 | respins |
| | un singur premium | ×0,693 | ×0,676 | respins |
| | două medii (rang 5–12) | ×0,899 | ×0,915 | respins |
| | buget 70% pe premium | ×0,984 | ×0,992 | respins |
| | al doilea magazin max 15% / 25% | ×0,928 / ×0,957 | ×0,948 / ×0,952 | respins |
| L4 rating | țintă 4,5 / **4,9** | ×0,996 / **×1,002** | ×0,995 / **×1,002** | 4,9 trece (mic) |
| | achiziție mai puternică (`rr_lambda` 2) | ×0,952 | ×0,971 | respins |
| | împinge media zonei (`rr_push` 0,5) | ×0,993 | ×0,997 | respins |
| | DEFEND oprit / endgame 10 tick-uri | ×1,000 / ×1,000 | ×1,001 / ×1,000 | neutru |
| aprovizionare | buffer 0,05 / 0,15 | ×0,992 / ×0,978 | ×0,995 / ×0,985 | respins (0,02 rămâne) |
| | marfă la prețul efectiv | ×1,000 | ×1,000 | identic (X25 o face deja) |

**Portofoliul observat în rularea recentă** („un singur premium" a câștigat acel joc) **nu se generalizează**: în
medie pierde 31% (vezi și 1.4 în plan). Selecția din VB-07 (limită relativă γ 1,5 + primul magazin după clienți +
selecție ×1,5) bate orice bandă fixă, chiar și când magazinele sunt puține (12/24).

## Confirmare (`confirm.py`, seed-uri noi, față de VB-07)

| Scenariu | meciuri | rezervă + scurte 12 | **+ țintă 4,9 (VB-08)** | rezervă + scurte 16 | doar scurte 12 | doar rezervă |
|---|---|---|---|---|---|---|
| 20/40, 500 tick-uri | 600 | ×1,017 | **×1,019** [1,016; 1,021], 78% mai bun, p10 0,991 | ×1,018 | ×1,015 | ×1,011 |
| 12/24, 500 tick-uri | 600 | ×1,018 | **×1,020** [1,017; 1,024], 77%, p10 0,979 | ×1,018 | ×1,018 | ×1,014 |
| 250 tick-uri | 300 | ×1,015 | ×1,015, 79% | ×1,015 | ×1,014 | ×1,011 |
| 1 000 tick-uri | 300 | ×1,012 | ×1,013, 70% | ×1,013 | ×1,010 | ×1,011 |
| cash de start 40k | 300 | ×1,004 | ×1,005 [1,000; 1,010], neutru | ×1,004 | ×1,003 | ×1,003 |
| self-play (8 copii) | 300 | ×1,008 | ×1,010, 61% | ×1,010 | ×1,008 | ×1,003 |
| câmp ieftin | 300 | ×1,015 | ×1,015, 69% | ×1,014 | ×1,014 | ×1,012 |

Numărul de boți rămași fără niciun magazin nu crește în niciun scenariu, iar regresii nu sunt.

Din ablație:
- cea mai mare parte din câștig vine din **contractele scurte la pornire**;
- rezerva adaugă puțin peste ele;
- 12 sau 16 tick-uri e practic același lucru;
- ținta 4,9 adaugă +0,2% la 500 de tick-uri și nimic în jocurile scurte.

Pe champion, Matei a măsurat +5%. Pe VB-07 câștigul e mai mic (+1,9%), pentru că VB-07 pornește deja mai bine (X25,
buffer 0,02).

## Ce nu s-a putut testa aici și de ce

- **L2, ofertare și timing** (ofertă necontestată, reacție finală, headroom): simulatorul nu modelează ultima
  secundă. Trial 3 a respins „ofertă mică fără rival" pe datele live: 2 din 4 runde aparent necontestate au primit o
  ofertă târzie de 13–16k. Jump-ul proporțional e deja în VB-07, măsurat live la ×1,10.
- **L5, prețuri comune pentru propriile magazine care se suprapun**: n-am implementat. Ar trebui întâi măsurat cât de
  des VB-07 deține două magazine în aceeași zonă. Valoarea A1 penalizează deja canibalizarea, deci cazul pare rar.
- **Selectorul contextual (secțiunea 9 din plan)**: nu e făcut. Singura familie care a trecut (pornirea) câștigă în
  toate contextele, deci nu are nevoie de selector.
- **Live**: VB-08 n-a jucat meciuri pe serverul real. Matei a testat live pornirea pe champion-ul lui: 3 din 4
  meciuri mai bune, ×1,113 [0,897; 1,482].

## O problemă găsită pe drum (nu ține de strategiile testate)

Cu **cash de start 40k**, VB-07 rămâne fără niciun magazin în **191 din 1 200 de locuri (16%)**, la fel toate
variantele, pentru că licitația e identică. Cauza probabilă: `reserve_cash` 36 474, moștenit de la champion. La 40k
rămân doar ~3,5k pentru licitat. În competiție startul a fost 100k, deci problema nu apare acum, dar e un risc dacă
se schimbă balanța inițială. Remediu de testat: o rezervă proporțională cu cash-ul.

## Reproducere

```
cd bots
python ../docs/results/context-strategies/screen.py 400 400
python ../docs/results/context-strategies/confirm.py 600 300
```

---

## Analiza log-urilor din trial (jocurile 1–5) și VB-09

### Ce arată log-urile

Script: `trial_analysis.py`, care citește exporturile DB ale jocurilor; arhivele nu sunt în repo. Calitatea unui
magazin e măsurată ca potențial de clienți: populația fiecărei zone împărțită la numărul de magazine din zonă,
adunată pe zonele magazinului.

| Joc | corelație scor echipă ↔ potențialul magazinelor deținute | venit magazin ↔ potențial | preț ↔ potențial |
|---|---|---|---|
| 2 (20/40) | +0,88 | +0,81 | +0,67 |
| 3 (20/40) | +0,81 | +0,82 | +0,46 |
| 4 (12/24, rularea cu VB+) | +0,77 (cel mai bun magazin: +0,86) | +0,80 | +0,73 |
| 5 (13/26) | +0,71 | +0,86 | +0,89 |

În jocul 1 (300 de tick-uri, harta implicită, 7 echipe fără niciun magazin) corelația nu apare.

**Câștigătorii plătesc 80–92k din cei 100k de start pentru magazine.** Botul nostru (VB+, „ioan 1", jocul 4, locul
8 din 12) a plătit 11k în total:

| Magazinul | Preț câștigător | Oferta noastră maximă |
|---|---|---|
| #1 | 66k | 44k |
| #3 | 82k | 34k |
| #6 | 64k | 14k |
| #12 și #8 (cumpărate de noi) | 7k și 4k | |

Cu sloturile umplute devreme, magazinele #7 și #9, care au venit mai târziu, au rămas nevândute.

### De ce strategiile de portofoliu au eșuat în primul test

- Simulatorul prețuiește magazinele de top la fel ca jocurile reale: mediană 52–64k, p90 80k.
- Benzile „premium" spuneau botului **ce** magazine să vrea, dar limita lui rămânea ≤ cash − 36k rezervă − capital
  de lucru, adică ~55–64k. Deci pierdea tocmai magazinele de top și rămânea cu ce mai era.
- Problema nu era ideea, ci faptul că botul **nu-și putea permite** magazinele bune.

### Remediul: o rezervă mai mică (`afford.py`, `afford_confirm.py`, seed-uri noi, față de VB-07)

| Scenariu | VB-08 (rezervă 36k) | rezervă 25k | rezervă 20k | **20k + capital de lucru 1 tick (VB-09)** | rezervă 15k |
|---|---|---|---|---|---|
| 20/40, 500 tick-uri (600) | ×1,018 | ×1,083 | ×1,097 | **×1,101** [1,089; 1,112], 80% mai bun, p10 0,965 | ×1,079 |
| 12/24, 500 tick-uri (600) | ×1,020 | ×1,100 | ×1,095 | **×1,099**, 71%, p10 0,922 | ×1,102 |
| 250 tick-uri (300) | ×1,020 | ×1,065 | ×1,071 | **×1,075** | ×1,052 |
| 1 000 tick-uri (300) | ×1,012 | ×1,089 | ×1,105 | **×1,110** | ×1,115 |
| cash de start 40k (300) | ×1,006, 195 locuri fără magazin | ×2,55, 0 | ×2,66, 0 | **×2,80, 0 locuri fără magazin** | ×2,63 |
| self-play, 8 copii (300) | ×1,006 | ×1,019 | ×1,027 | **×1,031**, p10 0,876 | ×1,019 |
| câmp ieftin (300) | ×1,012 | ×0,999 | ×0,999 | **×1,002** (neutru) | ×0,975 |

Benzile premium, puse peste rezerva de 20k, rămân mai slabe: în self-play apar 9 locuri fără niciun magazin. Le-am
respins.

Rezervă de 5k (doar screening): ×0,96 / ×0,99, p10 ~0,7–0,8. Botul plătește prea mult și nu-i mai rămân bani de
marfă.

**VB-09 „Value bidder ++ startup, affordable"** (`workflow/candidates/value_bidder_afford.json`) = VB-08 + rezervă
20k + capital de lucru 1 tick. Repară două probleme dintr-odată:
- botul plătește destul pentru magazinele bune;
- nu mai rămâne fără magazine când cash-ul de start e mic.

Câștigul scade când și rivalii plătesc mult (self-play ×1,03, cu coada mai grea) și dispare în câmpurile de boți
ieftini. N-a jucat meciuri live.

### Botul licitează pe magazinele potrivite? (`target_fix.py`, `target_confirm.py`)

Am rejucat licitația din jocurile 2, 3 și 4 cu VB-09 în locul echipei noastre. Pentru fiecare rundă am calculat
limita lui VB-09 pe harta reală, în ordinea reală a licitației (`trial_replay.py`).

Ce a ieșit:
- **primul magazin**: VB-09 câștigă acum magazinele premium (jocul 4: #1 la 66k; jocul 2: #4 și #2);
- **al doilea magazin**: fallback-ul din ultimele 8 runde lua primul magazin care apărea, deși unele mai bune veneau
  după (în jocul 4, #7 și #9 au rămas nevândute).

Remedii testate pe VB-09, față de VB-09, la 20/40, 500 de tick-uri:

| Remediu | 20/40 (600 de meciuri) | self-play | câmp ieftin |
|---|---|---|---|
| fallback doar printre cele mai bune 2 rămase (`fallback_best_only` 2) | ×1,005 [1,001; 1,009] | ×1,006 | ×1,036 |
| fallback 4 runde în loc de 8 | ×1,002 (neutru) | ×1,005 | ×1,029 |
| fallback doar pe cel mai bun rămas (k=1) | ×0,977 | ×0,982 | ×1,021 |
| limită după potențialul de clienți (`cap_potential_mix`) | ×0,997–0,998 | ×0,97–0,99 | ~×1,00 |

Concluzie: în formatul competiției, **VB-09 licitează deja pe magazinele potrivite și cu sumele potrivite**, cât
pot îmbunătăți variantele de mai sus. Câștigul rămâne sub 1%, așa că **nu am făcut VB-10**.

Parametrii noi (`fallback_best_only`, `cap_potential_mix`) rămân în cod, opriți implicit.

Testele cu 12/24, alte lungimi și alt cash de start au fost scoase: setările competiției sunt fixe (20/40,
500 de tick-uri, 100k).

### Al doilea magazin dintr-un top 5–10 al hărții, cu ofertă mai mică (`second_band.py`)

Ideea testată: pentru al doilea magazin, botul ia un magazin din **top 5–10 al hărții** când apare, cu o ofertă mai
mică, în loc să ia orice magazin rămas la final.

Implementare (opțiuni oprite implicit):
- `band_rank_global`: rangul se calculează pe toată harta (clasamentul din lobby), nu printre magazinele rămase;
- `secondary_band_replaces_select`: pentru al doilea magazin, banda înlocuiește selecția normală.

Rezultate pe VB-09, față de VB-09, la 20/40, 500 de tick-uri, 100k. În coloane: × VB-09 și numărul de locuri
terminate cu un singur magazin.

| Variantă | cei mai buni boți (600) | self-play (300) | câmp ieftin (300) |
|---|---|---|---|
| VB-09 (referință, locuri cu 1 magazin) | 674 din 2 400 | 791 din 1 200 | 211 din 1 200 |
| top 5–10, fără limită în plus | ×0,976 (662) | ×1,010 (779) | ×0,969 |
| top 5–10, limită 15% din start | ×0,919 (769) | ×0,970 | ×0,971 |
| top 5–10, limită 25% | ×0,941 (707) | ×0,971 | ×0,972 |
| top 5–10, limită 35% | ×0,953 (687) | ×0,978 | ×0,968 |
| top 5–10, 25%, **fără fallback-ul de la final** | **×0,794 (1 841)** | ×0,908 (1 161) | ×0,845 (615) |
| top 3–10 / top 5–12, 25% | ×0,943 / ×0,942 | ×0,970 / ×0,971 | ×0,982 / ×0,964 |

**Respins în toate câmpurile.** De ce:
- Magazinele din top 5–10 nu sunt ieftine: mediana în simulator e 46–54k; în log-uri #5, #6 și #10 s-au vândut cu
  31k, 64k și 56k. O ofertă mai mică le câștigă rar, iar botul rămâne mai des cu un singur magazin.
- Cele care rămân ieftine sunt cele necontestate, și pe acelea fallback-ul de la final le ia oricum aproape gratis.
- Fără fallback, botul rămâne cu un singur magazin în 77% din locuri.

**Observație:** VB-09 termină cu un singur magazin în 28% din locuri în câmpul cu cei mai buni boți și în 66% în
self-play. Acolo pare să fie spațiul real de câștig pentru al doilea magazin.

### De ce rămâne VB-09 cu un singur magazin, și VB-10 (`second_reserve.py`)

Diagnostic pe 150 de jocuri din simulator, cu toate ofertele din trace-ul licitației. VB-09 a terminat cu un singur
magazin în 174 de locuri:
- în **173** dintre ele, după primul magazin cumpărat au rămas magazine nevândute, iar VB-09 **n-a oferit nici
  1 credit** pe ele;
- mediana cash-ului rămas după primul magazin e **exact 20 000**, adică exact rezerva.

Explicația: VB-09 poate cheltui până la 80k pe primul magazin și folosește aproape tot. Rămâne cu cash = rezerva,
iar limita pentru orice al doilea magazin devine 0. Rezerva e scăzută atât în `single_cap`, cât și în valoarea A1.

**Remediu (`second_store_reserve`, oprit implicit):** după ce botul deține un magazin, rezerva e alta, mai mică.
Toate locurile din cod care scad rezerva folosesc acum o singură funcție, `auction_reserve()`. Rezultate față de
VB-09, la 20/40, 500 de tick-uri, 100k:

| Rezervă după primul magazin | cei mai buni boți (600) | self-play (300) | câmp ieftin (300) |
|---|---|---|---|
| 0 | ×0,854 (locuri cu 1 magazin: 178, ref 677) | ×0,861 | ×0,942 |
| 2k | ×0,938 | ×0,932 | ×0,964 |
| 5k | ×1,008 | ×0,992 | ×1,001 |
| 10k | ×1,037 | ×1,005 | ×1,024 |
| **15k (VB-10)** | **×1,041** [1,035; 1,049], 69% mai bun, p10 0,973, 1 magazin: 677 → 315 | ×1,006 | **×1,041**, 1 magazin: 182 → 0 |

O rezervă prea mică strică: botul ia al doilea magazin, dar nu-i mai rămân bani să-l aprovizioneze.

**VB-10 „Value bidder ++ afford, second store"** (`workflow/candidates/value_bidder_second.json`) = VB-09 +
`second_store_reserve` 15k.

### Riscul de descalificare față de rivali care plătesc mult, și VB-11 (`dnq.py`, `first_pick_normal.py`)

X a găsit (`docs/results/vb09-vs-champion`) că, atunci când și rivalii licitează mare, VB-09 termină fără niciun
magazin, adică descalificat. Am reprodus câmpurile lui X la 20/40, 500 de tick-uri și 100k, în ambele modele de
licitație. În tabel: câte locuri din 1 200 termină fără magazin.

| Câmp / model | champion | VB-09 | VB-10 | **VB-11 (first pick top 12)** |
|---|---|---|---|---|
| 16 copii VB-09 / ascendent | 0 | 41 | 44 | **0** (×1,118 față de VB-10) |
| plătitori mari / ascendent | 0 | 0 | 0 | **0** (×1,038) |
| 16 copii / sniper | 0 | 301 | 301 | **23** (×1,175) |
| plătitori mari / sniper | 0 | 150 | 150 | **12** (×1,086) |

În modelul sniper, câștigătorul unei runde e ales la întâmplare dintre cei care vor magazinul, deci contează doar ce
magazine vrea botul, nu cât oferă.

Cauza: toate copiile așteaptă aceleași 8 magazine cu cei mai mulți clienți pentru primul slot și nu mai iau nimic
până cu 6 runde înainte de final. Lărgirea la top 12 rezolvă aproape complet problema.

Alternative testate, toate mai slabe:
- fallback-ul de first pick după 16 runde;
- un gard never-DNQ dinamic (`must_win_dynamic`, oprit implicit): mai scump în câmpul cu plătitori mari;
- never-DNQ cu 10 runde înainte: fără efect.

Fără regresie în câmpurile normale (față de VB-10): ×1,010 [1,001; 1,019] cu cei mai buni boți (locuri cu un singur
magazin 290 → 137), ×1,016 în self-play, ×0,992 în câmpul ieftin.

**VB-11 „Value bidder ++ never-DNQ"** (`workflow/candidates/value_bidder_dnq.json`) = VB-10 + `first_pick_top` 12.

### Licitarea din „Bid M4 final snipe" pusă pe VB-11 (`m4_on_vb11.py`, `m4_spread.py`, `dnq.py`)

Ce diferă la M4 față de VB-11 pe partea de licitare:
- vrea doar primele 3 magazine rămase după „dezirabilitate" = valoare / (1 + 0,25 × echipe rivale în zonele lui);
- limita vine din bugetul împărțit între magazinul de acum și următorul;
- rezerva acoperă umplerea ambelor rafturi.

Ultima ofertă (un singur shot) o are deja și VB-11 și nu poate fi măsurată în simulator. Rezultate față de VB-11, la
20/40, 500 de tick-uri, 100k:

| Variantă | cei mai buni boți (600) | self-play (300) | câmp ieftin (300) | locuri cu 1 magazin (cei mai buni boți) |
|---|---|---|---|---|
| licitarea M4 (top 3, buget împărțit) pe VB-11 | ×0,596 | ×0,580, 444 locuri fără magazin | ×0,998 | 1 558 (VB-11: 150) |
| M4, top 5 | ×0,739 | ×0,701 | ×1,023 | 742 |
| M4, rezervă de marfă 1,0 | ×0,677 | ×0,695 | ×0,981 | 1 348 |
| VB-11 + evitarea zonelor cu rivali (`rv_rerank` 0,25 / 0,5) | ×0,998 | ×0,993 / ×0,997 | ×0,994 / ×0,991 | ~155 |
| + suprapunerea cu magazinele proprii (X23) | ×1,003 | ×0,999 | ×0,992 | 142 |

Botul original M4 final snipe față de VB-11:

| Câmp | Rezultat |
|---|---|
| cei mai buni boți (250 de meciuri) | ×0,597; mai bun în 0% din meciuri; p90 0,78, cel mai bun ×1,00 |
| locuri cu un singur magazin | 537 din 1 000 (VB-11: 64) |
| câmpurile lui X, modelul ascendent | ×0,62–0,64 |
| câmpurile lui X, modelul sniper | ×0,63, 265–311 locuri din 800 fără magazin |

Aceasta explică de ce M4 snipe a mers foarte bine în câteva meciuri live, dar a căzut pe termen lung. Vrea doar 3
magazine:
- când câștigă unul dintre ele, iese foarte bine;
- altfel rămâne cu un singur magazin (54% din locuri) sau fără niciunul.

E o strategie cu variație mare, iar media ei e mult sub VB-11. Nimic din licitarea M4 nu ajută VB-11; ideea bună
(evitarea zonelor cu rivali) e neutră. **VB-11 rămâne.**

**Fiecare piesă M4 separat, pe selecția lui VB-11** (`m4_pieces.py`, față de VB-11). Codul e nou și oprit implicit:
`cap_budget_split`, `reserve_stock_mult`.

| Piesă M4 | cei mai buni boți (600) | self-play (300) | câmp ieftin (300) |
|---|---|---|---|
| 1. evitarea zonelor cu rivali (`rv_rerank`, vezi mai sus) | ×0,998–1,003 | ×0,993–0,999 | ×0,991–0,994 |
| 2. bugetul împărțit cu următorul magazin | ×0,899 | ×0,944 (44 de locuri fără magazin) | ×0,972 |
| 3. rezervă din marfă 1,0 / 1,5 / 2,0 | ×0,977 / ×0,910 / ×0,859 | ×0,992 / ×0,971 / ×0,938 | ×1,010 / ×1,011 / ×1,005 |
| 1 + 2 + 3 împreună | ×0,866 | ×0,949 | ×1,004 |

Niciuna nu ajută. Bugetul împărțit și rezerva din marfă reduc ce oferă botul pe magazinele bune, adică exact
problema reparată în VB-09.

### Economie spre finalul jocului (`endgame_discount.py`)

Ce are deja VB-11 pentru final:
- contractele nu trec de sfârșitul jocului;
- S2 cumpără din timp marfa pentru ultimele tick-uri (front-load) și sare peste contractele cu marjă sub 10%;
- trucul cu anularea e oprit în ultimele 3 tick-uri;
- în ultimul tick golește raftul;
- X25 reduce singur cât investește în rating când se apropie sfârșitul.

Testat în plus: discountul fix oprit în ultimele 10 / 20 / 50 / 100 de tick-uri (`discount_off_last`).

Rezultat: **×1,000 în toate cele trei câmpuri** (cei mai buni boți, self-play, câmpul ieftin). În VB-11, pricing-ul
X25 înlocuiește complet discountul fix, iar gărzile discountului îl opresc oricum la rating ≥ 4,5. Nu există deci
nicio pierdere de închis. `eg_ticks` (golirea stocului în ultimele N tick-uri, de la X25) a ieșit tot neutru pe
VB-07 (×1,000) și rămâne oprit.

## Jocul de practică din 2026-12-06 și VB-12 (pornirea aprovizionării)

**Jocul.** VB-10 („Ioan 1") a ieșit pe locul 3 din 20, cu #7 și #11. Primele lui contracte (176 și 158 de unități
pe tick, la cel mai ieftin furnizor) n-au pornit 8 tick-uri, așa că primele vânzări au venit abia la tick-ul 9–10.
Echipele de pe primele locuri vindeau de la tick-ul 2. Venitul la tick-ul 25: 74k la noi, 171k la Diana 2 (locul 1),
249k la Andrei 70% (locul 2).

**Două cauze:**
1. **Runtime.** Primul contract a plecat la 1,8 s după începutul jocului, deja în tick-ul 1. Celelalte echipe au
   plecat după 50 ms. Se întâmpla așa:
   - serverul nu trimite niciun eveniment când se închide ultima rundă;
   - faza locală a botului devenea „PLAYING" fără ca `start_playing` să fie apelat;
   - funcția de detecție ieșea din prima linie, iar botul aștepta evenimentul de la tick-ul 1.
2. **Comenzi prea mari la un singur furnizor.** Cele mai ieftine două furnizori se umpleau la tick-ul 0, iar un
   contract se activează doar dacă încape întreg.

**Remedii:**
- **Runtime (pentru toți boții):**
  - rundele trecute de sfârșitul lor (după ora serverului) sunt considerate închise;
  - starea e verificată la 100 ms;
  - dacă faza e „PLAYING", jocul pornește imediat;
  - un apel la furnizori mai puțin la pornire.

  Verificare live, pe un server local cu 8 echipe: primul contract pleacă după **53–87 ms, în tick-ul 0**, la toate
  echipele (înainte, 1,3–1,8 s, în tick-ul 1). Script: `startup_latency.py`. Mesajele de diagnostic se activează cu
  variabila `SPICE_DEBUG_PLAYING=1`.
- **Politică:** `supplier_split_frac` (oprit implicit). Un contract ia cel mult o fracție din capacitatea
  furnizorului, iar restul merge la furnizorul următor. Simulatorul modelează aceeași coadă (activare după preț,
  doar dacă încape întreg). Rezultate față de VB-11 (`supplier_split.py`, 20/40, 500 de tick-uri):

| Plafon pe contract | cei mai buni boți (600) | self-play (300) | câmp ieftin (300) |
|---|---|---|---|
| **3% din capacitate** | **×1,031** [1,027; 1,036], 83% mai bun, p10 0,994 | **×1,025** | **×1,027** |
| 5% | ×1,029 | ×1,017 | ×1,024 |
| 10% | ×1,019 | ×1,005 | ×1,018 |
| 20% | ×1,002 | ×1,003 | ×0,999 |

Contractele vor fi de 3–4 ori mai multe, adică ~750–1 000 pe joc, sub limitele serverului: 5 000 pe joc,
256 active în același timp, 100 de scrieri pe secundă.

**VB-12 „Value bidder ++ split supply"** (`workflow/candidates/value_bidder_split.json`) = VB-11 +
`supplier_split_frac` 0,03. Remediul de runtime e în binar și se aplică tuturor boților.
