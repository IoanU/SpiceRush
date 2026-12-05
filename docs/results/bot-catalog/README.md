# Toți boții noștri, explicat simplu

Raport pentru cine vrea să înțeleagă **ce face fiecare bot**, fără să citească codul. Întâi jocul, apoi scheletul pe
care îl au toți boții, apoi fiecare „feature" cu toate soluțiile pe care le avem, apoi fișa fiecărui bot, la final
căutarea genetică (GA) care combină soluțiile.

Stare: branch `bot-comparison`, cu `main`, `matei` (a2ec103) și `X` (f9624a5) integrate.

---

## 1. Jocul în 2 minute

1. **Licitația.** Se vând magazinele (outposts) unul câte unul. Fiecare echipă poate avea **cel mult 2**. Cine
   rămâne cu **0 magazine** e descalificat (DNQ), deci primul magazin e obligatoriu.
   Licitația live e **ascendentă**: oricine poate supraoferta, dar cel care conduce nu își poate ridica singur
   oferta, iar între două oferte ale aceleiași echipe trebuie să treacă **500 ms**. În ultima jumătate de secundă,
   deci, fiecare mai apucă **un singur „ultim cuvânt"**, pe care nimeni nu-l mai poate contra.
2. **Jocul propriu-zis (PLAYING)**, ~500 de tick-uri. La fiecare tick, pentru fiecare magazin al tău:
   - **pui un preț** pe raft;
   - **cumperi marfă** prin contracte cu furnizorii: plătești în avans `preț × cantitate/tick × durată`, iar marfa
     vine din tick-ul următor până la sfârșit;
   - clienții din fiecare **zonă** se împart între magazinele din zonă **după rating**. Fiecare client vrea `dpc`
     unități, dar cumpără doar dacă prețul e sub prețul lui de rezervă `R = k × prețul mediu de furnizor`. Cu cât
     ești mai ieftin, cu atât cumpără mai mulți: `fracția = 1 − preț / R`;
   - **ratingul** crește dacă onorezi cererea (ai stoc) și dacă ești mai ieftin decât zona, și scade invers.
3. **Scorul** = cash + marfa de pe raft (la cel mai ieftin preț de furnizor) + ce ți s-ar returna din contractele
   încă active. Pe scurt: **cât valorezi la final**.

Ce nu știe un bot de la început: `dpc` (câte unități vrea un client), `k` (cât de sensibili sunt la preț),
penalizarea la anularea contractelor și, oficial, nici lungimea jocului. Le învață pe parcurs. Lungimea o află din
mesajul de eroare al unui contract prea lung: limita de durată = 10% din lungimea jocului.

---

## 2. Scheletul comun: ce fac TOȚI boții noștri

Toți boții noștri „serioși" sunt **același program** (`spicebot_cpp`, C++), cu aceeași strategie de bază
(`auction_a1`, construită peste `baseline`). **Diferă doar parametrii**, adică ce întrerupătoare sunt pornite.
Un bot = un fișier JSON cu parametri:
- `workflow/champion.json` pentru champion;
- `workflow/candidates/*.json` pentru restul. Fiecare candidat e de obicei „champion-ul + câteva modificări".

Ce face botul, pas cu pas.

### 2.1 Licitația: pentru fiecare magazin scos la vânzare se pun 4 întrebări

**(A) Cât valorează magazinul pentru mine?** (*valuation*)
Botul își imaginează cum ar arăta jocul dacă l-ar avea:
- câți clienți ar primi din zonele lui. Dacă zona are 4 magazine, primește cam ¼ din populație;
- câte unități ar vinde pe tick, la ce preț;
- profitul pe tick × numărul de tick-uri rămase × un **haircut** (de ex. 0,19 = „cred doar 19% din cifra asta",
  pentru că estimarea e optimistă și concurența mănâncă din profit).

Exemplu: 300 de clienți ai mei × 2 unități × marjă 4 credite = 2.400 credite/tick × 498 tick-uri × 0,19 ≈ **227.000**.

