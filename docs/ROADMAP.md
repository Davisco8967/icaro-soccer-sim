# Roadmap

Una fase per sessione (o PR) quando possibile. Spunta `[x]` solo quando il criterio di
accettazione passa in `make test` / `make unit`. Ogni PR termina con "Verifica a vista su
macOS": quale mondo aprire e cosa si deve vedere.

**Stato (7 dicembre 2026)**: fasi 0-8 e 10-20 complete. La fase 9 si chiude solo con le
misure sul robot vero (prove registrate e camera); nella 13 e nella 15 resta solo il collaudo
con il codice del team, che aspetta il suo repository. Le fasi 12-20 sono il lavoro nuovo: il
**Teensy virtuale** (12-15) e il resto (16-20). Il progetto del Teensy virtuale, con le
scelte e il lavoro rimasto, è in [`TEENSY_VIRTUALE.md`](TEENSY_VIRTUALE.md).

- **Fase 12**: finita (PR "Fase 12 — Pin e core Teensy"). Uno sketch scritto con i pin del
  Teensy 4.1 o 4.0 gira sul robot simulato; esempio `sketches/esempio_teensy`.
- **Fase 13**: finita (PR "Fase 13 — Wire, I2C, BNO055 e librerie"). La BNO055 dei
  collegamenti si legge dai registri con `Wire` o con le librerie Adafruit vere; le librerie
  Arduino vanno in `librerie/`. Esempio `sketches/prova_bno055`, mondo `test_bno055`.
- **Fase 14**: finita (PR "Fase 14 — Teensy virtuale: flash, Serial e PlatformIO"). Un
  programma si carica sul robot simulato dall'app o da PlatformIO (`[env:sim]`) e il suo
  `Serial` arriva al Serial Monitor; una squadra può giocare con i programmi caricati.
- **Fase 16**: finita (PR "Fase 16 — Squadra: due robot, due ruoli"). I due robot di una
  squadra possono avere sketch, robot e camera diversi (`match.py --yellow2 ...`, app Partita);
  esempi `sketches/esempio_portiere` ed `esempio_squadra` (ruolo da `robotNumber()`), mondo
  `test_goalie`.
- **Fase 17**: finita (PR "Fase 17 — Serie di partite e statistiche"). `scripts/series.py` e
  il riquadro "Serie di partite" dell'app giocano molte partite veloci tra due versioni e
  dicono se una è davvero migliore (`scripts/stats.py`); l'arbitro scrive `poses.csv`,
  `match.py --seed N`.
- **Fase 18**: finita (PR "Fase 18 — Arbitro fedele al regolamento 2026"). Robot danneggiati
  (ribaltato, fermo, partito prima del via, fuori o in difesa multipla troppe volte), stop al
  solo robot tolto, niente gol dal tetto della porta, sorteggio del primo calcio d'inizio,
  squadra tutta danneggiata, robot incastrati staccati; zona di cattura e LED rossi nel
  controllo del robot; arbitro manuale nell'app. Mondo `test_referee_2026` (ora `test_referee_2027`, fase 51).
- **Fase 19**: finita (PR "Fase 19 — Webots dentro l'app"). Nella Partita il campo 2D dal
  vivo (`live.json` dall'arbitro) e il replay 2D delle partite (`poses.csv`) con eventi, scie,
  mappa di calore e cursore condiviso con la Telemetria; "Guarda in 3D" senza finestre di
  benvenuto (`--batch`, `scripts/webots_prefs.py`) e "solo campo"; nel Campo di prova i
  sensori e i pin di ogni robot dal vivo (`ICARO_LIVE`).
- **Fase 15**: finita (PR "Fase 15 — Teensy virtuale nell'Arduino IDE"). Dall'Arduino IDE 2
  (e da Arduino CLI) la scheda "ICARO Sim · Teensy 4.1 (virtuale)", le porte "ICARO Sim ·
  giallo 1" … dei robot del campo di prova, Carica e Serial Monitor; "Installa per l'Arduino
  IDE" nella scheda Campo di prova; job CI `arduino` e passo Arduino del job `windows` con
  Arduino CLI vero. Resta il collaudo con il codice vero del team, come per la 13.
- **Fase 20**: finita (PR "Fase 20 — Pacchetto unico"). Uno zip per Mac e uno per Windows
  con Webots R2027a dentro (`scripts/package.py`); il workflow `package.yml` li fa, li prova
  come li usa il team (`ICARO Sim --selftest`, senza altri Webots né Python) e con un tag `v*`
  li mette in una release. I primi giri hanno trovato sei errori che un computer da
  sviluppo nasconde, ora corretti e coperti dai test (ROADMAP fase 20, "Fatto").

## Per chi arriva adesso (persona o sessione di Claude)

Tutto quello che serve è in questo repository: non c'è bisogno di chiedere niente a chi ha
lavorato prima. In ordine:

1. **Leggi** `CLAUDE.md` (vincoli e comandi), questa sezione e la fase che vuoi prendere,
   `docs/SPEC.md` per i numeri (non inventarli), e per le fasi 12-15 anche
   [`TEENSY_VIRTUALE.md`](TEENSY_VIRTUALE.md) (§6-§8: scelte, stato, insidie).
2. **Scegli una fase libera.** Libera = nessun nome nella colonna "Chi" **e** nessuna PR
   aperta su GitHub con "Fase NN" nel titolo. Le dipendenze devono essere ✅ (o la fase è
   "parallela"). **Le fasi libere adesso sono la 35-49**: scopo, ordine e chi può lavorare
   insieme a chi in "Fasi 35-49", sotto. Restano anche la 9 (misure sul robot vero) e il
   collaudo della 13 e della 15 con il codice del team.
3. **Prenota la fase.** Primo commit del tuo branch: il tuo nome (o "Claude di <persona>")
   nella colonna "Chi" e "in corso" in "Stato". Poi una **PR in bozza** verso `main` con
   titolo `Fase NN — <cosa>`, così gli altri la vedono subito. Una sessione di Claude chiede
   al suo utente il permesso prima di aprire la PR.
4. **Branch.** Una persona usa `fase-NN-<nome>`; una sessione di Claude usa il branch che le
   viene assegnato. Parti da `main` aggiornato.
5. **Ambiente.** Su un computer del team: Webots R2027a installato, `make build`. In una
   sessione cloud Webots non c'è: `bash scripts/cloud-setup.sh` (circa 250 MB, una volta per
   sessione). `make unit` gira anche senza Webots.
6. **Lavora casella per casella.** Commit piccoli in Conventional Commits (inglese). Spunta
   una casella solo quando il suo test passa. Ogni funzione nuova lascia un test che fallisce
   se la si rompe, e ogni funzione nuova si usa anche dall'app (`app/`, guida in
   `docs/SVILUPPO.md`).
7. **Prima di chiedere la revisione**: rebase su `main`, `make unit` e `make test` verdi in
   locale, CI verde (Ubuntu, Webots, Windows), caselle spuntate qui, SPEC/SVILUPPO/README
   aggiornati nella stessa PR. In fondo alla PR (in italiano) la sezione "Verifica a vista su
   macOS": quale mondo aprire e cosa si deve vedere.
8. **Se ti fermi a metà**: spunta solo quello che è finito, scrivi sotto la fase "Stato" con
   cosa c'è (commit) e cosa manca in ordine, pusha il branch e lascia la PR in bozza.

### File toccati da più fasi

Le fasi libere si possono fare insieme, ma alcuni file li toccano in due. Regola: aggiungi
(funzioni, opzioni, sezioni nuove) e non riordinare o rinominare quello che c'è; fai rebase su
`main` spesso; chi arriva secondo risolve i conflitti.

| File | Fasi | Attenzione a |
|---|---|---|
| `scripts/match.py` | 16 (robot per robot), 17 (`--seed`), 20 (`find_webots`) | opzioni nuove in fondo, default invariati |
| `controllers/referee/referee.py` | 17 (`poses.csv`), 18 (regole), 19 (`live.json`) | ogni fase in una funzione sua, chiamata dal giro principale |
| `controllers/referee/rcj_rules.py` | 18 | solo la 18 lo cambia; le altre lo leggono |
| `libraries/icaro_hal/hal_webots.cpp` | 12 (pin), 16 (`robotNumber`), 18 (stop per robot) | funzioni nuove in fondo |
| `protos/IcaroRobot.proto` | 12 (`wiring`), 16 (`robotNumber`) | un campo nuovo per fase |
| `scripts/robots.py` | 12 (`MFString`, `check_wiring`), 16 | tipi nuovi senza cambiare i vecchi |
| `app/` | quasi tutte | una sezione o un pannello per fase; `tests/unit/test_app.py` verde |
| `docs/ROADMAP.md` | tutte | ognuno cambia solo la sua riga della tabella e la sua fase |

## Lavorare in tanti sulle fasi 12-20

Più persone (o più sessioni di Claude) possono lavorare insieme. Le regole:

1. **Una fase = un branch = una PR.** Branch consigliato: `fase-NN-<nome>` (le sessioni
   Claude usano il branch che gli viene assegnato).
2. **Prendi una fase** scrivendo il tuo nome nella colonna "Chi" della tabella qui sotto nel
   primo commit del branch, e aprendo subito una PR in bozza `Fase NN — <cosa>` (passo 3 di
   "Per chi arriva adesso"). Prendi solo fasi con le dipendenze ✅ (o "parallela").
3. **Prima della PR**: rebase su `main`, `make unit` e `make test` verdi, caselle della fase
   spuntate qui, documenti aggiornati (SPEC, SVILUPPO, README) nella stessa PR.
4. **Se ti fermi a metà**: spunta solo le caselle finite, scrivi sotto la fase "Ripreso da:
   ..." con cosa manca, e pusha il branch. Chi arriva dopo parte da lì.
5. I file elencati in "File principali" sono quelli che la fase tocca di sicuro: due fasi in
   parallelo che toccano lo stesso file si mettono d'accordo (di solito basta che una
   aggiunga e l'altra modifichi parti diverse).

