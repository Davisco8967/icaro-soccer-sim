# Roadmap

Una fase per sessione (o PR) quando possibile. Spunta `[x]` solo quando il criterio di
accettazione passa in `make test` / `make unit`. Ogni PR termina con "Verifica a vista su
macOS": quale mondo aprire e cosa si deve vedere.

**Stato**: fasi 0-8, 10 e 11 complete. Resta la fase 9, che si chiude solo con le misure sul
robot vero (prove registrate e camera).

## Fase 0 — Infrastruttura ✅
- [x] Repo, `Makefile` (`build`, `test`), smoke test `worlds/test_smoke.wbt`
- [x] CI GitHub Actions con immagine `cyberbotics/webots:R2025a-ubuntu22.04`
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