A1 (valuarea champion-ului) mai adaugă:
- **suprapunerea**: al doilea magazin în aceeași zonă cu primul îți fură din clienți, deci valorează mai puțin;
- **raritatea `q`**: magazinele încă nevândute vor avea probabil și ele proprietari, deci zona va fi mai aglomerată;
- **capitalul de lucru**: nu dau pe magazin banii de care am nevoie ca să-l umplu cu marfă.

**(B) Îl vreau?** (*selection*): poate e mai bine să aștept unul mai bun care vine mai târziu.

**(C) Până unde urc cu prețul?** (*cap*): limita mea pentru magazinul ăsta.

**(D) Cum ofertez efectiv, live?** (*final shot*). Se ocupă **sniper-ul** din runtime:
- își sincronizează ceasul cu serverul;
- așteaptă ultima clipă a rundei;
- trimite ultima ofertă = `min(limită, max(oferta curentă + J, floor))`. J e saltul, iar floor-ul („podeaua")
  forțează o ofertă mare când chiar am nevoie de magazin.

Plus două plase de siguranță:
- **never-DNQ**: dacă am 0 magazine și mai sunt puține runde, oferă mult pe orice;
- **fallback pentru al doilea magazin**: spre final, ia orice ca să nu rămâi cu unul singur.

### 2.2 Jocul: la fiecare tick, pentru fiecare magazin

1. **Învață**: din vânzările de ieri (validate cu încasările reale) estimează `dpc` și `k`. Din scor și cash
   deduce penalizarea la anulare.
2. **Prețul**: îl alege pe cel care maximizează `(preț − cost) × unități vândute`, ținând cont de stocul real
   (prețul „miop", P1). Opțional:
   - *discount*: puțin sub optim, ca să câștige rating;
   - *explorare*: în primele tick-uri încearcă prețuri puțin diferite, ca să învețe mai repede.
3. **Marfa**: comandă cât crede că va vinde + un buffer, minus ce rămâne pe raft. Începe cu furnizorul cel mai
   ieftin. Folosește **trucul cu anularea**: anulează contractul cu un tick înainte de final și primește înapoi
   o parte din bani.
4. **Finalul**: în ultimele tick-uri nu mai cumpără ce nu poate vinde.

**Ce se poate măsura în simulator și ce nu.** Simulatorul (motorul C++, același cod de decizie ca botul live)
modelează licitația ca „câștigătorul plătește limita locului 2 + 1", adică o licitație ascendentă jucată bine.
De aceea **toată partea (D)** nu se poate măsura acolo: J, floor, câte oferte pe rundă, timing-ul, oferta „rival
aware". Pentru ea avem nevoie de meciuri live (Simulation Dashboard, la 1×). Restul (A, B, C, plase de siguranță,
tot jocul) se măsoară în simulator, cu mii de meciuri.

---

## 3. Feature cu feature: toate soluțiile pe care le avem

✅ = folosit de champion-ul de pe main · 🅥 = value bidder · Ⓜ = champion Matei · Ⓧ = boții lui X · 🧪 = doar în
cercetare (nu e în niciun bot din simulator)

### LICITAȚIE

| Feature | Soluții | Cine o folosește |
|---|---|---|
| **A. Valoarea magazinului** | `baseline`: clienți/magazine din zonă × marjă × tick-uri, fără suprapunere | C++ / Python baseline, zoo |
| | **A1** analitic: suprapunere + raritate `q` + capital de lucru | ✅ 🅥 Ⓜ Ⓧ M1–M4 |
| | A1 + **P(vândut) învățat** (regresie pe 1,2 mil. magazine) | 🧪 (store-valuation) |
| | **A2** Monte Carlo (rulează jocul de 8 ori pentru fiecare magazin) | 🧪, egal cu A1 și de 100× mai lent |
| | **A3** GBDT (LightGBM exportat în C++) | 🧪, egal cu A1 la același nivel de ofertă |
| **A'. Haircut** (cât din valoare credem) | 0,19 · 0,3 · 0,5 (implicit) · 1,0 (zoo aggressive) · 0,15 (zoo passive) | ✅ 0,19 |
| **A''. Capitalul de lucru în valoare** | pentru magazinul scos la vânzare: 2,4 tick-uri de marfă | ✅ 🅥 Ⓜ |
| | pentru un **magazin mediu** (`a1_wc_flat`) | Ⓜ colleagues |
| **A'''. Lungimea jocului presupusă** | fix 500 (`playing_ticks 500`) | ✅ 🅥 M1–M4 |
| | **robust**: la licitație presupune 200, apoi află lungimea reală la tick 1 | Ⓜ, Ⓧ length_robust |
| **B. Ce magazine vreau** | toate (dacă valoarea > 0) | baseline, zoo aggressive |
| | **top × mult**: îl vreau doar dacă sunt mai puțin de `sloturi libere × mult` magazine nevândute mai bune (1,5 / 6) | ✅ 1,5 · 🅥 6 · Ⓜ 1,5 |
| | **M1 uniform**: primul ca champion-ul, apoi doar din top | bid_uniform |
| | **M2 global**: doar cel mai bun magazin de pe hartă (cu tot bugetul), apoi orice | bid_global |
| | **M3 top 2**: cele mai bune două magazine, bugetul împărțit proporțional | bid_top2 |
| | **M4 live top 3**: re-ordonează la fiecare rundă după valoare / (1 + 0,25 × rivali în zonă) | bid_live3 (+ snipe) |
| | **primul magazin după potențialul de clienți** (top 8 / top 6) | Ⓜ / Ⓜ colleagues |
| | **rival-aware**: *wait* (mai multe magazine decât cumpărători → aștept, mult 1) și *re-rank* (penalizează zonele cu rivali și zonele unde am deja magazin) | Ⓧ (cod, default off) |
| **C. Până unde urc** | valoarea (plafonată de cash − rezervă) | ✅ Ⓜ |
| | **relativ**: `cash × (V / V_cel_mai_bun_rămas)^γ`, γ = 3: urc mult doar pentru cel mai bun | 🅥 |
| | regulile M1–M4 (buget / sloturi libere etc.) | M1–M4 |
| | **cap oportunist 200**: magazin pe care nu-l oferă nimeni → îl iau cu 200 | Ⓜ |
| **Plasă: never-DNQ** | 3 runde, 60% din cash (implicit) · 6 runde, 59% + toate rundele deschise (✅) · mereu (zoo aggressive) | ✅ 6 runde |
| **Plasă: al doilea magazin** | off · ultimele 8 runde (✅) · + *dinamic*: când magazinele rămase ≤ 1,5 × sloturile libere ale tuturor (Ⓜ) | ✅ / Ⓜ |
| **D. Ultima ofertă (live)** | +increment (2%) | baseline |
| | + **J aleator 1500–3000** (acum determinist din seed) | ✅ 🅥 Ⓜ |
| | + **J proporțional**: 0,5 × (limită − ofertă curentă) | value_bidder_jump |
| | **rival-aware** (X23): +1 dacă nimeni nu mai poate plăti; 10% peste cel mai mare preț plătit de un rival (≤ 5000); altfel J | Ⓧ rival_aware |
| | **floor**: 0,5 × limită pe magazinul ales, 1,0 × limită la never-DNQ (✅) · 0,2 / 0,5 și cel mult 25% din cash (Ⓜ) | ✅ / Ⓜ |
| | câte oferte pe rundă: 1 (doar ultimul cuvânt, ✅) sau 2 (bid_live3: una înainte, una la final) | ✅ 1 |

### JOC (PLAYING)

| Feature | Soluții | Cine |
|---|---|---|
| **Prețul** | **P1 miop**: maximul de `(preț − cost) × vânzări` cu stocul real | baseline |
| | P1 + **discount 5 în jocuri lungi, cu gărzi**: doar dacă rating < 4,5, cel puțin 2 rivali în zonă și ai stoc pentru cererea în plus (*fill guard*) | ✅ 🅥 Ⓜ Ⓧ M1–M4 |
| | P1 + discount 4 fără gărzi | 🧪 (LOOP4) |
| | **P2 MPC** (planifică prețul cu efectul pe rating) | 🧪, egal cu P1 |
| | **P3 RST/Thompson** (controller pe fill ratio) | 🧪, mai slab |
| | preț fix: 0,4 × R (zoo undercut) / 0,85 × R (zoo premium) / cost × 1,2 (Go) | zoo |
| **Preț când n-ai stoc** | ideal (baseline) · **„hold"**: preț maxim până vine marfa, ca să nu strici ratingul | ✅ hold |
| **Estimarea cererii** | standard · **censored lower bound**: dacă vinzi tot în fiecare tick, ia cel mai mic `dpc` compatibil | ✅ |
| **Buffer de stoc** | 10% (baseline) · **30%** (✅) | ✅ 0,3 |
| **Cash blocat** | scurtează contractul la 2 tick-uri (baseline) · **„rescue"**: păstrează contractul lung și comandă mai puțin | ✅ rescue |
| **S2: aprovizionare la final** | off · **front-load**: cumpără din timp marfa pentru ultimele tick-uri (✅) · + filtru de marjă 10% | ✅ front-load |
| **Trucul cu anularea** | mereu pornit (toți boții noștri) | toți |

---

## 4. Fișa fiecărui bot

Toate valorile sunt din fișierele JSON. „Ca champion-ul" înseamnă același parametru.

### Ai noștri, de bază
- **Champion** (`workflow/champion.json`, A1).
  - Licitație: valoare A1 cu haircut 0,19 și capital de lucru 2,4 tick-uri. Vrea magazinul doar dacă e în top
    `1,5 × sloturi libere` dintre cele nevândute; urcă până la valoare. Never-DNQ: 6 runde, 59%. Fallback pentru al
    doilea magazin: ultimele 8 runde. Live: o singură ofertă (ultimul cuvânt) = ofertă curentă + J ∈ [1500, 3000],
    cu floor 0,5 × limită (1,0 la never-DNQ).
  - Joc: P1 + discount 5 cu gărzi, hold, censored lower bound, buffer 30%, rescue, front-load.
  - Presupune exact 500 de tick-uri.
- **Value bidder** = champion + selecție mai largă (top × 6) + limită relativă γ = 3: „dau aproape tot pe cel
  mai bun magazin rămas, puțin pe cele slabe". Cel mai bun bot al nostru în liga din simulator.
- **Value bidder + jump** = value bidder + J proporțional (0,5 × distanța până la limită). Diferă doar live.

### Modelele de bid ale lui Matei (bidding v1, `bid_*.json`)
Toate sunt champion + `bid_model` + rezervă de marfă 1,5 × rafturile ambelor magazine + aceleași floor-uri și
fallback.
- **M1 uniform**: primul magazin ca champion-ul, apoi doar magazinele din top. Limita = `min(valoare, buget / sloturi libere)`.
- **M2 global**: tot bugetul pe cel mai bun magazin de pe hartă. După ce s-a vândut (la noi sau la altcineva), orice.
- **M3 top 2**: cele mai bune două magazine; pe primul dintre ele dă `buget × Va / (Va + Vb)`, pe al doilea tot ce a rămas.
- **M4 live top 3**: la fiecare rundă recalculează „dezirabilitatea" = valoare / (1 + 0,25 × rivali distincți
  în zonă) și vrea magazinul doar dacă e în top 3. Două oferte pe rundă (*war*).
- **M4 final snipe**: ca M4, dar o singură ofertă, la final.

### Branch-ul matei
- **Champion Matei** (`champion_matei.json`; pe branch-ul lui e chiar champion-ul). Față de champion-ul de pe main:
  - **nu presupune 500 de tick-uri**: la licitație evaluează ca pentru 200, apoi află lungimea reală la tick 1;
  - **primul magazin** doar dintre cele 8 nevândute cu cel mai mare potențial de clienți (populația zonelor
    împărțită la numărul de magazine din zonă); în ultimele 10 runde, orice;
  - **cap oportunist 200**: un magazin pe care nu-l vrea nimeni (oferta 0) și pe care selecția l-ar sări îl ia
    cu 200, în loc să rămână nevândut;
  - **fallback pentru al doilea magazin doar în ultimele 4 runde.** Versiunea veche avea și un fallback
    „dinamic" (magazine rămase ≤ 1,5 × sloturile libere ale tuturor). Pe 40 de magazine și 20 de echipe condiția
    asta e **mereu adevărată**, deci selecția pentru al doilea magazin nu funcționa niciodată. Matei a reparat-o
    (+8,5% în medie pe champion-ul lui); am verificat cauza și în cod;
  - **floor-uri mai mici**: 0,2 × limită pe magazinul ales, 0,5 la never-DNQ, cel mult 25% din cash
    (ca să rămână bani de marfă);
  - joc: **rating guard** (scade prețul cu câte 1, până la 8, dacă ratingul scade deși are stoc pe raft) și
    **buffer de stoc 0,05** în loc de 0,30.
- **Champion colleagues** = Champion Matei + primul magazin din top 6 + capitalul de lucru al unui magazin
  *mediu* (pe serverul colegilor, magazinele cu două zone ieșeau subevaluate).
- **Volume** = Champion Matei + marfă dimensionată la prețul efectiv + plafon la prețul de raționalizare.
  Respins de Matei (−2%).

### Branch-ul X, partea a doua
- **After-bid (X25)** = length-robust + **„rating race"** (`rr_lambda` 1). În zonele împărțite cu rivali,
  prețul e puțin mai mic (cel mult 8 sub, niciodată sub cost) cât timp ratingul mai poate crește, pentru că un
  rating mai mare aduce o parte mai mare din clienții zonei. Plus buffer de stoc 0,02.

### Boții noi construiți din rezultatele de azi (secțiunea 6)
Toți au la bază Value bidder.
- **Value bidder +** = VB + jump proporțional 0,5 + rating guard + buffer 0,05.
- **Value bidder ++** = **botul final**: Value bidder L4 + X25 cu buffer de stoc 0,02. Prima versiune (VB+ + X25 +
  lungime robustă + primul magazin după clienți + selecție ×1,5) a fost înlocuită pe 2026-12-05.
- **Value bidder L4** = VB+ + lungime robustă + primul magazin după clienți (top 8) + selecție ×1,5 + cap γ 1,5 +
  S2 cu marjă 10% + **fără** cash rescue.
- **Value bidder L4 + X25** = L4 + rating race (X25). **Cel mai bun bot al nostru în simulator.**

### Branch-ul X
- **Length-robust (X24)** = champion care nu presupune 500 de tick-uri (prior 200 + lungimea reală la tick 1).
  Acceptat pe serverul real: +51% la 500 de tick-uri.
- **Rival-aware (X23)** = champion cu ultima ofertă calculată din ce pot plăti rivalii (`rv_shot`):
  - +1 dacă niciun rival cu slot liber nu are mai mulți bani decât oferta curentă;
  - 10% peste cel mai mare preț plătit de un rival, dacă asta înseamnă ≤ 5000;
  - altfel, J-ul obișnuit.

  Codul mai are *wait* și *re-rank* pentru selecție, oprite în bot. Diferă de champion doar live.

### Referințe și adversari
- **C++ baseline** / **Python baseline**: strategia de bază, cu parametri impliciți: valoare fără suprapunere,
  haircut 0,5, vrea orice magazin, preț miop, buffer 10%, fără gărzi. Cei doi iau aceleași decizii; Python e
  referința de paritate.
- **Zoo aggressive**: baseline care dă toată valoarea (haircut 1) și se zbate mereu pentru un magazin cât n-are
  niciunul.
- **Zoo passive**: vrea un singur magazin, îl evaluează la 15%.
- **Zoo undercut** / **Zoo premium**: aprovizionare ca baseline, preț fix 0,4 × R / 0,85 × R.
- **Zoo go** = botul de referință al organizatorilor (Go):
  - ofertă = 30% din cash, o singură dată;
  - un contract (60 unități, 5 tick-uri) la primul furnizor;
  - preț = cost × 1,2.

  În simulator nu câștigă niciodată un magazin.
- **Zoo random**: oferte, prețuri și comenzi aleatoare, dar legale.
- **Go reference**: botul Go real, rulat în Simulation Dashboard.

### Doar în cercetare (nu apar în simulator ca boți)
A2 (Monte Carlo), A3 (GBDT), P2 (MPC), P3 (RST/Thompson). Sunt politici în motor (`pricing_p2`, `pricing_p3`,
`auction_a3`) și intră în GA ca opțiuni.

---

## 5. GA: combinăm soluțiile până găsim cel mai bun candidat

Script: [`docs/results/ga/ga.py`](../ga/ga.py). Rezultate: `ga_log.jsonl`, `ga_final.json`, `ga_run.txt`.

**Genomul** = câte o alegere pentru fiecare feature măsurabil în simulator (17 gene, ~90 de milioane de
combinații). Opțiunile sunt exact soluțiile din secțiunea 3. Partea (D), ultima ofertă live, rămâne ca la
champion: simulatorul nu o vede.

**Populația inițială** = boții noștri, codificați exact: champion, value bidder, M1–M4, champion Matei, colleagues,
length-robust, rival-aware cu selecție, baseline. Am verificat că fiecare genom reproduce exact scorurile botului
original, în același meci. Restul populației sunt mutații ale lor.

**Cum se notează un candidat (fitness)**:
- meci cu 20 de locuri: 4 locuri ale candidatului și 16 rivali (2 champion, 2 value bidder, 2 champion Matei,
  length-robust, colleagues, 3 baseline, zoo aggressive, M1, M2, M3, M4);
- **exact același meci** (hartă, setări ascunse, locuri, seed) se joacă și cu value bidder în locul candidatului;
- fitness = media pe meciuri a `ln(scorul candidatului / scorul value bidder-ului)`, adică „de câte ori e mai bun
  decât value bidder", ca medie geometrică;
- lungimea jocului variază: 450 / 500 / 500 / 550 / 600 tick-uri, ca să nu fie favorizat cine presupune fix 500;
- la fiecare generație se joacă **300 de meciuri noi**. Supraviețuitorii adună meciuri de la o generație la alta,
  deci nota lor devine tot mai sigură.

**Evoluția**: 40 de candidați pe generație. Primii 4 trec mai departe neschimbați; restul sunt copii prin
crossover (fiecare genă de la unul dintre părinți) + mutație (~1,5 gene schimbate), cu părinți aleși prin
turneu din 3.

**Validarea**: cei mai buni candidați se joacă apoi pe meciuri noi (alte seed-uri) împotriva value bidder-ului și
a champion-ului, plus la alte lungimi de joc. Vezi secțiunea 6.

## 6. Rezultate

Toate cifrele sunt pereche: același meci, cu botul testat și apoi cu Value bidder (VB) în aceleași 4 locuri.
„×1,10" înseamnă scor cu 10% mai mare decât VB, ca medie geometrică. Intervalele sunt de 95% (bootstrap pe
meciuri). **p10** = raportul la limita celor mai proaste 10% dintre meciuri, adică cât de rău poate merge.
Meciurile de validare au seed-uri pe care GA-ul nu le-a văzut niciodată.

### 6.1 GA-ul

Am rulat 16 generații din 20 și l-am oprit pentru că convergea. De la generația 11, același lider (G1) a rămas
pe primul loc, cu ×1,152 pe 1 800 de meciuri. Detalii pe generații: `ga/ga_log.jsonl`.

La validare, pe 1 000 de meciuri noi, la exact 500 de tick-uri, G1 a ieșit **×1,077** față de VB
[1,068; 1,088]. E cam jumătate din cât a arătat GA-ul, din două motive:
- *winner's curse*: cea mai bună dintre multe note zgomotoase e umflată;
- lungimile variate din GA (450–600), care avantajează boții ce nu presupun 500.

### 6.2 Ablația lui G1 (`ga/ablation.py`, 1 000 de meciuri noi pe scenariu)

| Genă din G1 | Ce aduce în G1 (500 tick-uri / mix 450–600) | Singură pe VB (500 / mix) |
|---|---|---|
| fără cash rescue | +4,8% / +4,8% | −1,9% / −1,6% (coadă grea) |
| primul magazin după clienți (top 8) | +3,0% / +3,0% | **+2,4% / +2,3%** |
| cap γ 1,5 | +2,4% / +2,7% | −0,9% / −0,9% |
| S2 cu marjă 10% | +2,0% / +1,9% | −0,1% / −0,1% |
| selecție top ×1,5 | +1,6% / +1,7% | +1,1% / +1,1% |
| preț P3 RST | +1,2% / +1,3% | +0,6% / +0,5% |
| **lungime robustă** | **0,0% / +5,9%** | **0,0% / +5,9%** |
| valoare baseline, never-DNQ devreme, rival-aware | ~0 | ~0 |

Concluzii:
- **Lungimea robustă e o asigurare gratuită.** La exact 500 de tick-uri nu schimbă nimic (meciuri identice,
  pentru că limita relativă a lui VB nu depinde de orizont). Când lungimea diferă, aduce +6%; la 800–1 000 de
  tick-uri, mult mai mult (6.5).
- Trei gene nu fac nimic și le-am scos.
- Cap γ 1,5, S2 și „fără rescue" funcționează **doar în combinație**.

### 6.3 Jump-ul proporțional, live (16 meciuri reale, `jump-rule/live_ab.py`)

Meciurile au fost pe serverul de joc, cu 5 VB și 5 VB + jump în același meci, plus 10 rivali.

- Rezultat: **×1,099** [1,010; 1,192]; jump-ul a câștigat 11 meciuri din 16, cu același număr de magazine.
- Pe hartă: s1 ×1,25, s2 ×1,05, s3 ×1,12, s4 ×0,94.

De ce variază: jump-ul face botul să **câștige luptele** de la final. Ajută când magazinele bune vin devreme în
licitație. Strică atunci când câștigă devreme magazine mediocre și își umple sloturile; pe s4, de exemplu, a plătit
de 4–5 ori mai mult pentru primele magazine.

Clasamentul live al boților, după scorul median:

| Bot | Scor median |
|---|---|
| VB + jump | 2,01 M |
| VB | 1,82 M |
| champion | 1,70 M |
| M4 | 1,66 M |
| Champion Matei (versiunea veche, cu bug-ul de fallback) | 1,50 M |
| rival-aware | 1,48 M |

### 6.4 Construirea botului final (`ga/vb_plus.py`, `ga/lean.py`, `ga/cands.py`)

| Bot | vs VB, 500 tick-uri | vs VB, mix 450–600 | Meciuri mai bune | p10 (500 / mix) |
|---|---|---|---|---|
| VB + guard + buffer 0,05 (Matei, replicat) | ×1,022 | ×1,022 | 84% | 0,995 / 0,995 |
| VB + X25 | ×1,051 | ×1,049 | 91% | — |
| Value bidder ++ | ×1,071 | ×1,138 | 70% / 80% | 0,905 / 0,926 |
| G1 (câștigătorul GA) | ×1,096 | ×1,161 | 75% / 83% | 0,907 / 0,942 |
| Value bidder L4 | ×1,113 | ×1,185 | 80% / 86% | 0,934 / 0,963 |
| **Value bidder L4 + X25** | **×1,131** | **×1,204** | **82% / 88%** | **0,939 / 0,979** |

Combinații testate pe L4 + X25 (400 de meciuri, 500 de tick-uri):
- **buffer 0,02** aduce puțin în plus (×1,135 față de ×1,126, cu p10 mai bun);
- fallback 4 runde, fără guard și haircut 0,3 nu schimbă nimic. Haircut-ul se anulează când limita e relativă;
- **P3 în loc de X25 e mai slab** (×1,104).

### 6.5 Robustețea lui Value bidder L4 + X25 (200 de meciuri pe scenariu)

| Scenariu | L4 + X25 vs VB | p10 | VB+ vs VB |
|---|---|---|---|
| 250 de tick-uri | ×1,045 | 0,885 | ×1,010 |
| 400 de tick-uri | ×1,110 | 0,916 | ×1,022 |
| 500 de tick-uri | ×1,131 | 0,939 | ×1,022 |
| 800 de tick-uri | ×1,871 | 1,571 | ×1,016 |
| 1 000 de tick-uri | ×2,317 | 1,994 | ×1,016 |
| câmp „ieftin" (baseline + zoo) | ×1,077 | 0,921 | ×1,021 |
| **câmp cu 8 copii ale lui L4 + X25** | **×1,026** [0,999; 1,057] | **0,793** | ×1,034 |

**Singura slăbiciune găsită apare când mulți rivali joacă aceeași strategie.** Selecția lui L4 e previzibilă
(primul magazin din top 8 după clienți, selecție ×1,5), așa că toate copiile vor aceleași magazine. Avantajul
dispare și meciurile proaste devin mult mai proaste. VB+, cu selecție largă, nu are problema asta.

### 6.6 Recomandare și limite

**Botul recomandat este Value bidder L4 + X25** (opțional cu buffer 0,02). În simulator e cel mai bun la orice
lungime de joc și în orice câmp testat, cu o singură excepție: câmpul de copii, unde e la egalitate cu VB+. Are
deja și jump-ul.

Limite:
1. **N-a jucat niciun meci live.** Simulatorul nu vede ultima secundă a licitației. Champion-ul vechi al lui
   Matei părea bun în simulator și a ieșit slab live.
2. **Floor-urile finale** (0,5 / 1,0 × limită) și **valoarea jump-ului** (0,5) nu au fost reglate live.
3. **Riscul de clone**: dacă mai multe echipe ajung la o selecție asemănătoare, câștigul scade mult.
4. Decizia de a schimba champion-ul e a echipei. Champion-ul de pe main e cel mai slab dintre boții noștri, atât
   în simulator (×0,62 față de VB), cât și live (1,70 M față de 1,82 M).

### 6.7 Referința de acum înainte: Value bidder +

Decizia echipei (2026-12-05): toate comparațiile noi se fac față de **VB+**, nu față de champion sau VB. Scripturile
din `docs/results/ga` folosesc `ga.REF_BOT` (implicit `value_bidder_plus`).

Rezultatele de mai sus sunt raportate la VB. Pentru testul cu toți cei 4 boți, VB+ a jucat pe exact aceleași
meciuri, așa că conversia e exactă: se împarte la raportul lui VB+.

| Bot | vs VB+, 500 de tick-uri | vs VB+, mix 450–600 |
|---|---|---|
| Value bidder + | ×1,000 | ×1,000 |
| Value bidder ++ | ×1,048 | ×1,114 |
| Value bidder L4 | ×1,089 | ×1,159 |
| **Value bidder L4 + X25** | **×1,107** | **×1,178** |

În aceste cifre nu intră jump-ul, pentru că îl au amândoi boții comparați.

### 6.8 Botul final: Value bidder ++ (= L4 + X25 + buffer 0,02)

Validat pe 600 de meciuri noi, față de VB+:

| Bot | 500 de tick-uri | mix 450–600 | Meciuri mai bune | p10 |
|---|---|---|---|---|
| Value bidder L4 + X25 | ×1,106 [1,091; 1,118] | ×1,182 | 78% / 85% | 0,926 / 0,966 |
| **Value bidder ++** | **×1,112** [1,098; 1,125] | **×1,190** | **78% / 87%** | **0,938 / 0,969** |

E cel mai bun bot al nostru în simulator. Limitele rămân cele din 6.6: n-a jucat live, floor-urile și jump-ul nu sunt
reglate live, iar într-un câmp cu multe copii ale lui însuși avantajul dispare.