| Fase | Cosa | Dipende da | Parallela con | Stato | Chi |
|---|---|---|---|---|---|
| 12 | Pin e core Teensy | — | 16, 17, 18 | ✅ | Claude di TheFireGaming88 |
| 13 | Wire, I2C, BNO055, librerie | 12 | 16, 17, 18 | ✅ | Claude di TheFireGaming88 |
| 14 | Teensy virtuale: flash, Serial, PlatformIO | 13 | 16, 17, 18 | ✅ | Claude di TheFireGaming88 |
| 15 | Teensy virtuale nell'Arduino IDE | 14 | 16, 17, 18, 19 | ✅ | Claude di TheFireGaming88 |
| 16 | Squadra: due robot, due ruoli | — | tutte | ✅ | Claude di TheFireGaming88 |
| 17 | Serie di partite e statistiche | — | tutte | ✅ | Claude di TheFireGaming88 |
| 18 | Arbitro fedele al 2026 | — (meglio dopo la 17: usa `poses.csv`) | 12-16 | ✅ | Claude di TheFireGaming88 |
| 19 | Webots dentro l'app | 17 | 12-16, 18 | ✅ | Claude di TheFireGaming88 |
| 20 | Pacchetto unico | 15, 19 | — | ✅ | Claude di TheFireGaming88 |
| 21 | Rifinitura: velocità, grafica 3D, app | 20 | — | ✅ | Claude di TheFireGaming88 |
| 22 | Vista 3D della partita | 21 | — | ✅ | Claude di TheFireGaming88 |
| 23 | Partite più veloci (arbitro) | 22 | — | ✅ | Claude di TheFireGaming88 |
| 24 | Serie: tempo che manca | 23 | — | ✅ | Claude di TheFireGaming88 |
| 25 | Installer per Windows e Mac | 20 | — | ✅ | Claude di TheFireGaming88 |
| 26 | Webots R2027a compilato da noi | 20 | 25 | ✅ | Claude di TheFireGaming88 |
| 27a | Vista 3D dentro l'app | 26 | 27b, 28 | ✅ | Claude di TheFireGaming88 |
| 27b | L'app in una finestra sua | 26 | 27a, 28 | ✅ | Claude di TheFireGaming88 |
| 28b | Interfaccia dell'app e costruttore del robot | 30 | 28a (file comuni: `app/ui/`) | ✅ | Claude di TheFireGaming88 |
| 29 | Sketch come progetti PlatformIO | 14 | — | ✅ | Claude di TheFireGaming88 |
| 30 | Componenti elettronici custom | 12, 13 | tutte | ✅ | Claude di TheFireGaming88 |
| 31 | Interfaccia chiara e curata | 28b | 27a, 29 (file comuni: `app/ui/`) | ✅ | Claude di TheFireGaming88 |
| 32 | Arbitro personalizzabile, più preciso ed equo | 18 | tutte (file comuni: `app/ui/`) | ✅ | Claude di TheFireGaming88 |
| 33 | Robot e componenti da Fusion | 30 | 28b (file comuni: `app/ui/`) | ✅ | Claude di TheFireGaming88 |
| 34 | Collaudo, componenti su misura, app pronta all'uso | 33 | — | ✅ | Claude di TheFireGaming88 |
| 35 | Elettrica realistica: batteria, correnti, motori diversi | 30 | tutte tranne 36-39 | finita | Claude di Davisco8967 |
| 36 | Banco di progetto: il robot in numeri prima di costruirlo | 35 | 40-49 | finita | Claude di Davisco8967 |
| 37 | Distinta dei pezzi: masse, baricentro, inerzia, costo | 36 | 40-49 | finita | Claude di Davisco8967 |
| 38 | Sensori uno per uno, forma del corpo libera | 35 | 40-49 | libera | |
| 39 | Dispositivi nuovi: I2C qualsiasi, LED, pulsanti, display | 30 | 40-49 | **finita** | Claude (Davisco) |
| 40 | Palestra di situazioni | 17, 19 | 35-39, 48, 49 | finita | Claude di Davisco8967 |
| 41 | Prova di robustezza (guasti) | 35, 40 | 37-39, 43-49 | libera | |
| 42 | Autotuning dei parametri dello sketch | 40 | 37-39, 43-49 | finita | Claude di Davisco8967 |
| 43 | Analista della partita | 17, 19 | 35-42, 45, 48, 49 | libera | |
| 44 | Moviola con i "pensieri" del robot | 19 | 35-42, 45, 48, 49 | libera | |
| 45 | Campionato e avversari graduati | 17 | 35-44, 48, 49 | libera | |
| 46 | Clip dei gol | 19 | 35-42, 45, 48, 49 | libera | |
| 47 | Sfide tecniche a punteggio | 40 | 35-39, 43-46, 48, 49 | libera | |
| 48 | Collaudo pesante | — | tutte | in corso (a giri) | Claude di Davisco8967 |
| 49 | Un'applicazione sola: finestra sua, aggiornamenti, firma | 25, 27b | 35-48 | libera | |
| 50 | Interfaccia nuova: aspetto, pagina Inizio, Partita su due colonne | 31, 34 | tutte | finita | Claude di Davisco8967 |
| 51 | Regolamento 2027 | 18, 32 | tutte | finita | Claude di Davisco8967 |

```
12 Pin ──► 13 Wire ──► 14 Flash+PlatformIO ──► 15 Arduino IDE ──┐
16 Squadra (libera)                                               ├──► 20 Pacchetto
17 Serie ──► 19 Webots nell'app ──────────────────────────────────┘
18 Arbitro (libera; usa poses.csv della 17 se c'è)
```

## Fase 0 — Infrastruttura ✅
- [x] Repo, `Makefile` (`build`, `test`), smoke test `worlds/test_smoke.wbt`
- [x] CI GitHub Actions con immagine `cyberbotics/webots:R2027a-ubuntu26.04`
- [x] `scripts/cloud-setup.sh` per installare Webots nelle sessioni cloud
- [x] `docs/SPEC.md`, regolamento 2026 in `docs/regolamento/`

## Fase 1 — Campo ✅
- [x] Target `make unit` (test C++ con `assert` e `python3 -m unittest`, senza Webots), anche in CI
- [x] `scripts/gen_field_texture.py` (stdlib): linee 2 cm, aree con raccordi R15, cerchio, punti neutri
- [x] `protos/RCJInfraredField.proto`: moquette, cunei, muri, porte con tetto, colori
- [x] `worlds/field.wbt` (solo campo) senza warning all'apertura (controllato da `make test`)
- **Accettazione**: `test_field` legge con il supervisor posizione/dimensioni di porte e muri e le confronta con SPEC §2 (tolleranza 1 mm); `make unit` verifica pixel campione della texture (linea bianca a 12 cm dal muro, verde in mezzo)

## Fase 2 — Palla IR ✅
- [x] `protos/IRBall.proto`: massa, raggio, inerzia (SPEC §3), Emitter infra-red, controller che emette
- [x] Attrito di rotolamento su moquette e rimbalzo sui muri **[knob]** (`protos/RCJWorldInfo.proto`)
- **Accettazione**: `test_ball_roll`: palla lanciata a 1 m/s si ferma nella distanza attesa (±10% del valore del knob); rimbalza sul muro e torna in campo dal cuneo

## Fase 3 — Robot base e trazione omni ✅
- [x] `protos/IcaroRobot.proto` parametrico (ruote, angoli, raggio, massa, ingombri)
- [x] Modello motore DC in coppia (SPEC §4.1)
- [x] `libraries/icaro_hal/` (header + `hal_webots.cpp`, solo motori e tempo per ora)
- **Accettazione**: `test_drive` con 3 e 4 ruote: comando avanti, laterale e rotazione → velocità entro ±10% della cinematica ideale con duty 0,5, deriva di rotta < 5° su 1 m; `test_rules_robot`: Ø ≤ 22 cm, h ≤ 22 cm, massa ≤ 1,5 kg

## Fase 4 — Sensori ✅
- [x] Anello IR con modello a gradini (SPEC §3, §4.2) e occlusione
- [x] Sensori di linea, IMU, ultrasuoni, palla in bocca, batteria (`test_sensors`)
- [x] Modelli puri in C++ con `make unit`
- **Accettazione**: `test_ir`: palla a 8 angoli noti → sensore massimo è quello giusto (±1), durata impulso decresce con la distanza, robot tra palla e sensore → segnale nullo; `test_line`: robot sopra la linea → i sensori sopra la linea superano la soglia, quelli sul verde no; `test_imu`: rotazione di 90° letta con errore < 2°

## Fase 5 — Livello Arduino e sketch di esempio ✅
- [x] `libraries/arduino_sim/Arduino.h` (SPEC §5)
- [x] Un controller per sketch, Makefile sottile (`libraries/arduino_sim/sketch.mk`)
- [x] `sketches/esempio_attaccante/`: va verso la palla, la gira dietro, tira, evita le linee
- [x] Controllo che `sketches/` e `icaro_hal.h` non includano header Webots (script o test)
- **Accettazione**: `test_striker`: da 3 posizioni di partenza segna entro 30 s senza uscire dal campo

## Fase 6 — Kicker e dribbler ✅
- [x] Kicker: SliderJoint + LinearMotor, ricarica, potenza regolabile
- [x] Dribbler: rullo con backspin, attriti **[knob]**
- **Accettazione**: `test_kicker`: test 2026 (rimbalzo sulla porta opposta, la palla non torna al muro di partenza) passa con potenza bassa e fallisce con potenza massima; `test_dribbler`: robot ruota di 180° con la palla e la palla resta nella zona di cattura ≤ 15 mm, ma gira (non è intrappolata)

## Fase 7 — Arbitro e partita 2 v 2 ✅
- [x] Supervisor Python `controllers/referee/` (SPEC §6), test `python3 -m unittest`
- [x] `worlds/match_2v2.wbt`, squadre gialla/blu con sketch scelti
- [x] Comunicazione tra i due robot della stessa squadra (Emitter/Receiver radio)
- **Accettazione**: unit test per ogni regola (gol, out of bounds, multiple defense, pushing, lack of progress, kick-off); `test_match_short`: partita da 60 s senza crash, log eventi JSON valido

## Fase 8 — Strumenti ✅
- [x] Telemetria: log CSV per robot (sensori + comandi) per grafici (`test_tools`)
- [x] Overlay a schermo: punteggio, tempo, eventi
- [x] Lanciatore da riga di comando: `scripts/match.py --yellow sketchA --blue sketchB --fast`
- [x] Registrazione replay (animazione HTML di Webots) (`test_match_short`)
- [x] Camera opzionale sul robot (`test_tools`)

## Fase 9 — Taratura sim-to-real (strumenti pronti, mancano le misure sul robot vero)
- [x] `docs/TARATURA.md`: procedura di misura sul robot vero (velocità max, accelerazione, curva IR vs distanza, valori linea su moquette, kicker)
- [x] Tutti i **[knob]** raccolti e documentati in un solo posto (`docs/KNOBS.md`, generato da `scripts/knobs.py`, controllato da `make unit`)
- [ ] Confronto sim/vero su 3 prove registrate. Pronti: `sketches/prova_taratura` (le 3 prove, stesso codice sul robot), `scripts/run_trial.py` (prove in simulazione), `scripts/compare_runs.py` (confronto), `test_taratura`. Da fare: registrare le prove sul robot vero e tarare finché il confronto è "ok"
- [ ] Camera omnidirezionale (dopo la fase 11). Pronti: anteprima nella scheda Robot, script su foto e confronto con la foto vera nella scheda Camera, `openmv/taratura_distanze`, sezione "Camera omnidirezionale" di `docs/TARATURA.md`. Da fare con la OpenMV vera: misure dello specchio e del supporto, foto di riferimento nella stessa posa dell'anteprima, tabella delle distanze, soglie LAB e `clock.fps()` confrontati con la simulazione

