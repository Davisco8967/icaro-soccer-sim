# I.C.A.RO Soccer Sim

Simulatore Webots per RoboCupJunior **Soccer Infrared** (ex Lightweight), regolamento 2027,
del team IKARO (laboratorio I.C.A.RO, IIS Pacinotti-Archimede, Roma). Scopo principale: far girare **lo stesso codice Arduino C++ del
robot vero** dentro la simulazione, con sensori e fisica realistici. Poi partite 2 v 2 con
arbitro automatico. Il simulatore deve essere completo e fedele, non un giocattolo.

## Lavoro in corso (leggi subito)
Le fasi 12-34 della ROADMAP sono finite; restano la 9 (misure sul robot vero) e il collaudo
della 13 e della 15 con il codice del team. **Il lavoro nuovo sono le fasi 35-49** ("Il robot
prima del robot"): quattro filoni per lavorare in più sessioni senza conflitti, ROADMAP "Fasi 35-49". **Per cominciare segui `docs/ROADMAP.md`, sezione
"Per chi arriva adesso"**: come scegliere e prenotare una fase, branch, ambiente, chiusura.
- **Fase 51 finita**: regolamento 2027, l'unico che il simulatore segue (rientro in un angolo alla prima
  interruzione, linee della spinta sul campo, prova verticale del kicker): SPEC §6 "Regolamento 2027".
- **Fase 42 finita**: autotuning (`scripts/tune.py`, `app/tune_app.py`, riquadro in fondo alla
  Palestra): SPEC §6quater, `docs/SVILUPPO.md` "Autotuning".
- **Fase 50 finita**: interfaccia nuova (pagina Inizio, Partita su due colonne, un solo pulsante
  arancione per sezione): prima di toccare `app/ui/` leggi "Interfaccia nuova" in `docs/SVILUPPO.md`.
- **Fase 39 finita**: dispositivi nuovi (sensori I2C descritti da un file di `componenti/`, SSD1306,
  strisce LED, interruttori e potenziometri mossi dal Campo di prova, che ora usa il robot del team):
  SPEC §5, mondo `test_devices`, `docs/SVILUPPO.md` "Dispositivi nuovi".
- **Fase 48, giro 3 finito**: file rovinati, disco pieno e lavori interrotti non bloccano più l'app
  (`scripts/files.py`, `tests/unit/test_broken_files.py`, `test_files.py`); Annulla/Ripeti e indice nel
  Costruttore, "Accendi e carica". Regole in `docs/SVILUPPO.md` "L'app".
- **Fase 40 finita**: palestra di situazioni (`situazioni/*.json`, `scripts/scenarios.py`,
  `controllers/referee/drill.py`, scheda Palestra in `app/drill_app.py`): SPEC §6ter,
  `docs/SVILUPPO.md` "Palestra di situazioni". Base per le fasi 41, 42 e 47.
- **Fase 37 finita**: distinta dei pezzi (`scripts/parts.py`, `pezzi` in `robots/*.json`, card del
  Costruttore): massa, baricentro e inerzia calcolati. `docs/SVILUPPO.md` "Distinta dei pezzi".
- **Fasi 35 e 36 finite**: elettrica realistica (batteria che cala sotto sforzo, correnti, motori
  diversi: SPEC §4.2 "Elettrica", mondo `test_electrics`) e banco di progetto (`scripts/design.py`,
  card "Come andrà" del Costruttore: `docs/SVILUPPO.md` "Banco di progetto"). Fase 48, giro 1:
  programmi bloccati o in crash (SPEC §7, mondo `test_stuck`), `tests/unit/test_app_fuzz.py`.
- **Fase 34 finita**: collaudo di tutto il progetto (errori corretti con i loro test, ROADMAP fase
  34), editor dei componenti nel Costruttore (`/api/componenti/controlla` e `/salva`, tipi nuovi:
  sensori IR, linea, ultrasuoni, IMU, batteria, ruote), "Primi passi" nell'app. `docs/SVILUPPO.md`
  "Componenti elettronici" e "L'app"; insidie del core in `docs/TEENSY_VIRTUALE.md` §8.
