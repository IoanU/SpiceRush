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