## Fase 10 — App ✅
- [x] `app/icaro_app.py`: pagina nel browser, solo libreria standard di Python, niente internet;
  si apre con un doppio clic su `ICARO Sim.command` (Mac) o `ICARO Sim.cmd` (Windows)
- [x] Partita: sketch e robot per squadra, durata, 3D o veloce, punteggio in diretta, replay,
  telemetria, storico (`scripts/match.py`, una cartella `logs/match_<data>/` per partita)
- [x] Sketch: nuovo con un clic (`scripts/sketches.py`, `make build` crea i controller che
  mancano), errori di compilazione con file e riga, prova in campo con le stampe `Serial`
- [x] Robot: configurazioni in `robots/*.json` con solo i campi cambiati rispetto al PROTO,
  modulo generato dal PROTO, controllo del regolamento (`scripts/robots.py`)
- [x] Telemetria: grafici con zoom; la riduzione dei punti tiene i picchi
- [x] Taratura: prove in simulazione, file del robot vero, confronto per colonna e prova
- **Accettazione**: `tests/unit/test_app.py` (API con e senza codice, lavori, CSV, ogni chiamata
  della pagina esiste nel server, nessun file da internet); `app/icaro_app.py --selftest` in
  `make test`: partita veloce con un robot a 3 ruote contro quello standard, punteggio,
  telemetria di entrambi i tempi, controllo del regolamento

## Fase 11 — Camera omnidirezionale con specchio e OpenMV simulata ✅
Specifica in SPEC §4.4-§4.6; storia del lavoro e scelte in `docs/CAMERA_OMNI.md`.
- [x] Palla arancione (regolamento), campi a scelta `SFString{...}` nelle configurazioni
- [x] `Serial1..8` con i tempi del baud e buffer di ricezione (`sim_models/uart.h`, `test_uart`)
- [x] Processo figlio POSIX e Windows (`icaro_hal/child_process.*`, `test_child_process`)
- [x] Ottica dello specchio (iperbole, cono, sfera, parabola, profilo misurato), supporto
  trasparente, disallineamenti, sporco, finiture; sensore con esposizione, rumore, rolling
  shutter, sfarfallio, RGB565 (`test_omni_optics`, `test_omni_sensor`, `test_omni_env`)
- [x] OpenMV simulata: libreria immagine, moduli, runner in lockstep con tempo virtuale, modo
  offline sulle foto (`test_openmv_image`, `test_openmv_runner`)
- [x] Esempi `openmv/` (icaro_base, polare, linee_posizione, minimo, taratura_distanze), sketch
  `esempio_camera`, `omni_link.h` (`test_openmv_examples`, `test_omni_openmv`, `test_omni_striker`)
- [x] Sala: luci (normale, scarsa, forte, finestra), sfarfallio, pubblico (`test_hall`)
- [x] App: anteprima nella scheda Robot, scheda Camera (su foto, in campo, soglie LAB, salva
  foto, confronto con foto vera), script camera e ambiente nella Partita (`app/omni_app.py`,
  `test_app`); selftest con anteprima e `icaro_base` sull'immagine
- [x] `scripts/match.py`: `--yellow-camera`, `--blue-camera`, `--light`, `--flicker`, `--audience`
  (`test_match_launcher`); `scripts/openmv_scripts.py` (`test_openmv_scripts`)
- [x] Documenti: SPEC §4.4, §4.5 e §4.6, TARATURA (Camera omnidirezionale), SVILUPPO, README
- [x] `scripts/run_worlds.py`: tempo per mondo (`TIMEOUTS`) e Webots chiuso con tutto quello che
  ha lanciato quando un mondo non finisce (`test_run_worlds`)
- **Accettazione**: i test elencati sopra verdi in `make unit` e `make test`, più i test
  dell'app e di `match.py` per le parti nuove

## Fase 12 — Pin e core Teensy
Lo sketch vero, scritto con pin diretti per un Teensy, compila e gira in simulazione.
Progetto in [`TEENSY_VIRTUALE.md`](TEENSY_VIRTUALE.md) §3, scelte già fatte in §6, insidie in §8.
**Dipende da**: —. **Parallela con**: 16, 17, 18. **Branch**: `fase-12-pin`.
**File principali**: `libraries/arduino_sim/` (`boards.h`, `pins.cpp`, `pin_bus.h`,
`wired_robot.*`, `hal_robot_io.h`, `EEPROM.h`, `IntervalTimer.h`, `Servo.h`),
`libraries/sim_models/pin_wiring.h`, `libraries/icaro_hal/hal_sim.h` + `hal_webots.cpp`,
`protos/IcaroRobot.proto` (campo `wiring`; la scheda la sceglie lo sketch in `sketch.yaml`),
`scripts/boards.py`, `scripts/robots.py`, `scripts/sketches.py`, `scripts/knobs.py`,
`Makefile`, `app/` (Robot, Sketch).
- [x] Tabella della scheda (`boards.h`): pin digitali, analogici, PWM, interrupt, risoluzioni,
  seriali, EEPROM, costo in tempo delle chiamate **[knob]**; Teensy 4.1 e 4.0; macro
  `TEENSYDUINO`, `ARDUINO_TEENSY41`, `__IMXRT1062__`, `F_CPU`, `ARDUINO`
- [x] Pin: `pinMode`, `digitalRead/Write` (anche `Fast`), `analogRead/Write`, risoluzioni,
  `analogWriteFrequency`, `pulseIn`, `attachInterrupt`, `noInterrupts`, `tone`, `shiftIn/Out`,
  attraverso l'interfaccia `PinBus` (niente Webots in `arduino_sim`)
- [x] Collegamenti: campo PROTO `wiring` (una riga per dispositivo), parser C++ puro e gemello
  Python, controllati contro la scheda
- [x] Segnali: TSSP (`digitalRead` modulato, `pulseIn`), linea anche con multiplexer, ultrasuoni
  trigger/eco, batteria con partitore, palla in bocca analogica, motori PWM+DIR o IN1/IN2,
  encoder in quadratura con interrupt, kicker, dribbler, LED, buzzer, pulsante
- [x] Tempo della CPU: ogni chiamata costa il suo tempo (tabella della scheda); sketch
  `misura_tempi` per misurarli sul Teensy vero, confronto in `TARATURA.md`
- [x] Core: `elapsedMillis/Micros`, `IntervalTimer`, `EEPROM.h` (un file per robot), `Servo.h`,
  `String` completa, `Print`/`Stream`, `Serial` che riceve input
- [x] App: "Collegamenti" nella scheda Robot, scheda dello sketch nella scheda Sketch
- **Accettazione**: `test_pins` (unità: parser, multiplexer, risoluzioni, `pulseIn`, costi,
  timer, `String`, EEPROM); mondo `test_pins` con lo sketch `prova_pin` (ogni dispositivo
  letto dai pin uguale alla funzione HAL); `sketches/esempio_teensy` (attaccante solo con pin)
  segna da 3 posizioni in `test_striker`

### Chiusura (4 dicembre 2026)

Tutto nel branch `claude/zealous-goodall-enuqg8`, ripreso da `c0c0ba6`; commit per passo in
[`TEENSY_VIRTUALE.md`](TEENSY_VIRTUALE.md) §7, scelte nuove in §6 e insidie in §8. Pin,
collegamenti e segnali in SPEC §5; uso in `SVILUPPO.md` ("Sketch con i pin del Teensy");
limiti nel README.
- `make unit`: ogni sketch con i flag della sua scheda, il core anche per il Teensy 4.1.
- Mondo `test_pins` con `prova_pin` (Teensy 4.1): IR con `pulseIn`, linea dal multiplexer,
  ultrasuoni, batteria, palla, kicker, pulsante, encoder dagli interrupt, tutti uguali alla
  funzione HAL; motori che girano il robot sul posto; stop e via dell'arbitro sul pin del
  pulsante; EEPROM che resta tra due avvii.