- **Fase 27a finita**: la vista 3D della partita e del campo di prova dentro l'app: Webots
  manda la scena in streaming (`--stream=w3d`) e il client web di Webots la disegna (`app/webview.py`,
  servito su `/wwi/`; "Nell'app" o "Finestra di Webots"). `docs/SVILUPPO.md`.
- **Fase 27b finita**: l'app in una finestra sua (Edge, Chrome, Brave o Chromium in modo app,
  `app/app_window.py`; `--browser` per il browser normale). `docs/SVILUPPO.md`.
- **Release**: il workflow Package mette nel pacchetto della release il Webots compilato da noi e il
  client della vista 3D (`build/wwi`, funziona senza internet). `docs/SVILUPPO.md` "Il Webots di ICARO".
- **Fase 32 finita**: arbitro personalizzabile (riquadro "Regole dell'arbitro" dell'app,
  `--rules` di `match.py`/`series.py`, `rcj_rules.SETTINGS`/`PRESETS`) e più preciso ed equo (gol
  di rimbalzo, gol annullati, spinto fuori, ribaltato da un avversario). SPEC §6.
- **Fase 26 finita**: Webots R2027a (prima R2025a; su Windows `msys64\ucrt64\bin`) e un Webots
  compilato da noi dal sorgente ufficiale senza i progetti che ICARO non usa
  (`scripts/webots_fork.py`, workflow `Webots ICARO`). `docs/SVILUPPO.md` "Il Webots di ICARO".
- **Fase 29 finita**: gli sketch sono progetti PlatformIO (`platformio.ini`, `src/*.cpp`,
  `include/`, `lib/`), come il codice del robot in VS Code; `.ino` ancora accettati.
  `scripts/sketches.py`, `docs/SVILUPPO.md` "Progetti PlatformIO".
- **Fase 33 finita**: robot e componenti da Fusion: script `tools/fusion/ICARO Sim Export`
  (`.icaro.zip`), `scripts/fusion_import.py`, `bodyMeshes` nel PROTO, "Importa da Fusion"
  nell'app; elettronica dai componenti di `componenti/` o da righe `icaro tipo=...` nella
  Descrizione di Fusion. `docs/FUSION.md`, `docs/SVILUPPO.md` "Robot da Fusion".
- **Fase 25 finita**: installer `ICARO-Sim-<V>-windows-setup.exe` (Inno Setup, per utente,
  `tools/windows/icaro_sim.iss`) e `ICARO-Sim-<V>-mac.dmg` con `ICARO Sim.app`
  (`tools/macos/icaro-sim`), da `scripts/package.py installer`; il workflow Package li installa e
  li prova. `docs/SVILUPPO.md` "Gli installer".
- **Fase 24 finita**: una serie dice quanto manca alla fine (`series.eta`, terminale e app,
  "circa N min alla fine"). SPEC §7.
- **Fase 23 finita**: partite veloci circa il 15-20% più rapide con risultati identici: l'arbitro
  legge le pose tracciate e non ricalcola gli spigoli (`rcj_rules.Robot`); dove va il resto del
  tempo (sensori di linea infrarossi) in SPEC §7. Test in `tests/unit/test_referee_rules.py`.
- **Fase 22 finita**: vista 3D della partita: inquadrature (`match.py --view tribuna|alto|palla`,
  app accanto a "Guarda in 3D"), scritte dell'arbitro in italiano con ombra; la vista che segue
  la palla la ritrova dopo i gol (`referee.py`, controllato da `test_match_short`). SPEC §6.
- **Fase 21 finita**: rifinitura. Robot più veloce da simulare (dispositivi senza forma in nodi
  `Pose`, corpo in due mesh: `tests/unit/test_scene_looks.py`) e più bello (fascia, numero,
  freccia), parquet della sala nel campo (`hallFloor`), texture da `scripts/gen_textures.py`;
  app con tema chiaro e scuro, campo 2D sempre visibile, tasti del replay, telefono. Scelte:
  SPEC §2 e §4, `docs/SVILUPPO.md` "L'app".