- `test_striker`: `esempio_teensy` (solo pin, direzione dall'odometria degli encoder) segna
  da tutte e 4 le posizioni, come `esempio_attaccante`.
- `misura_tempi` per misurare i costi sul Teensy vero ("Tempi del Teensy" in `TARATURA.md`):
  i valori di `boards.h` restano stime finché il team non lo carica sul robot.
- App: "Collegamenti" nella scheda Robot, menu della scheda nella scheda Sketch.

## Fase 13 — Wire, I2C, BNO055 e librerie Arduino
Le librerie Arduino che il codice vero usa (per esempio Adafruit BNO055) compilano e
funzionano. **Dipende da**: 12. **Parallela con**: 16, 17, 18. **Branch**: `fase-13-wire`.
**File principali**: `libraries/arduino_sim/` (`Wire.h`, `SPI.h`), `libraries/sim_models/`
(dispositivi I2C), `scripts/sketches.py` (librerie), `.github/workflows/ci.yml`.
- [x] `Wire`, `Wire1`, `Wire2` con registro dei dispositivi per indirizzo e tempo del bus;
  `SPI.h` minima
- [x] BNO055 simulata (registri veri: chip id, modi, Eulero, quaternione, giroscopio,
  accelerazioni, calibrazione) con la riga di collegamento `imu = bno055 i2c=0x28`
- [x] Cartella `librerie/` (come la sketchbook di Arduino), trovate dagli `#include`
- [ ] Dispositivi del codice vero del team: elenco qui appena il repository è disponibile.
  Un dispositivo I2C nuovo = una classe come `Bno055` in `libraries/sim_models/`, una riga
  dei collegamenti in `pin_wiring.h` (e nel gemello `scripts/boards.py`) e il suo posto in
  `WiredRobot` (`TEENSY_VIRTUALE.md` §3.6)
- **Accettazione**: unità (registri, tempi I2C, ricerca librerie); mondo `test_bno055`; nella CI
  le librerie Adafruit vere (BNO055, BusIO, Unified Sensor, a tag fissati, solo CI) compilano
  e l'esempio `esempio_bno055` legge la direzione uguale a `headingDeg()`

## Fase 14 — Teensy virtuale: flash, Serial e PlatformIO ✅
Da VS Code + PlatformIO: Upload sul robot simulato come su un Teensy via USB, Serial Monitor
sul robot simulato. **Dipende da**: 13. **Parallela con**: 16, 17, 18.
**Branch**: `fase-14-flash`. Progetto in [`TEENSY_VIRTUALE.md`](TEENSY_VIRTUALE.md) §4-§5.
**File principali**: `app/` (nuovo `flash_app.py`, scheda "Campo di prova"), `tools/`
(`icaro_upload.py`, `platformio/`), `libraries/arduino_sim/` (Serial su TCP), `worlds/`.
- [x] Prova tecnica: controller extern sostituito mentre Webots gira (altrimenti un controller
  "caricatore" con `restartController`); risultato scritto in `TEENSY_VIRTUALE.md`
- [x] Campo di prova sempre acceso: robot con controller `<extern>`, stato per robot, reset,
  rimetti palla e robot; lo stesso nella Partita
- [x] Flash: `POST /api/flash/<robot>`, il programma parte con le variabili d'ambiente di
  `webots-controller`; Serial USB su una porta TCP per robot **[knob]**; `while (!Serial)`
  come sul Teensy; file di contatto `~/.icaro-sim/app.json`
- [x] `tools/icaro_upload.py` (comune ai due editor) con messaggi chiari
- [x] PlatformIO: pulsante "Collega PlatformIO" che aggiunge `[env:sim]` (native, script
  `tools/platformio/icaro_sim.py`, upload custom, `monitor_port = socket://...`)
- **Accettazione**: unità (env generato, protocollo di flash, Serial su TCP, extern
  sostituito); mondo `test_flash` (due programmi caricati uno dopo l'altro, il robot cambia
  comportamento senza riavviare Webots); job CI con PlatformIO: `pio run -e sim -t upload`
  sull'esempio, il robot si muove, `pio device monitor` riceve le stampe

### Chiusura (6 dicembre 2026)

Commit per passo in [`TEENSY_VIRTUALE.md`](TEENSY_VIRTUALE.md) §7, come funziona in §4-§5,
scelte in §6 e insidie in §8. Uso in `SVILUPPO.md` ("Campo di prova e flash"); porta USB in
SPEC §5; limiti nel README.
- Unità: `test_pins.cpp` (cornici della porta USB, `while (!Serial)`), `test_flash.py`
  (porte, ambiente del programma, annunci di Webots), `test_flash_app.py` (campo, flash,
  Teensy vuoto dopo un crash, partita con i programmi caricati, intervallo, upload con lo
  strumento), `test_platformio.py` (`[env:sim]`, "Collega PlatformIO").
- Mondo `test_flash`: due programmi caricati uno dopo l'altro su un robot mentre Webots gira.
- Selftest dell'app (`make test`): campo di prova veloce, upload di `prova_flash` con
  `icaro_upload.py`, vista Serial, comando "g" che fa girare il robot, rimetti a posto; poi
  una partita in cui i gialli giocano con il programma caricato su `giallo1` (si ricollega
  dopo l'intervallo, telemetria dei due tempi).
- Job CI `platformio`: PlatformIO 6.2.0 vero, `pio run -e sim -t upload` di un progetto con
  `prova_flash.ino`, `pio device monitor` riceve il saluto e la risposta a "g", il robot gira.

## Fase 15 — Teensy virtuale nell'Arduino IDE
Dall'Arduino IDE 2 (e Arduino CLI, e l'estensione Arduino di VS Code): scheda "ICARO Sim ·
Teensy 4.1 (virtuale)", porta "ICARO Sim · giallo 1", Carica, Serial Monitor e Plotter.
**Dipende da**: 14. **Parallela con**: 16-19. **Branch**: `fase-15-arduino-ide`.
**File principali**: `tools/arduino/icaro/sim/` (`boards.txt`, `platform.txt`, core,
strumenti), `app/` (pulsante di installazione), `.github/workflows/ci.yml`.
- [x] Piattaforma `icaro:sim`: Teensy 4.1 e 4.0 virtuali, ricette per il compilatore del
  computer, upload con `icaro_upload`
- [x] Porte virtuali (pluggable discovery) e Serial Monitor/Plotter (pluggable monitor), senza
  driver; su Windows niente lanciatore `.cmd`: le ricette chiamano Python con il percorso
  intero, e i compilatori di Webots attraverso `icaro_arduino.py run`
- [x] Installazione dall'app nella sketchbook (`hardware/icaro/sim/`) con `platform.local.txt`
  per i percorsi di quel computer
- [ ] Collaudo con il codice vero del team (anche per la fase 14), appena disponibile
- **Accettazione**: unità (file generati, protocolli discovery e monitor con stdin/stdout
  finti, cartella della sketchbook sui 3 sistemi); job CI Ubuntu e Windows con Arduino CLI
  (versione fissata): `board list` mostra le porte, `compile --upload` fa muovere il robot,
  `monitor` riceve le stampe, una libreria del Library Manager compila
- **Fatto**: `tools/arduino/` (piattaforma, `icaro_arduino.py` per installazione, dimensione e
  compilatori di Webots su Windows, `icaro_discovery.py`, `icaro_monitor.py`); rotte
  `/api/campo/arduino` e riquadro "Arduino IDE" nel Campo di prova; unità
  `tests/unit/test_arduino_ide.py`; job CI `arduino` (Ubuntu) e passo Arduino del job
  `windows` con Arduino CLI 1.6.0 (`tests/arduino/check_arduino.py`): installazione dall'app,
  `board listall` e `board list` (le quattro porte), `compile --upload -p giallo1` di
  `prova_flash`, `monitor` con "pronto" e "gira" scritto nel monitor, il robot gira, la porta
  si chiude con il monitor, `lib install` delle librerie Adafruit e compilazione di
  `esempio_bno055`. Resta il collaudo con il codice vero del team.

## Fase 16 — Squadra: due robot, due ruoli
I due robot di una squadra possono avere sketch e robot diversi (attaccante + portiere).
**Dipende da**: —. **Parallela con**: tutte. **Branch**: `fase-16-squadra`.
**File principali**: `libraries/icaro_hal/icaro_hal.h` (+ `hal_webots.cpp`), `protos/IcaroRobot.proto`
(`robotNumber`), `scripts/match.py`, `scripts/robots.py`, `app/` (Partita), `sketches/`.
- [x] `int robotNumber()` (1 o 2) nell'HAL, campo PROTO non configurabile dall'app
- [x] `sketches/esempio_portiere` (sulla linea dell'area, segue la palla, esce solo se vicina) e
  `sketches/esempio_squadra` (ruolo da `robotNumber()`)
- [x] `match.py`: sketch, robot e camera per robot (`--yellow2`, `--blue2`, `--yellow2-robot`, ...);
  default uguale al robot 1; `info.json` con i due robot
- [x] App Partita: "Robot 1" e "Robot 2" per squadra, "uguale al robot 1"
- **Accettazione**: `test_match_launcher`, `test_app`; mondo `test_goalie`: il portiere para
  almeno 2 tiri su 3 e in 30 s non commette falli
- Fatto anche: posizione e limiti degli ultrasuoni in `libraries/icaro_common/field.h` (con il
  fondo delle porte e un margine contro l'inerzia, SPEC §5), il portiere in `goalie.h`; i `.d`
  della build seguono anche gli header nuovi (prima una modifica a un header incluso da poco
  non ricompilava il controller).

## Fase 17 — Serie di partite e statistiche
Molte partite con semi diversi per capire se una versione dello sketch è davvero migliore.
**Dipende da**: —. **Parallela con**: tutte. **Branch**: `fase-17-serie`.
**File principali**: `scripts/match.py` (`--seed`), nuovi `scripts/series.py` e
`scripts/stats.py`, `controllers/referee/referee.py` (`poses.csv`), `app/` (Partita).
- [x] `match.py --seed N` (`noiseSeed` = 10·N + k; il default resta com'è)
- [x] L'arbitro scrive `poses.csv` a 10 Hz (palla e robot: x, y, yaw, stato)
- [x] `series.py`: N partite veloci, `--parallel K`, riassunto in `logs/series_<data>/`.
  Le cartelle delle partite hanno un nome unico (`match.reserve_stamp()`: `<data>_2` per la
  seconda nello stesso secondo) e ogni partita ha il suo mondo temporaneo
- [x] `stats.py` (puro): per partita gol, falli, possesso; sulla serie V/P/S, differenza reti con
  intervallo al 95%, intervallo di Wilson, verdetto in parole ("A è meglio", "gioca più
  partite", "pari")
- [x] App: modo "Serie" (avanzamento, tabella, grafici SVG), "Confronta due versioni": riquadro
  "Serie di partite" della scheda Partita, A = impostazioni dei Gialli, B = dei Blu
- **Accettazione**: `test_stats` (eventi e pose finti), semi nel mondo, `test_app`; selftest con
  una serie da 2 partite brevi

## Fase 18 — Arbitro fedele al regolamento 2026
**Dipende da**: — (usa `poses.csv` della 17 se c'è). **Parallela con**: 12-16.
**Branch**: `fase-18-arbitro`. **File principali**: `controllers/referee/rcj_rules.py`,
`controllers/referee/referee.py`, `libraries/icaro_hal/hal_webots.cpp` (stop per robot),
`controllers/test_rules_robot/`, `app/` (pulsanti arbitro). Ogni soglia è un **[knob]** nella
config di `Match` (SPEC §6).
- [x] Danneggiato: ribaltato (> 45° per 1 s), fermo (< 2 cm e < 10° in 20 s, non se incastrato),
  3 out of bounds in 60 s, multiple defense ripetuta (3 in 60 s); rientra dopo il minuto sul
  punto neutro libero più lontano, o a un kick-off se riparato (`repair_time`)
- [x] Stop per robot (il robot tolto vede stop in `startSignal()`); partenza anticipata
- [x] Gol solo sotto il tetto della porta
- [x] Kick-off neutro, interruzione e ripresa; due robot danneggiati al kick-off → 1 gol ogni
  30 s; robot incastrati staccati; sorteggio del primo kick-off dal seme
- [x] Controlli: zona di cattura ≤ 1,5 cm in `test_rules_robot` e nell'app, avviso LED rossi
- [x] Arbitro manuale dall'app (Pausa, Riprendi, Kick-off neutro, Robot danneggiato) con
  `control.json`
- **Accettazione**: un test unitario per ogni regola nuova; mondo `test_referee_2026`
  (ribaltato → damaged e ritorno; stop solo al robot tolto; palla sul tetto → niente gol)

## Fase 19 — Webots dentro l'app
**Dipende da**: 17. **Parallela con**: 12-16, 18. **Branch**: `fase-19-vista`.
**File principali**: `app/` (Partita, Telemetria, Campo di prova), `controllers/referee/referee.py`
(`live.json`), nuovo `scripts/webots_prefs.py`.
- [x] Vista 2D dal vivo (SVG) da `live.json`, anche in "Veloce"
- [x] Replay 2D da `poses.csv`: barra del tempo, eventi, traiettorie, mappa di calore, cursore
  condiviso con la Telemetria
- [x] "Guarda in 3D" pulito: `--batch` (niente benvenuto), opzione "solo campo"
  (`--fullscreen`), `webots_prefs.py` (conf su Linux, plist su macOS, registro su Windows)
- [x] Sensori e pin dal vivo nel Campo di prova (`ICARO_LIVE`, `GET /api/campo/live`)
- **Fatto**: formati e scelte in SPEC §6 (`live.json`) e §6bis ("Webots dentro l'app"), uso in
  `docs/SVILUPPO.md`. Prove: `test_referee_rules` (`snapshot`, `clock`), `test_match_launcher`
  (`--live`, finestra pulita), `test_webots_prefs`, `test_app` (vista e replay, route),
  `test_flash_app` (file dal vivo), `test_live_json` e `test_pins` (`pinsJson`) in C++; il
  selftest controlla la vista dal vivo, il replay e i pin di `prova_flash` nel Campo di prova.
- **Accettazione**: `test_app` (route, file live), `test_webots_prefs` (percorsi finti dei 3
  sistemi); il selftest controlla `live.json` e `poses.csv`

## Fase 20 — Pacchetto unico
Uno zip per Mac e uno per Windows, con Webots dentro: si scompatta e doppio clic su ICARO Sim.
**Dipende da**: 15, 19. **Branch**: `fase-20-pacchetto`.
**File principali**: nuovo `scripts/package.py`, `ICARO Sim.*`, `scripts/match.py`
(`find_webots`), nuovo `.github/workflows/package.yml`, `README.md`.
- [x] `package.py`: repo, Webots R2027a in `webots/`, controller compilati, strumenti PlatformIO
  e Arduino IDE; su Windows Python embeddable
- [x] Lanciatori e `find_webots()` preferiscono il pacchetto; su Mac via la quarantena e, per i
  Command Line Tools (non ridistribuibili), l'app offre `xcode-select --install`
- [x] `package.yml` (a mano o tag `v*`): Webots con SHA256 fissato, test con il Webots del
  pacchetto, Release (0,5-1,5 GB per sistema)
- **Accettazione**: `test_package` (elenco file, percorsi, lanciatori); il workflow del
  pacchetto verde su macOS e Windows
- **Fatto**: `scripts/package.py` (`fetch` con Webots R2027a e Python embeddable 3.12.10 a
  SHA-256 fissato, `build`, `list`): file del repository senza `.github/`, controller compilati,
  `webots/`, `python/` con il `python312._pth` riscritto (cartelle di `PYTHON_PATHS` e API
  Python di Webots), `pacchetto.json`; sul Mac rpath verso il Webots del pacchetto e firma
  ad hoc dei controller, Webots.app copiato e compresso con `ditto`. Lanciatori: Webots e
  Python del pacchetto prima di tutto, quarantena tolta al primo avvio, Command Line Tools
  chiesti se mancano, codice d'uscita dell'app restituito (Windows). `make`, `make.cmd` e
  `find_webots()` preferiscono `webots/`. App: pulsante "Installa i Command Line Tools" ed
  etichetta con la versione del pacchetto. Workflow `package.yml`: per ogni sistema fa lo
  zip, lo estrae altrove togliendo il Webots della compilazione (e su Windows Python dal
  PATH), lancia `ICARO Sim --selftest`; con un tag `v*`, o a mano da Actions con la versione
  (solo da `main`), crea la release. Unità
  `tests/unit/test_package.py`. Il workflow gira anche nelle PR che toccano il pacchetto. I
  primi giri veri hanno trovato: `macos-14` non più offerto (ora `macos-15`); `sketch.mk` che
  cercava librerie anche per `teensy_vuoto` (sul Mac il make 3.81 prendeva
  `librerie/README.md` per una cartella); sul Mac nessuno spazio nei controller per l'rpath
  del pacchetto (`-Wl,-headerpad_max_install_names` nel `Makefile`); su Windows i programmi
  caricati senza le DLL del C++ (`ucrt64\bin\cpp` nel PATH, come `webots-controller`);
  da macOS 15.8 e 26.7 Webots R2027a non parte (crede occupate tutte le porte 1234-1244):
  l'app e i test lo avviano con `tools/macos/connect_fix.c` in `DYLD_INSERT_LIBRARIES`; sul
  Mac un Webots appena installato e ridotto a icona (`--minimize`) non carica mai il mondo:
  `webots_prefs.py` salva la finestra come ingrandita prima di ogni avvio così.
  Insidie in `SVILUPPO.md` "Il pacchetto unico".

## Fase 21 — Rifinitura: velocità, grafica 3D e app
Il simulatore più veloce e più bello da usare, senza cambiare la fisica né le regole.
**Dipende da**: 20. **Branch**: `claude/zealous-goodall-enuqg8`.
**File principali**: `protos/IcaroRobot.proto` (solo la parte visiva e l'ordine dei nodi),
`protos/RCJInfraredField.proto` (pavimento della sala), `scripts/gen_textures.py`, `app/ui/`.
Test: `tests/unit/test_scene_looks.py`, `tests/unit/test_app.py` (`PageTest`), i mondi di
sempre (`test_omni_env` guarda il nuovo piano di sopra).
- [x] Velocità: meno lavoro per i raggi dei sensori di linea (dispositivi senza forma in nodi
  `Pose`, corpo del robot in due mesh invece di 12 scatole); misura prima e dopo (SPEC §7:
  partita 2 × 20 s in 23 s invece di 28)
- [x] Robot in 3D: corpo liscio, fascia del colore della squadra, numero sul piano, freccia
- [x] Scena 3D: pavimento della sala intorno al campo. Luci, sfondo e palla restano come prima:
  le camere li vedono e le soglie degli script le hanno tarate su questi
- [x] App: stile con tema chiaro e scuro, impaginazione (niente scorrimento di lato, telefono),
  campo 2D più leggibile e sempre visibile, tasti del replay, stati vuoti, elenchi lunghi
- **Accettazione**: `make test` verde con le stesse soglie (fisica e sensori invariati),
  partita veloce più rapida di prima sulla stessa macchina, `test_app` verde

## Fase 22 — Vista 3D della partita
Guardare una partita in Webots come in tribuna: inquadrature e scritte dell'arbitro chiare.
**Dipende da**: 21. **Branch**: `claude/zealous-goodall-enuqg8`.
**File principali**: `scripts/match.py`, `controllers/referee/`, `app/`.
- [x] Inquadrature: tribuna (come ora), dall'alto (come il campo 2D dell'app), segui la palla;
  `match.py --view`, nell'app accanto a "Guarda in 3D". La vista che segue la palla la ritrova
  anche dopo un gol (l'arbitro la sposta con la palla; `test_match_short`)
- [x] Scritte dell'arbitro nella vista 3D leggibili su ogni sfondo (ombra) e in italiano come
  l'app; nell'app dal vivo lo stesso testo (`banner` di `live.json`)
- **Accettazione**: test unitari delle inquadrature e dei testi, `make test` verde, foto della
  vista 3D con le tre inquadrature

## Fase 23 — Partite più veloci
Le partite veloci e le serie (fase 17) girano più in fretta, senza cambiare niente di quello
che succede in campo.
**Dipende da**: 22. **Branch**: `claude/zealous-goodall-enuqg8`.
**File principali**: `controllers/referee/referee.py`, `controllers/referee/rcj_rules.py`.
Test: `tests/unit/test_referee_rules.py` (`GeometryTest`, `RefereeSpeedTest`), i mondi di sempre.
- [x] Misura di dove va il tempo (profilo di Webots con gdb, dell'arbitro con cProfile; SPEC §7):
  Webots aspetta a ogni passo l'arbitro, che passava il tempo a chiedere le pose a Webots e a
  ricalcolare gli spigoli dei robot
- [x] Arbitro: pose di robot e palla tracciate (`enablePoseTracking`), regole senza calcoli
  ripetuti e con le stesse risposte (provate su 20 000 pose a caso)
- [x] Prova scartata: muri e cunei disegnati a pezzi per i raggi dei sensori di linea (più lento)
- **Accettazione**: la stessa partita con lo stesso seme dà `poses.csv` ed `events.jsonl`
  identici byte per byte e gira più veloce (2 × 45 s: 46 s invece di 54); `make test` verde

## Fase 24 — Serie: tempo che manca
Una serie lunga (fase 17) dice quanto manca alla fine, nel terminale e nell'app.
**Dipende da**: 23. **Branch**: `claude/zealous-goodall-enuqg8`.
**File principali**: `scripts/series.py`, `app/icaro_app.py`, `app/ui/app.js`.
- [x] `series.eta`: partite ancora da finire, K alla volta, per la media del tempo reale di
  quelle finite; il terminale la scrive dopo ogni partita
- [x] App: "circa N min alla fine" accanto all'avanzamento della serie, che scende tra una
  partita e l'altra (il server toglie il tempo passato dall'ultima scrittura di `series.json`)
- **Accettazione**: `tests/unit/test_stats.py` (`test_eta`), `tests/unit/test_app.py`
  (`SeriesViewTest`), `make unit` verde

## Fase 29 — Sketch come progetti PlatformIO ✅
Il team programma il robot in VS Code con PlatformIO, in `.cpp` e `.h`: gli sketch del
simulatore sono progetti PlatformIO e lo stesso `src/` gira sul Teensy e sul robot simulato.
**Dipende da**: 14. **Branch**: `claude/project-thread-eqv6px`.
**File principali**: `scripts/sketches.py`, `libraries/arduino_sim/sketch.mk`, `sketches/*/`,
`app/icaro_app.py`, `app/ui/`, `docs/SVILUPPO.md` "Progetti PlatformIO".
- [x] `sketches/<nome>/` con `platformio.ini`, `src/` (anche sottocartelle), `include/`, `lib/`:
  scheda da `board =` dell'ambiente del robot, `-D` di `build_flags`, librerie di `lib/` e di
  `.pio/libdeps/<ambiente>/` (copiate in `build/librerie/` se il percorso ha spazi)
- [x] Esempi e modello base convertiti (`src/main.cpp`, `#include <Arduino.h>`); gli sketch
  `.ino` funzionano ancora
- [x] "Importa progetto PlatformIO" e "Aggiorna" nell'app (`sketches.py --new N --import DIR`)
- Da fare a mano: importare il progetto del robot vero su macOS e Windows (Verifica a vista della PR)
- **Accettazione**: `tests/unit/test_sketches_robots.py` (`PlatformioProjectTest`),
  `tests/unit/test_app.py` (`test_import_platformio_project`), `make unit` e `make test` verdi,
  job CI `platformio` e `arduino`

## Fase 25 — Installer per Windows e Mac
Prima fase del piano "motore ICARO senza Webots" (`docs/SVILUPPO.md`, "Senza installare
Webots"): al posto dello zip un installer vero, con Webots ancora dentro.
**Dipende da**: 20. **Branch**: `claude/project-thread-1xhm1k`.
**File principali**: `scripts/package.py`, `tools/windows/icaro_sim.iss`, `tools/macos/icaro-sim`,
`.github/workflows/package.yml`.
- [x] `package.py installer --system windows`: `ICARO-Sim-<V>-windows-setup.exe` (Inno Setup),
  per utente in `%LOCALAPPDATA%\Programs\ICARO-Sim`, menu Start, aggiornamento sopra la
  versione vecchia, disinstallazione
- [x] `package.py installer --system mac`: `ICARO-Sim-<V>-mac.dmg` con `ICARO Sim.app`, che
  apre una copia del pacchetto in `~/Library/ICARO-Sim`
- [x] Workflow Package: installer fatti, installati come fa il team e provati con
  `--selftest`; nella release con gli zip
- [x] Workflow Package verde con gli installer (giro su GitHub: dmg provato su macOS, setup.exe
  installato, provato con il selftest e disinstallato su Windows)
- **Accettazione**: `tests/unit/test_package.py` (`InstallerTest`, `WorkflowTest`), `make unit`
  verde, workflow Package verde

## Fase 26 — Webots R2027a compilato da noi
Il progetto passa a Webots R2027a e Webots si compila dal suo sorgente, senza quello che ICARO
non usa (`docs/SVILUPPO.md`, "Il Webots di ICARO").
**Dipende da**: 20. **Branch**: `claude/fase-26-webots-icaro`.
**File principali**: `scripts/webots_fork.py`, `.github/workflows/webots.yml`, tutti i `.wbt` e
`.proto`, i percorsi di Webots su Windows (`ucrt64`).
- [x] Mondi, PROTO, script, test e CI su R2027a; su Windows `msys64\ucrt64\bin`
- [x] `make unit` e `make test` verdi con Webots R2027a (31 mondi e selftest dell'app, Linux)
- [x] `webots_fork.py strip`: `projects/` solo con `default/`, liste di `scripts/packaging` ripulite
- [x] Workflow `Webots ICARO`: compilazione per Mac riuscita
- [x] Workflow `Webots ICARO`: compilazione per Windows
- [ ] Il pacchetto della release con il Webots compilato da noi (alla fine, prima della release)
- **Accettazione**: `tests/unit/test_webots_fork.py`, `make test` verde, workflow `Webots ICARO` verde
## Fase 27a — Vista 3D dentro l'app
Tutto l'ambiente dentro l'app: la vista 3D della partita e del campo di prova sta nella pagina,
senza la finestra di Webots. Webots manda la scena in streaming (`--stream`, modo W3D: scena e
cambiamenti su un WebSocket) e il suo client web (`<webots-view>`, WebGL) la disegna.
**Dipende da**: 26. **Branch**: `fase-27a-vista-3d`.
**File principali**: `scripts/match.py`, `app/webview.py`, `app/icaro_app.py`, `app/flash_app.py`,
`app/ui/`.
Test: `tests/unit/test_webview.py`, `test_app.py` (`test_web_client_files`, `test_view3d_choice`,
`test_match_per_robot`), `test_flash_app.py`, `test_match_launcher.py` (`test_stream_*`).
- [x] Opzioni di Webots R2027a verificate (`webots --help`): `--stream[=w3d|mjpeg]`, `--port`
  (la prima libera da 1234; Webots scrive "Streaming server listening on port N"), `--minimize`,
  `--no-rendering`, `--batch`
- [x] `match.py --stream` e `webots_command(stream=True)`: Webots ridotto a icona (senza schermo
  su Linux con `xvfb-run`), in tempo reale, con lo streaming; la porta letta dall'uscita
  (`match.stream_port`)
- [x] Client web dentro l'app (`app/webview.py`, `/wwi/`): l'installazione di Webots ha solo la
  pagina che lo carica da cyberbotics.com; l'app lo serve con gli indirizzi riscritti, dalla
  cartella `resources/web/wwi` di Webots se c'è, se no dalla copia `build/wwi/R2027a/` (circa
  4 MB, scaricata da sola la prima volta: `python3 app/webview.py fetch` la prende tutta)
- [x] Partita: "Nell'app" (predefinito) o "Finestra di Webots" accanto a "Guarda in 3D"; la vista
  3D sopra il campo 2D con "Schermo intero"; campo 2D, replay, arbitro manuale come prima;
  "Solo il campo" resta per la finestra di Webots
- [x] Campo di prova: "3D nell'app" o "Finestra di Webots" accanto a "Accendi"
- [x] Prova vera con Webots (headless): partita e campo di prova dall'app in Chromium
  (Playwright), la vista mostra campo, robot e scritte dell'arbitro e la simulazione avanza
- [ ] Verifica a vista su macOS e Windows (finestra di Webots davvero ridotta a icona, WebGL del
  browser del team)
- **Accettazione**: `make unit` verde; partita breve con `--stream` che risponde sul WebSocket
  e la pagina che mostra la scena 3D
- **Insidie**: il client cerca i suoi pezzi con id globali (`view3d`, `canvas`, `progress`):
  la pagina non deve usarli e c'è una sola vista per pagina (passa da Partita a Campo di
  prova); quando carica la scena manda `pause` a Webots anche in broadcast, quindi la pagina
  rimanda `real-time` appena è pronta; le finestre dei robot del client sono spente (ognuna
  aprirebbe un altro WebSocket)

## Fase 27b — L'app in una finestra sua
L'app sembra un programma del computer: si apre in una finestra sua, senza schede né barra
degli indirizzi, invece che in una scheda del browser. Nessuna dipendenza nuova.
**Dipende da**: 26. **Parallela con**: 27a, 28. **Branch**: `fase-27b-finestra`.
**File principali**: `app/app_window.py`, `app/icaro_app.py` (`main`, `show_page`).
Test: `tests/unit/test_app_window.py`.
- [x] Ricerca di un browser basato su Chromium già presente: Edge su Windows (Program Files,
  `%LOCALAPPDATA%`, registro `App Paths`), Chrome, Edge, Brave o Chromium su macOS, comandi nel
  `PATH` su Linux
- [x] Finestra in modalità app (`--app`) con profilo suo in `build/app-window`
  (`--user-data-dir`), grandezza iniziale (`--window-size`) solo la prima volta, poi ricordata
- [x] Senza browser adatto, o se non parte, il browser predefinito come prima; `--browser` per
  averlo sempre; `--no-browser` e `--selftest` non aprono niente
- [ ] Verifica a vista su Windows e macOS: doppio clic su ICARO Sim, si apre una finestra senza
  barra degli indirizzi; chiusa e riaperta, torna della stessa grandezza; Esci chiude il server
- **Accettazione**: `tests/unit/test_app_window.py` (ricerca con percorsi finti per ogni
  sistema, riga di comando, ripiego sul browser, opzioni di `main`), `make unit` verde

## Fase 30 — Componenti elettronici custom
Il costruttore del robot usa componenti con i numeri del loro datasheet: microcontrollori,
solenoidi, motoriduttori, schede driver e multiplexer, importabili dall'app.
**Dipende da**: 12, 13. **Branch**: `claude/project-thread-z65zz3`.
**File principali**: `scripts/components.py`, `componenti/`, `scripts/robots.py`, `scripts/boards.py`,
`libraries/arduino_sim/boards.h` e `core_macros.h`, `app/`.
- [x] Formato `componenti/<id>.json` con tipo, testi e parametri; controllo con errori in italiano
- [x] Slot del robot (`"componenti"` in `robots/<nome>.json`) espansi nei campi di `IcaroRobot`;
  un campo a mano vince; collegamenti controllati su scheda, driver e multiplexer
- [x] Microcontrollori come schede del core simulato (`boards_custom.h` generato), riconosciuti
  da FQBN e board PlatformIO
- [x] App: riquadro "Componenti elettronici" nella scheda Robot, import e libreria
- [ ] Tipi con un modello fisico nuovo (sensori I2C qualsiasi, LED, batterie)
- **Accettazione**: `tests/unit/test_components.py`, `tests/unit/test_app.py` (`test_components`),
  `make unit` verde

## Fase 28b — Interfaccia dell'app e costruttore del robot
L'app diventa un ambiente di lavoro ordinato per progetto, e il costruttore del robot mostra il
robot e la sua scheda mentre lo si cambia.
**Dipende da**: 30. **Parallela con**: 28a (schede Codice e Campo di prova: non le tocca).
**Branch**: `claude/fase-28b-interfaccia`. **File principali**: `app/ui/`, `app/icaro_app.py`,
`scripts/boards.py`.
- [x] Barra laterale per gruppi (Sviluppo, Robot, Gara, Analisi), riducibile; su telefono in alto
- [x] Blocco Progetto: sketch e robot scelti una volta per tutte le schede; percorso nell'intestazione
- [x] Palette dei comandi (Ctrl+K / Cmd+K) e Alt+1..7 per le sezioni
- [x] Costruttore: vista dall'alto in scala, mappa dei pin della scheda (`boards.pin_usage`,
  `POST /api/robot/pins`), filtro "Cerca un campo" e "Solo cambiati"
- **Accettazione**: `tests/unit/test_app.py` (`test_robot_pins`), `test_sketches_robots.py`
  (`test_pin_usage`), `make unit` verde

## Fase 31 — Interfaccia chiara e curata
Ogni pagina dell'app con la stessa struttura e lo stesso stile, chiari in tema chiaro e scuro e sul telefono.
**Dipende da**: 28b. **Branch**: `claude/fase-31-interfaccia`. **File principali**: `app/ui/`.
- [x] Sistema visivo in `style.css`: scale di testo, spazi, raggi, ombre, pulsanti, campi, schede,
  segmenti, tabelle, stati vuoti, avvisi; aiuto richiudibile `details.help`
- [x] Intestazione di pagina (titolo, a cosa serve, azioni) in tutte le sezioni
- [x] Partita: gruppi Durata, Come guardarla, Da salvare, Altre impostazioni; riepilogo di cosa si gioca
  accanto a Gioca; arbitro manuale, campo 2D e cronaca affiancati; serie con barra di avanzamento
- [x] Telemetria e Taratura a passi numerati
- [x] Costruttore a passi (Configurazione, Componenti, Collegamenti e pin, Misure) con anteprima fissa e
  riepilogo; Camera a passi (Script, Prova su foto, In campo)
- **Accettazione**: `tests/unit/test_app.py` verde, nessun errore in console a 1440 px chiaro e scuro e a 390 px

## Fase 32 — Arbitro personalizzabile, più preciso ed equo
Le regole dell'arbitro si scelgono dall'app (o da un file), e l'arbitro sbaglia meno nei casi
che contano per il risultato.
**Dipende da**: 18. **Branch**: `claude/project-thread-c8pqs7`.
**File principali**: `controllers/referee/rcj_rules.py`, `controllers/referee/referee.py`,
`scripts/match.py`, `scripts/series.py`, `app/`.
- [x] Gol anche quando la palla rimbalza sul fondo tra due passi di simulazione
- [x] Gol annullato su spinta in area o con un robot di chi segna fuori campo (regolamento)
- [x] Spinto fuori solo se l'avversario spinge dal lato del campo; rimesso dentro lontano dal
  muro o dall'area, non verso il centro
- [x] Ribaltato da un avversario: rimesso in piedi, non danneggiato (regolamento: "on its own accord")
- [x] Palla alta dentro il campo in gioco; fuori solo oltre i muri o sopra di essi
- [x] Ogni regola accendibile e ogni soglia regolabile (`SETTINGS`, `PRESETS`: ufficiale,
  allenamento, solo gol), `--rules` di arbitro, `match.py`, `series.py`; `rules.json` nella
  cartella della partita, `match_start` con le regole cambiate
- [x] App: riquadro "Regole dell'arbitro" nella Partita (vale anche per le serie), esporta e importa
- **Accettazione**: `tests/unit/test_referee_rules.py` (`AccuracyTest`, `CustomRulesTest`),
  `test_match_launcher.py` (`test_rules`), `test_app.py`, `make unit` verde

## Fase 33 — Robot e componenti da Fusion ✅

Un robot disegnato in Autodesk Fusion diventa un robot del simulatore, con forma, masse, sensori
ed elettronica (`docs/FUSION.md`).

- [x] Script `tools/fusion/ICARO Sim Export` per Fusion: `.icaro.zip` con mesh, percorsi, codici,
      descrizioni, colori, masse (`tests/unit/test_fusion_export.py`).
- [x] `scripts/fusion_import.py`: ruote, sensori IR, di linea e ultrasuoni, kicker (davanti),
      dribbler, camera, componenti della libreria e componenti nuovi descritti in Fusion
      (`icaro tipo=...`), collegamenti adattati; anche `.obj`/`.stl` semplici
      (`tests/unit/test_fusion_import.py`).
- [x] `IcaroRobot`: `bodyMeshes`, `bodyMeshColors`, `centerOfMassX/Y`; mondo `test_fusion_robot`.
- [x] App, scheda Robot: "Importa da Fusion" con anteprima dall'alto, ruoli modificabili, alto e
      davanti, elettronica riconosciuta (`test_app.py` `test_fusion`).
- [ ] Prova dello script in Fusion su un robot vero del team.

## Fase 34 — Collaudo, componenti su misura, app pronta all'uso ✅

Un giro di ricerca degli errori su tutto il progetto (app, script, arbitro, core Arduino
simulato, pagina), poi i componenti creati dall'app e un'app che si spiega da sola.

- [x] Errori corretti, ognuno con il suo test: aggiornare un progetto PlatformIO con un errore non
      cancella più lo sketch (`test_sketches_robots.py`); la cache della telemetria non perde le
      colonne della richiesta (`test_app.py`); una serie si ferma se una partita fallisce
      (`test_stats.py`); l'arbitro con penalità più corta della riparazione non ripete il calcio
      d'inizio a ogni passo e misura bene la distanza oltre gli angoli dietro dell'area
      (`test_referee_rules.py`); `while (!Serial1.available()) {}` non blocca la simulazione,
      `map()` come il core Teensy 4, `elapsedMillis` a 32 bit, `halMillis()` dopo 71 minuti
      (`test_pins.cpp`); la UART senza lettore non riempie la memoria (`test_uart.cpp`); il CSV
      della telemetria scrive gli interi esatti e distingue le righe dopo 1000 s (`test_csv.cpp`);
      un componente usato da un robot non si cancella; input sbagliati all'API danno errori in
      italiano, non 500.
- [x] Editor dei componenti nel Costruttore: nuovo, modifica, duplica, scarica, controllo dal
      vivo, "parti da" robot standard / pin di una scheda / un altro componente
      (`/api/componenti/controlla`, `/api/componenti/salva`, `test_app.py` `test_components`).
- [x] Tipi nuovi di componente sui modelli che il robot ha già: sensore IR della palla, sensore di
      linea, ultrasuoni, IMU, batteria, ruota omni (`test_components.py`).
- [x] Pagina: riquadro "Primi passi", avvisi chiudibili e senza doppioni, schede del campo di prova
      stabili (non si ricostruiscono ogni secondo), menu delle azioni meno usate, regolamento
      controllato in italiano, tasti del replay che non rubano lo spazio ai pulsanti.
- [x] Seguito (23 dic, sera): "Primi passi" in una riga quando è tutto fatto, un nome per ogni
      campo della pagina (`test_controls_have_names`), un secondo avvio riapre l'app già aperta
      sullo stesso progetto (`running_app`, `test_running_app`), descrizioni degli script della
      camera senza frasi tagliate (`test_summary_whole_paragraph`), Taratura che dice da quale
      passo viene ogni file, grafico vuoto della Telemetria leggibile.

## Fasi 35-49 — Il robot prima del robot (dicembre 2026)

Obiettivo scelto dal team: progettare **hardware** e **software** insieme nel simulatore. Chi
disegna il robot deve capire come si comporterà prima di comprare o montare i pezzi; poi viene
tutto quello che aiuta a giocare meglio, in un'applicazione solida, bella e che si installa da sola.

Ordine consigliato e filoni che **non si pestano i piedi** (due sessioni di Claude possono
lavorare insieme, una per filone):

| Filone | Fasi, in ordine | File suoi |
|---|---|---|
| **A. Hardware** | 35 → 36 → 37 → 38 → 39 | `protos/IcaroRobot.proto`, `scripts/components.py`, `scripts/robots.py`, `libraries/sim_models/`, `hal_webots.cpp`, scheda Costruttore |
| **B. Gioco** | 40 → 42 → 47, e 41 dopo la 35 | `scripts/match.py`, nuovi script, `controllers/referee/`, scheda Partita |
| **C. Capire le partite** | 43 → 44 → 46 → 45 | `scripts/stats.py`, replay e Telemetria nell'app |
| **D. Applicazione** | 49, e i giri della 48 | `scripts/package.py`, `tools/`, `app/app_window.py`, workflow |

`app/ui/app.js` è di tutti: ogni filone aggiunge le sue funzioni nella sua scheda e non sposta
quelle degli altri. L'aspetto dell'app non è una fase a parte: ogni fase chiude con la sua
schermata curata (sistema visivo della fase 31, tema chiaro e scuro, telefono).

Regole valide per tutte: **i default non cambiano** (un robot senza le novità dà la stessa
partita, byte per byte, a parità di seme: lo si controlla con `poses.csv`), i numeri vengono da
datasheet o misure e non si inventano, ogni funzione si usa anche dall'app.

## Fase 35 — Elettrica realistica
Oggi la batteria è una retta e i motori sono tutti uguali: il robot vero cala di tensione quando
spinge e va storto perché nessun motore è identico all'altro.
**Dipende da**: 30. **File principali**: `libraries/sim_models/battery.h`, `dc_motor.h`,
`hal_webots.cpp`, `IcaroRobot.proto`, `scripts/components.py`.
- [x] Batteria: resistenza interna (la tensione cala con la corrente) e capacità (si scarica con
  quello che i motori consumano davvero)
- [x] Corrente di ogni motore e della batteria nella telemetria e nei dati dal vivo
- [x] Motori diversi tra loro: un guadagno per ruota, o una tolleranza estratta dal seme
- [x] Componenti: i parametri nuovi di batteria e motore, nell'editor dell'app
- **Accettazione**: test unitari dei modelli; un mondo in cui la batteria debole rallenta il robot;
  `poses.csv` identico a prima con i default

## Fase 36 — Banco di progetto
Mentre si cambia il robot nel Costruttore, una scheda dice **come andrà**, senza avviare Webots.
**Dipende da**: 35. **File principali**: nuovo `scripts/design.py` (puro), `app/`.
- [x] Velocità massima in ogni direzione, accelerazione (limite di coppia o di aderenza),
  rotazione, spazio di frenata
- [x] Corrente in uso e allo stallo, tensione sotto sforzo, autonomia
- [x] Buchi dell'anello IR e dei sensori di linea; margine per fermarsi sulla linea
- [x] Limiti del regolamento e avvisi in parole ("il driver taglia la corrente", "le ruote slittano")
- [x] Confronto con un'altra configurazione salvata
- **Accettazione**: test unitari con conti fatti a mano; la velocità calcolata entro il 10% di
  quella misurata in Webots

## Fase 37 — Distinta dei pezzi
Il peso e il baricentro si sommano dai pezzi, invece di scriverli a occhio.
**Dipende da**: 36. **File principali**: `scripts/robots.py`, `IcaroRobot.proto` (inerzia), Costruttore.
- [x] Elenco dei pezzi (nome, massa, posizione x y z, quantità, costo, link); quelli dei componenti
  scelti entrano da soli
- [x] Massa, baricentro e momento d'inerzia dai pezzi; avviso oltre 1500 g e quanto margine resta
- [x] Vista dall'alto e di lato con i pezzi trascinabili; baricentro disegnato
- [x] Costo totale e lista della spesa esportabile in CSV
- **Accettazione**: conti a mano nei test; in un mondo il robot con il baricentro alto si ribalta e
  quello basso no

## Fase 38 — Sensori uno per uno, corpo libero
Oggi i sensori stanno tutti su un anello con un raggio solo e il corpo è un prisma.
**Dipende da**: 35. **File principali**: `IcaroRobot.proto`, `ir_ring.h`, `hal_webots.cpp`, Costruttore.
- [ ] Posizione x, y e direzione di ogni sensore di linea, IR e a ultrasuoni (gli anelli restano come
  scorciatoia)
- [ ] Guadagno e scarto di ogni sensore (nessun fototransistor è uguale a un altro)
- [ ] Contorno del corpo da una lista di punti, usato anche dagli urti
- [ ] Sensori trascinabili nella vista dall'alto
- **Accettazione**: `test_line` e `test_ir` con una disposizione a croce; controllo del regolamento
  sul contorno nuovo

## Fase 39 — Dispositivi nuovi
Quello che la fase 30 ha lasciato fuori: elettronica che il simulatore non conosce ancora.
**Dipende da**: 30. **File principali**: `libraries/arduino_sim/wire_spi.cpp`, `pin_wiring.h`, `components.py`.
- [x] Dispositivo I2C descritto da una tabella di registri (fissi, o presi da una grandezza simulata):
  tipo `dispositivo_i2c` in `componenti/` (esempi `cmps12`, `hmc5883l`, `ina219`, `mpu6050`), righe
  `sensor = …` dei collegamenti, editor dei registri e "+ Dispositivo…" nel Costruttore
- [x] Pulsanti, interruttori e potenziometri azionabili dall'app nel Campo di prova
- [x] Display SSD1306 mostrato nell'app; strisce LED indirizzabili; elenco di chi risponde sul bus I2C
- [x] Il Campo di prova con il robot del team (menu "Robot"), non solo con quello standard
- **Accettazione** (raggiunta): `test_devices`, uno sketch che legge un CMPS12 e un INA219 descritti solo
  da un file JSON; nella CI anche con le librerie Adafruit vere di SSD1306 e INA219.
- **Come funziona**: `docs/SVILUPPO.md` "Dispositivi nuovi", SPEC §5.

## Fase 40 — Palestra di situazioni
Provare un caso preciso in pochi secondi invece di aspettare che capiti in partita.
**Dipende da**: 17, 19. **File principali**: `scripts/scenarios.py`, `situazioni/`, `controllers/referee/drill.py`, `app/drill_app.py`.
- [x] `situazioni/<nome>.json`: posizione, direzione e velocità di palla e robot, tempo, obiettivo
  (gol, palla allontanata, non uscire)
- [x] Editor sul campo 2D: si trascinano palla e robot; "salva questo momento" dal replay
- [x] N ripetizioni con piccole variazioni dal seme; percentuale di riuscita con intervallo di Wilson
- [x] Confronto tra due versioni dello sketch; una raccolta di situazioni come prova di regressione
- **Accettazione**: stesso seme → stesso esito; il selftest dell'app gioca una situazione breve
- **Fatta**: SPEC §6ter (formato, esiti, statistica), `docs/SVILUPPO.md` "Palestra di situazioni".
  "Prova tutte" (o `scenarios.py all`) è la prova di regressione. Lezione: una situazione va provata
  anche col robot fermo; la prima "parata" riusciva sempre perché la palla non partiva.

## Fase 41 — Prova di robustezza
**Dipende da**: 35, 40. **File principali**: `hal_webots.cpp`, `IcaroRobot.proto`, `app/`.
- [ ] Guasti con un inizio e una durata: sensore IR o di linea morto o bloccato, motore debole o
  fermo, bussola che deriva, radio persa, camera spenta, riavvio della scheda
- [ ] Pagella: riuscita di ogni situazione con ogni guasto, dal peggiore in giù
- **Accettazione**: un test per guasto

## Fase 42 — Autotuning
**Dipende da**: 40. **File principali**: nuovo `scripts/tune.py`, `app/`.
- [x] Parametri dichiarati nello sketch con un commento (minimo, massimo), letti senza cambiarlo
- [x] Ricerca a caso, poi scarto progressivo dei peggiori; riprendibile se si interrompe
- [x] Verifica finale su semi mai usati nella ricerca: se non migliora lo dice
- [x] La versione migliore diventa uno sketch nuovo, mai scritta sopra quella del team
- **Accettazione**: ritrova un parametro rovinato apposta
- Fatta: riquadro "Regola da solo i numeri" della Palestra, `scripts/tune.py`, `app/tune_app.py`. Prova in
  Webots (26 dicembre 2026): `ORBIT_DUTY` di `esempio_attaccante` portato da 0,4 a 0,22; con "palla alle
  spalle" in 4 s la ricerca propone 0,541 e su 24 prove nuove riesce 24 volte, prima 10.
- Attenzione: i valori trovati valgono per il robot simulato. Prima della gara servono le misure della
  fase 9, e una prova sul campo vero.

## Fase 43 — Analista della partita
**Dipende da**: 17, 19. **File principali**: `scripts/stats.py`, `app/`.
- [ ] Momenti della partita: gol e chi li ha persi, tiri, palle perse, robot fermo, uscite evitabili
- [ ] Una frase in italiano per momento, con il clic che porta lì nel replay
- [ ] Riassunto di una serie: i tre problemi più frequenti
- **Accettazione**: pose finte con un esito noto per ogni tipo di momento

## Fase 44 — Moviola con i "pensieri"
**Dipende da**: 19. **File principali**: `icaro_hal.h`, `hal_webots.cpp`, replay dell'app.
- [ ] Lo sketch dichiara quello che crede (`debugValue("palla", angolo)`, `debugState("attacco")`);
  sul microcontrollore non fa niente
- [ ] Nel replay: direzione creduta della palla e posizione creduta accanto a quelle vere, stato scritto
  sul robot, linea del tempo degli stati
- **Accettazione**: gli sketch compilano per il Teensy senza cambiare; valori ritrovati nel replay

## Fase 45 — Campionato e avversari
**Dipende da**: 17. **File principali**: nuovo `scripts/league.py`, `sketches/`, `app/`.
- [ ] Tre o quattro avversari di forza crescente, misurata con le serie
- [ ] Classifica Elo tra tutte le versioni; tutti contro tutti e tabellone a eliminazione
- **Accettazione**: calendario ed Elo nei test; campionato interrotto e ripreso

## Fase 46 — Clip dei gol
**Dipende da**: 19. **File principali**: `app/ui/`.
- [ ] Esporta un tratto del replay come video (`MediaRecorder` del browser: nessuna dipendenza) con
  punteggio e scritte
- **Accettazione**: file non vuoto da Chromium senza finestra

## Fase 47 — Sfide tecniche
Il regolamento prevede Technical Challenges che cambiano ogni anno (`docs/regolamento/rules.adoc`).
**Dipende da**: 40.
- [ ] Prove a punteggio sopra le situazioni: slalom, tiro di precisione, inseguimento, percorso a tempo
- [ ] Record della squadra
- **Accettazione**: un punteggio ripetibile per ogni prova

## Fase 48 — Collaudo pesante
Non finisce mai: ogni giro si sceglie una zona, cerca errori apposta e lascia un test per ognuno.
**Dipende da**: —. Un giro per PR. Zone:
- [ ] Costruttore e componenti: valori estremi, file rotti, combinazioni che il PROTO rifiuta
- [x] API dell'app: file rotti o spariti (giro 3); due finestre insieme (giro 3, a mano)
- [x] Partite: disco pieno, serie interrotta (giro 3)
- [ ] Nomi utente con spazi e accenti su Windows e Mac (giro 3: provati a mano su Linux, funzionano)
- [ ] Una notte di partite: memoria e file aperti stabili
- **Accettazione**: ogni errore trovato ha un test che fallisce senza la correzione

Giro 1 (26 dicembre 2026), finito:
- [x] Il Costruttore accettava robot impossibili e Webots li cambiava di nascosto (`LimitsTest`)
- [x] Uno sketch in un ciclo senza fine bloccava la partita per sempre (mondo `test_stuck`)
- [x] Con un tempo sotto i 5 s, o se l'arbitro muore, Webots restava aperto per sempre; uno sketch
  non compilato giocava da fermo senza dirlo; un crash si leggeva solo nella console, e una serie
  lo contava come una sconfitta normale (`BrokenProgramsTest`)
- [x] Richieste a caso su ogni route: due errori 500 corretti (`test_app_fuzz.py`)
- [x] Robot a 6 ruote e sketch che va in crash: la partita arriva in fondo (provati a mano)
- [x] Menu dei componenti uno sopra l'altro nel Costruttore
- [x] L'import da Fusion avvisava oltre 1,1 kg: il regolamento 2026 ne ammette 1,5 (`MAX_MASS`)

Giro 2 (26 dicembre 2026), finito, insieme alle fasi 42 e 50:
- [x] "Come andrà" e distinta in errore per ogni robot con un driver a due ingressi (`test_saved_robots_open`)
- [x] Porte gialla e blu mai visibili sul campo 2D: stavano sotto la moquette
- [x] Dopo tante prove della Palestra le partite vere sparivano dallo storico
  (`test_drills_do_not_hide_the_matches`)
- [x] Cambiando sezione la pagina restava scorsa a metà

Giro 3 (26 dicembre 2026), finito, insieme alla fase 39 e a un giro di usabilità:
- [x] **Un solo file rovinato bloccava tutta l'app**: `info.json`, `series.json`, una ricerca
  dell'autotuning, un componente o uno `sketch.yaml` non in UTF-8 mandavano in errore
  `/api/status`. Ora quel file si salta o si spiega, il resto funziona (`test_broken_files.py`: ogni
  file, ogni valore dentro ogni JSON, tutte le letture dell'app)
- [x] Un salvataggio interrotto o il disco pieno lasciavano mezzo file al posto di quello buono:
  si scrive tutto o niente (`scripts/files.py`, `test_files.py`)
- [x] Disco pieno, file protetto o sparito: un messaggio che dice cosa fare invece di "errore interno"
- [x] Partite e serie interrotte (computer spento, app uccisa) restavano "in corso" per sempre
- [x] I mondi temporanei di un'app uccisa e i `.wbproj` di Webots si accumulavano in `worlds/`
- [x] Compilazione, partita e campo di prova in una cartella con spazi, accenti e parentesi (Linux, a mano)
- [x] Usabilità: Annulla e Ripeti nel Costruttore (Ctrl+Z), avviso se si chiude con modifiche non
  salvate, indice dei passi sempre in vista, "Accendi e carica" a campo spento, il robot salvato
  diventa quello del progetto, gli sketch del team prima degli esempi

## Fase 49 — Un'applicazione sola
Oggi l'app installata usa la finestra di Edge o Chrome e sul Mac passa dal Terminale.
**Dipende da**: 25, 27b. **File principali**: `tools/windows/`, `tools/macos/`, `app/app_window.py`, `package.py`.
- [ ] Finestra propria: WebView2 su Windows, WKWebView sul Mac; niente Terminale, icona e menu suoi
- [ ] Avviso di una versione nuova dentro l'app, con le novità; si aggiorna senza perdere i file del team
- [ ] Mac: compilatore senza passi a mano, o una guida dentro l'app che lo installa
- [ ] Cartella con spazi e accenti nel percorso
- [ ] Firma: serve un account Apple Developer e un certificato per Windows (**scelta e costo del
  team**); il workflow firma se trova i certificati
- **Accettazione**: il workflow Package installa, apre, aggiorna e disinstalla su Windows e Mac

## Fase 50 — Interfaccia nuova
**Dipende da**: 31, 34. **File principali**: `app/ui/`. Regole in `docs/SVILUPPO.md` "L'app".
- [x] Aspetto nuovo nei due temi: cornice verde, un solo pulsante arancione per sezione, giallo e blu
  solo per le squadre; contrasti controllati da un test
- [x] Pagina "Inizio": progetto, ultima partita che si rigioca, cosa fare, robot con i suoi numeri
- [x] Partita con impostazioni a sinistra e campo sempre in vista; Campo di prova con i comandi in alto
- [x] Difetti trovati: porte invisibili sul campo 2D; "Come andrà" e distinta in errore con un driver a
  due ingressi (DRV8833); lista degli sketch accavallata su schermi stretti
- **Accettazione**: nessuna sezione che esce di lato da 360 a 1920 px, nessun errore nella console

## Fase 51 — Regolamento 2027
**Dipende da**: 18, 32. **File principali**: `controllers/referee/rcj_rules.py`,
`scripts/gen_field_texture.py`, `docs/regolamento/`. Il simulatore segue solo il 2027 (scelta del
team: niente 2026 selezionabile). Regole e scelte di modello: SPEC §2, §4.3 e §6.
- [x] Copia ufficiale aggiornata (regole finali del 16 dicembre 2026)
- [x] Arbitro: rientro in un angolo alla prima interruzione, spinta sulla linea nera, difesa multipla
  solo nella propria area, gol di un robot fuori campo, kick-off neutro se sono tutti fuori, rientro
  prima di spostare la palla ferma
- [x] Campo: linee della spinta nella texture
- [x] Prova del kicker in verticale (`test_kicker`); a potenza 0,3 la palla sale a 90 cm su 100
- [x] Corretto: con tutte e due le squadre danneggiate, i gol ogni 30 s contavano anche il tempo in
  cui erano fuori tutte e due
- [x] Corretto: un robot spinto fuori veniva rimesso addosso a chi lo aveva spinto, e la partita andava
  a un centesimo della velocità finché non si separavano
- **Non simulati**: ritardo a inizio partita, palla intrappolata, porte nuove profonde 4,2 cm (quelle
  da 7,4 restano ammesse)
- **Accettazione**: una prova per ogni regola in `tests/unit/test_referee_rules.py`, mondo
  `test_referee_2027` (ex `test_referee_2026`)