- **Fase 20 finita**: il pacchetto unico, uno zip per Mac e uno per Windows con Webots dentro
  (`scripts/package.py`, lanciatori `ICARO Sim.*`); il workflow `.github/workflows/package.yml`
  li prova come li usa il team e con un tag `v*` crea la release. Come funziona e insidie:
  `docs/SVILUPPO.md` "Il pacchetto unico".
- **Fase 12 finita**: uno sketch scritto con i pin del Teensy gira sul robot simulato
  (`sketches/esempio_teensy`, mondo `test_pins`). Scelte e insidie:
  `docs/TEENSY_VIRTUALE.md` §6-§8.
- **Fase 13 finita**: `Wire` e la BNO055 dai registri (`sketches/prova_bno055`, mondo
  `test_bno055`), librerie Arduino in `librerie/` (job CI `adafruit` con le librerie Adafruit
  vere). Progetto in `docs/TEENSY_VIRTUALE.md` §3.6-§3.7.
- **Fase 14 finita**: Upload e Serial Monitor sul robot simulato da PlatformIO (`[env:sim]`,
  `tools/icaro_upload.py`) e dall'app (scheda Campo di prova); una squadra può giocare la
  partita con i programmi caricati sui robot. Come funziona e insidie:
  `docs/TEENSY_VIRTUALE.md` §4-§5 e §8.
- **Fase 15 finita**: dall'Arduino IDE 2 (e da Arduino CLI) la scheda "ICARO Sim · Teensy 4.1
  (virtuale)", le porte "ICARO Sim · giallo 1" …, Carica e Serial Monitor sui robot del campo
  di prova; "Installa per l'Arduino IDE" nell'app (`tools/arduino/`: piattaforma `icaro:sim`,
  pluggable discovery e monitor); job CI `arduino` con Arduino CLI vero. Come funziona e
  insidie: `docs/TEENSY_VIRTUALE.md` §5 e §8.
- **Fase 16 finita**: i due robot di una squadra con sketch, robot e camera diversi
  (`match.py --yellow2 ...`, app Partita "uguale al robot 1"); `robotNumber()` nell'HAL;
  esempi `sketches/esempio_portiere` ed `esempio_squadra`, mondo `test_goalie`. Posizione e
  limiti degli esempi in `libraries/icaro_common/field.h`, portiere in `goalie.h` (SPEC §5).
- **Fase 17 finita**: serie di partite tra due versioni (`scripts/series.py`, riquadro "Serie di
  partite" dell'app) con statistiche e verdetto (`scripts/stats.py`); `match.py --seed N`;
  l'arbitro scrive `poses.csv`. Come si legge il verdetto: SPEC §7.
- **Fase 18 finita**: arbitro fedele al regolamento (`controllers/referee/rcj_rules.py`, soglie in
  `DEFAULTS`): robot danneggiati, stop al solo robot tolto (HAL), gol solo sotto il tetto,
  sorteggio dal seme, arbitro manuale dall'app (`control.json`); zona di cattura e LED rossi in
  `test_rules_robot`. Regole e scelte di modello: SPEC §6, mondo `test_referee_2027`.
- **Fase 19 finita**: nella Partita il campo 2D dal vivo (`live.json` dall'arbitro, `--live`)
  e il replay 2D (`poses.csv`) con cursore condiviso con la Telemetria; "Guarda in 3D" con
  `--batch` e preferenze di Webots sistemate (`scripts/webots_prefs.py`), "solo campo"
  (`--fullscreen`); nel Campo di prova sensori e pin dal vivo (`ICARO_LIVE`,
  `libraries/sim_models/live_json.h`). Formati: SPEC §6 e §6bis.
- La catena del **Teensy virtuale** (12 → 13 → 14 → 15, completa: caricare il codice
  dall'Arduino IDE o da PlatformIO sul robot simulato, come su un Teensy via USB) ha il suo
  progetto in `docs/TEENSY_VIRTUALE.md`.

Si lavora in tanti: **una fase = un branch = una PR**. Prenota la fase con il tuo nome nella
tabella della ROADMAP e una PR in bozza `Fase NN — <cosa>`; se ti fermi a metà spunta solo
quello che è finito e scrivi cosa manca sotto la fase. Rebase su `main` prima della PR.

## Leggi prima
- `docs/SPEC.md` — misure e comportamenti. È la fonte di verità: non inventare numeri.
- `docs/ROADMAP.md` — fasi con criteri di accettazione. Lavora su una fase alla volta e
  spunta le caselle solo quando i test passano.
- `docs/regolamento/` — regolamento ufficiale 2027 (asciidoc) e disegno del campo.

## Vincoli
- Webots **R2027a** esatto: ogni `.wbt`/`.proto` inizia con `#VRML_SIM R2027a utf8`.
  `EXTERNPROTO` solo verso proto locali in `protos/` o URL fissati al tag `R2027a`.
- Coordinate ENU, unità SI. Convenzioni assi in SPEC §1.
- Robot e test: C++17. Arbitro: Python 3, solo libreria standard. Script: Python stdlib.
  Nessuna nuova dipendenza senza chiedere.
- `sketches/` e `libraries/icaro_hal/icaro_hal.h` non includono mai header Webots: devono
  compilare anche per il microcontrollore. Solo `hal_webots.cpp` parla con Webots.
- I parametri da tarare (**[knob]** in SPEC) stanno come campi PROTO o in un solo file di
  costanti. Mai lo stesso numero copiato in più punti.
- I mondi stanno direttamente in `worlds/` (Webots cerca i controller in `../controllers`).
- Codice e commenti in inglese; documenti per il team in italiano.
- Deve girare anche su Windows (CI `windows`): niente `M_PI` in C++ (MinGW con
  `-std=c++17` non lo definisce), `encoding="utf-8"` in ogni `open()` di testo in Python,
  niente chiamate solo Unix negli script senza un ramo per Windows. I primi due li controlla
  `tests/unit/test_windows_portability.py`, il resto la CI.

## Comandi
- `make app` (o doppio clic su `ICARO Sim.command` / `ICARO Sim.cmd`) — l'app nel browser
  (`app/`): partite, sketch, robot, telemetria, taratura. È il modo d'uso del team: ogni
  funzione nuova va resa usabile anche da lì. Guida tecnica in `docs/SVILUPPO.md`.
- `make build` — compila tutti i controller (trova Webots da solo su macOS e Linux; su
  Windows `make.cmd` fa lo stesso con il `make` e il `g++` di Webots).
- `make test` — compila e lancia ogni `worlds/test_*.wbt` headless. Un test passa solo se
  Webots esce con 0 **e** stampa `PASS test_<nome>`. Schema: `controllers/test_smoke/`.
  Alla fine lancia `app/icaro_app.py --selftest` (partita breve e anteprima della camera
  attraverso l'app). Un mondo che non finisce in tempo (`TIMEOUTS` di `scripts/run_worlds.py`)
  fallisce e Webots viene chiuso.
- In una sessione cloud Webots non è installato: `bash scripts/cloud-setup.sh` (circa
  250 MB, una volta per sessione). Se fallisce, usa i test senza Webots e la CI
  (`.github/workflows/ci.yml`), che gira a ogni push.

## Come lavorare
- Ogni funzione nuova lascia un test che fallisce se la si rompe (test di mondo o unitario).
- Il team non vede la simulazione dal cloud: alla fine di ogni PR scrivi "Verifica a vista su
  macOS" con il mondo da aprire e cosa si deve vedere.
- Commit piccoli, Conventional Commits in inglese. Descrizione PR in italiano.
- Riferimenti: sample Webots `projects/samples/howto/omni_wheels`, attrito asimmetrico dello
  youBot, referee di `robocup-junior/rcj-soccersim` (Apache-2.0: se copi codice, tieni la
  licenza e aggiungi `NOTICE`).
