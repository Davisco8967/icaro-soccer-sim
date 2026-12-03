# Roadmap

Una fase per sessione (o PR) quando possibile. Spunta `[x]` solo quando il criterio di
accettazione passa in `make test` / `make unit`. Ogni PR termina con "Verifica a vista su
macOS": quale mondo aprire e cosa si deve vedere.

**Stato (2 dicembre 2026)**: fasi 0-8, 10 e 11 complete. La fase 9 si chiude solo con le
misure sul robot vero (prove registrate e camera). Le fasi 12-20 sono il lavoro nuovo: il
**Teensy virtuale** (12-15) e il resto (16-20). Il progetto del Teensy virtuale, con le
scelte e il lavoro rimasto, è in [`TEENSY_VIRTUALE.md`](TEENSY_VIRTUALE.md).

- **Fase 12**: a metà e **libera**. Il codice scritto finora è nel commit `c0c0ba6` del
  branch `claude/hopeful-hamilton-h9bm12` (CI verde; quando quel branch è unito, è su `main`).
  Cosa c'è e cosa manca, in ordine: sotto la fase 12.
- **Fasi 16, 17, 18**: libere, non toccano il Teensy virtuale. Sono le più facili da
  prendere per chi arriva adesso.
- **Fasi 13-15, 19, 20**: aspettano le loro dipendenze (tabella più sotto).

## Per chi arriva adesso (persona o sessione di Claude)

Tutto quello che serve è in questo repository: non c'è bisogno di chiedere niente a chi ha
lavorato prima. In ordine:

1. **Leggi** `CLAUDE.md` (vincoli e comandi), questa sezione e la fase che vuoi prendere,
   `docs/SPEC.md` per i numeri (non inventarli), e per le fasi 12-15 anche
   [`TEENSY_VIRTUALE.md`](TEENSY_VIRTUALE.md) (§6-§8: scelte, stato, insidie).
2. **Scegli una fase libera.** Libera = nessun nome nella colonna "Chi" **e** nessuna PR
   aperta su GitHub con "Fase NN" nel titolo. Le dipendenze devono essere ✅ (o la fase è
   "parallela"). Se sei l'unico al lavoro: 16 o 17 (piccole, indipendenti); 18 subito dopo la
   17. Per la catena del Teensy: riprendi la 12 (vedi "Stato" sotto la fase).
3. **Prenota la fase.** Primo commit del tuo branch: il tuo nome (o "Claude di <persona>")
   nella colonna "Chi" e "in corso" in "Stato". Poi una **PR in bozza** verso `main` con
   titolo `Fase NN — <cosa>`, così gli altri la vedono subito. Una sessione di Claude chiede
   al suo utente il permesso prima di aprire la PR.
4. **Branch.** Una persona usa `fase-NN-<nome>`; una sessione di Claude usa il branch che le
   viene assegnato. Parti da `main` aggiornato. Solo per la fase 12: parti da
   `claude/hopeful-hamilton-h9bm12` se non è ancora unito a `main`
   (`git fetch origin claude/hopeful-hamilton-h9bm12 && git checkout -b <tuo-branch> FETCH_HEAD`).
5. **Ambiente.** Su un computer del team: Webots R2025a installato, `make build`. In una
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
| 12 | Pin e core Teensy | — | 16, 17, 18 | in corso (ripresa da `c0c0ba6`) | Claude di TheFireGaming88 |
| 13 | Wire, I2C, BNO055, librerie | 12 | 16, 17, 18 | da fare | |
| 14 | Teensy virtuale: flash, Serial, PlatformIO | 13 | 16, 17, 18 | da fare | |
| 15 | Teensy virtuale nell'Arduino IDE | 14 | 16, 17, 18, 19 | da fare | |
| 16 | Squadra: due robot, due ruoli | — | tutte | da fare | |
| 17 | Serie di partite e statistiche | — | tutte | da fare | |
| 18 | Arbitro fedele al 2026 | — (meglio dopo la 17: usa `poses.csv`) | 12-16 | da fare | |
| 19 | Webots dentro l'app | 17 | 12-16, 18 | da fare | |
| 20 | Pacchetto unico | 15, 19 | — | da fare | |

```
12 Pin ──► 13 Wire ──► 14 Flash+PlatformIO ──► 15 Arduino IDE ──┐
16 Squadra (libera)                                               ├──► 20 Pacchetto
17 Serie ──► 19 Webots nell'app ──────────────────────────────────┘
18 Arbitro (libera; usa poses.csv della 17 se c'è)
```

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

## Fase 12 — Pin e core Teensy
Lo sketch vero, scritto con pin diretti per un Teensy, compila e gira in simulazione.
Progetto in [`TEENSY_VIRTUALE.md`](TEENSY_VIRTUALE.md) §3, scelte già fatte in §6, insidie in §8.
**Dipende da**: —. **Parallela con**: 16, 17, 18. **Branch**: `fase-12-pin` (finché
`claude/hopeful-hamilton-h9bm12` non è unito a `main`, parti da lì: c'è il lavoro già fatto).
**File principali**: `libraries/arduino_sim/` (`boards.h`, `pins.cpp`, `pin_bus.h`,
`wired_robot.*`, `hal_robot_io.h`, `EEPROM.h`, `IntervalTimer.h`, `Servo.h`),
`libraries/sim_models/pin_wiring.h`, `libraries/icaro_hal/hal_sim.h` + `hal_webots.cpp`,
`protos/IcaroRobot.proto` (campo `wiring`; la scheda la sceglie lo sketch in `sketch.yaml`),
`scripts/boards.py`, `scripts/robots.py`, `scripts/sketches.py`, `scripts/knobs.py`,
`Makefile`, `app/` (Robot, Sketch).
- [ ] Tabella della scheda (`boards.h`): pin digitali, analogici, PWM, interrupt, risoluzioni,
  seriali, EEPROM, costo in tempo delle chiamate **[knob]**; Teensy 4.1 e 4.0; macro
  `TEENSYDUINO`, `ARDUINO_TEENSY41`, `__IMXRT1062__`, `F_CPU`, `ARDUINO`
- [ ] Pin: `pinMode`, `digitalRead/Write` (anche `Fast`), `analogRead/Write`, risoluzioni,
  `analogWriteFrequency`, `pulseIn`, `attachInterrupt`, `noInterrupts`, `tone`, `shiftIn/Out`,
  attraverso l'interfaccia `PinBus` (niente Webots in `arduino_sim`)
- [ ] Collegamenti: campo PROTO `wiring` (una riga per dispositivo), parser C++ puro e gemello
  Python, controllati contro la scheda
- [ ] Segnali: TSSP (`digitalRead` modulato, `pulseIn`), linea anche con multiplexer, ultrasuoni
  trigger/eco, batteria con partitore, palla in bocca analogica, motori PWM+DIR o IN1/IN2,
  encoder in quadratura con interrupt, kicker, dribbler, LED, buzzer, pulsante
- [ ] Tempo della CPU: ogni chiamata costa il suo tempo (tabella della scheda); sketch
  `misura_tempi` per misurarli sul Teensy vero, confronto in `TARATURA.md`
- [ ] Core: `elapsedMillis/Micros`, `IntervalTimer`, `EEPROM.h` (un file per robot), `Servo.h`,
  `String` completa, `Print`/`Stream`, `Serial` che riceve input
- [ ] App: "Collegamenti" nella scheda Robot, scheda dello sketch nella scheda Sketch
- **Accettazione**: `test_pins` (unità: parser, multiplexer, risoluzioni, `pulseIn`, costi,
  timer, `String`, EEPROM); mondo `test_pins` con lo sketch `prova_pin` (ogni dispositivo
  letto dai pin uguale alla funzione HAL); `sketches/esempio_teensy` (attaccante solo con pin)
  segna da 3 posizioni in `test_striker`

### Stato (2 dicembre 2026): cosa c'è e cosa manca

Le caselle sopra restano vuote finché non passa il test della fase (mondo `test_pins` e
`test_striker`); il codice delle prime sei è però già scritto.

**C'è**, nel commit `c0c0ba6` (branch `claude/hopeful-hamilton-h9bm12`). `make unit`,
`make build`, `make test` (25 mondi e selftest dell'app) e la CI sono verdi. Gli sketch che
esistono (con `icaro_hal.h`, scheda generica) si comportano come prima.
- `libraries/arduino_sim/boards.h`: Teensy 4.1, Teensy 4.0 e la generica. Macro del core vero,
  nomi `A0`..., tabella dei pin. Costi delle chiamate come `imxrt1062::*Ns`.
- `time_debt.h` in nanosecondi. `arduino_sim.cpp`: orologio `spend()` che si ferma a ogni
  fronte o timer; interrupt, `IntervalTimer`, `String`, `Print`/`Stream`, `Serial` con input,
  EEPROM su file per robot.
- `Arduino.h` riscritto; header nuovi `IntervalTimer.h`, `Servo.h`, `EEPROM.h`.
- `pins.cpp` (API dei pin) e `pin_bus.h` (`PinBus`). `wired_robot.{h,cpp}`: segnali di TSSP,
  multiplexer, ultrasuoni, encoder, motori, kicker, dribbler/ESC, LED, buzzer, pulsante,
  batteria e palla, attraverso `RobotIo` (`hal_robot_io.h` nel simulatore).
- `arduino_main.cpp`: con una scheda vera `loop()` gira di continuo; con la generica una volta
  per passo, come prima.
- `libraries/sim_models/pin_wiring.h` (parser). Campo `wiring` in `protos/IcaroRobot.proto`
  con collegamenti d'esempio, passato al controller in `customData`.
- `libraries/icaro_hal/hal_sim.h` con le sue funzioni in `hal_webots.cpp`; colonna `buzzer`
  nella telemetria.
- `scripts/boards.py`: schede lette da `boards.h` e `check_wiring` (gemello del parser,
  messaggi in italiano). `scripts/sketches.py`: scheda da `sketches/<nome>/sketch.yaml`
  (`default_fqbn: teensy:avr:teensy41`), `BOARD =` nel Makefile del controller, ricompila se
  la scheda cambia, opzione `--flags`.
- `tests/unit/test_pins.cpp`: 17 gruppi di prove, verde.

**Manca, in ordine.** Un commit per passo, ognuno con il suo test.
1. **`Makefile`, target `unit`.** Ogni sketch compilato con i flag della sua scheda
   (`$(PYTHON) scripts/sketches.py --flags <sketch>`); il core controllato anche con
   `-DARDUINO_SIM_BOARD_TEENSY41`, con `pins.cpp` e `wired_robot.cpp`. Verifica: `make unit`
   verde, e rosso se si rompe la versione Teensy.
2. **`scripts/robots.py`.** Tipo `MFString`: `wiring` si cambia dall'app, `controllerArgs`
   no. `check_config` usa `boards.check_wiring`. Test in `tests/unit/test_sketches_robots.py`:
   lettura di `boards.h`, `check_wiring` con gli stessi casi di `test_pins.cpp`,
   `sketch.yaml` e `--flags`, ricompilazione quando cambia la scheda.
3. **Knob.** `scripts/knobs.py` legge anche le righe `constexpr ... // [knob]` di `boards.h`
   e `wired_robot.h`; `python3 scripts/knobs.py` rigenera `docs/KNOBS.md`
   (`tests/unit/test_knobs.py` lo controlla).
4. **Portabilità.** `tests/unit/test_firmware_portability.py` controlla anche tutti i file di
   `libraries/arduino_sim/` e `libraries/icaro_hal/hal_sim.h`.
5. **`make test` completo** dopo i passi 1-4. Tutti i mondi verdi, test di determinismo
   compreso. La camera omni deve funzionare con `println` che ora manda `\r\n`.
6. **Mondo `worlds/test_pins.wbt` con lo sketch `sketches/prova_pin/`** (`sketch.yaml`
   Teensy 4.1; schema del controller e del supervisore: `test_striker`). Per ogni dispositivo
   il valore letto dai pin è quello della funzione HAL:
   - `pulseIn` ≈ `irPulseUs`;
   - multiplexer = `lineRead`;
   - eco = `ultrasonicCm`;
   - batteria;
   - encoder con interrupt = `encoderCount`;
   - i motori muovono il robot;
   - la EEPROM resta tra due avvii.

   Il mondo va in `TIMEOUTS` di `scripts/run_worlds.py` se dura più del solito.
7. **`sketches/esempio_teensy/`.** Attaccante scritto solo con pin (niente `icaro_hal.h`),
   `sketch.yaml` Teensy 4.1, collegamenti predefiniti del campo `wiring`. `test_striker` lo
   prova da 3 posizioni, come `esempio_attaccante`.
8. **`sketches/misura_tempi/`.** Misura sul Teensy vero i tempi delle chiamate
   (`imxrt1062::*Ns`); sezione "Tempi del Teensy" in `docs/TARATURA.md`: come si misura e
   dove si copiano i valori.
9. **App.**
   - Scheda Robot: sezione "Collegamenti", righe di `wiring` modificabili, con gli errori di
     `check_wiring` accanto.
   - Scheda Sketch: scelta della scheda (`set_board`, scrive `sketch.yaml`).
   - Test in `tests/unit/test_app.py`; screenshot nella PR.
10. **Documenti.** `TEENSY_VIRTUALE.md` §7 con gli hash dei commit; caselle qui; SPEC §5
    (pin e collegamenti); `SVILUPPO.md`; README con i limiti. Tra i limiti: un'attesa senza
    chiamate al core, come `while (!flag) {}`, non fa passare il tempo simulato.
11. **Chiusura.** CI verde. Nella PR, "Verifica a vista su macOS": il mondo `test_pins`, e una
    partita dall'app con `esempio_teensy` per il giallo.

## Fase 13 — Wire, I2C, BNO055 e librerie Arduino
Le librerie Arduino che il codice vero usa (per esempio Adafruit BNO055) compilano e
funzionano. **Dipende da**: 12. **Parallela con**: 16, 17, 18. **Branch**: `fase-13-wire`.
**File principali**: `libraries/arduino_sim/` (`Wire.h`, `SPI.h`), `libraries/sim_models/`
(dispositivi I2C), `scripts/sketches.py` (librerie), `.github/workflows/ci.yml`.
- [ ] `Wire`, `Wire1`, `Wire2` con registro dei dispositivi per indirizzo e tempo del bus;
  `SPI.h` minima
- [ ] BNO055 simulata (registri veri: chip id, modi, Eulero, quaternione, giroscopio,
  accelerazioni, calibrazione) con la riga di collegamento `imu = bno055 i2c=0x28`
- [ ] Cartella `librerie/` (come la sketchbook di Arduino), trovate dagli `#include`
- [ ] Dispositivi del codice vero del team: elenco qui appena il repository è disponibile
- **Accettazione**: unità (registri, tempi I2C, ricerca librerie); mondo `test_bno055`; nella CI
  le librerie Adafruit vere (BNO055, BusIO, Unified Sensor, a tag fissati, solo CI) compilano
  e l'esempio `esempio_bno055` legge la direzione uguale a `headingDeg()`

## Fase 14 — Teensy virtuale: flash, Serial e PlatformIO
Da VS Code + PlatformIO: Upload sul robot simulato come su un Teensy via USB, Serial Monitor
sul robot simulato. **Dipende da**: 13. **Parallela con**: 16, 17, 18.
**Branch**: `fase-14-flash`. Progetto in [`TEENSY_VIRTUALE.md`](TEENSY_VIRTUALE.md) §4-§5.
**File principali**: `app/` (nuovo `flash_app.py`, scheda "Campo di prova"), `tools/`
(`icaro_upload.py`, `platformio/`), `libraries/arduino_sim/` (Serial su TCP), `worlds/`.
- [ ] Prova tecnica: controller extern sostituito mentre Webots gira (altrimenti un controller
  "caricatore" con `restartController`); risultato scritto in `TEENSY_VIRTUALE.md`
- [ ] Campo di prova sempre acceso: robot con controller `<extern>`, stato per robot, reset,
  rimetti palla e robot; lo stesso nella Partita
- [ ] Flash: `POST /api/flash/<robot>`, il programma parte con `webots-controller
  --robot-name`; Serial USB su una porta TCP per robot **[knob]**; `while (!Serial)` come sul
  Teensy; file di contatto `~/.icaro-sim/app.json`
- [ ] `tools/icaro_upload.py` (comune ai due editor) con messaggi chiari
- [ ] PlatformIO: pulsante "Collega PlatformIO" che aggiunge `[env:sim]` (native, script
  `tools/platformio/icaro_sim.py`, upload custom, `monitor_port = socket://...`)
- **Accettazione**: unità (env generato, protocollo di flash, Serial su TCP, extern
  sostituito); mondo `test_flash` (due programmi caricati uno dopo l'altro, il robot cambia
  comportamento senza riavviare Webots); job CI con PlatformIO: `pio run -e sim -t upload`
  sull'esempio, il robot si muove, `pio device monitor` riceve le stampe

## Fase 15 — Teensy virtuale nell'Arduino IDE
Dall'Arduino IDE 2 (e Arduino CLI, e l'estensione Arduino di VS Code): scheda "ICARO Sim ·
Teensy 4.1 (virtuale)", porta "ICARO Sim · giallo 1", Carica, Serial Monitor e Plotter.
**Dipende da**: 14. **Parallela con**: 16-19. **Branch**: `fase-15-arduino-ide`.
**File principali**: `tools/arduino/icaro/sim/` (`boards.txt`, `platform.txt`, core,
strumenti), `app/` (pulsante di installazione), `.github/workflows/ci.yml`.
- [ ] Piattaforma `icaro:sim`: Teensy 4.1 e 4.0 virtuali, ricette per il compilatore del
  computer, upload con `icaro_upload`
- [ ] Porte virtuali (pluggable discovery) e Serial Monitor/Plotter (pluggable monitor), senza
  driver; lanciatore `.cmd` su Windows (o strumenti C++ se la CI lo chiede)
- [ ] Installazione dall'app nella sketchbook (`hardware/icaro/sim/`) con `platform.local.txt`
  per i percorsi di quel computer
- [ ] Collaudo con il codice vero del team (anche per la fase 14), appena disponibile
- **Accettazione**: unità (file generati, protocolli discovery e monitor con stdin/stdout
  finti, cartella della sketchbook sui 3 sistemi); job CI Ubuntu e Windows con Arduino CLI
  (versione fissata): `board list` mostra le porte, `compile --upload` fa muovere il robot,
  `monitor` riceve le stampe, una libreria del Library Manager compila

## Fase 16 — Squadra: due robot, due ruoli
I due robot di una squadra possono avere sketch e robot diversi (attaccante + portiere).
**Dipende da**: —. **Parallela con**: tutte. **Branch**: `fase-16-squadra`.
**File principali**: `libraries/icaro_hal/icaro_hal.h` (+ `hal_webots.cpp`), `protos/IcaroRobot.proto`
(`robotNumber`), `scripts/match.py`, `scripts/robots.py`, `app/` (Partita), `sketches/`.
- [ ] `int robotNumber()` (1 o 2) nell'HAL, campo PROTO non configurabile dall'app
- [ ] `sketches/esempio_portiere` (sulla linea dell'area, segue la palla, esce solo se vicina) e
  `sketches/esempio_squadra` (ruolo da `robotNumber()`)
- [ ] `match.py`: sketch, robot e camera per robot (`--yellow2`, `--blue2`, `--yellow2-robot`, ...);
  default uguale al robot 1; `info.json` con i due robot
- [ ] App Partita: "Robot 1" e "Robot 2" per squadra, "uguale al robot 1"
- **Accettazione**: `test_match_launcher`, `test_app`; mondo `test_goalie`: il portiere para
  almeno 2 tiri su 3 e in 30 s non commette falli

## Fase 17 — Serie di partite e statistiche
Molte partite con semi diversi per capire se una versione dello sketch è davvero migliore.
**Dipende da**: —. **Parallela con**: tutte. **Branch**: `fase-17-serie`.
**File principali**: `scripts/match.py` (`--seed`), nuovi `scripts/series.py` e
`scripts/stats.py`, `controllers/referee/referee.py` (`poses.csv`), `app/` (Partita).
- [ ] `match.py --seed N` (`noiseSeed` = 10·N + k; il default resta com'è)
- [ ] L'arbitro scrive `poses.csv` a 10 Hz (palla e robot: x, y, yaw, stato)
- [ ] `series.py`: N partite veloci, `--parallel K`, riassunto in `logs/series_<data>/`
- [ ] `stats.py` (puro): per partita gol, falli, possesso; sulla serie V/P/S, differenza reti con
  intervallo al 95%, intervallo di Wilson, verdetto in parole ("A è meglio", "gioca più
  partite", "pari")
- [ ] App: modo "Serie" (avanzamento, tabella, grafici SVG), "Confronta due versioni"
- **Accettazione**: `test_stats` (eventi e pose finti), semi nel mondo, `test_app`; selftest con
  una serie da 2 partite brevi

## Fase 18 — Arbitro fedele al regolamento 2026
**Dipende da**: — (usa `poses.csv` della 17 se c'è). **Parallela con**: 12-16.
**Branch**: `fase-18-arbitro`. **File principali**: `controllers/referee/rcj_rules.py`,
`controllers/referee/referee.py`, `libraries/icaro_hal/hal_webots.cpp` (stop per robot),
`controllers/test_rules_robot/`, `app/` (pulsanti arbitro). Ogni soglia è un **[knob]** nella
config di `Match` (SPEC §6).
- [ ] Danneggiato: ribaltato (> 45° per 1 s), fermo (< 2 cm e < 10° in 20 s, non se incastrato),
  3 out of bounds in 60 s, multiple defense ripetuta; ritorno al kick-off sul punto neutro
  più lontano
- [ ] Stop per robot (il robot tolto vede stop in `startSignal()`); partenza anticipata
- [ ] Gol solo sotto il tetto della porta
- [ ] Kick-off neutro, interruzione e ripresa; due robot danneggiati al kick-off → 1 gol ogni
  30 s; robot incastrati staccati; sorteggio del primo kick-off dal seme
- [ ] Controlli: zona di cattura ≤ 1,5 cm in `test_rules_robot` e nell'app, avviso LED rossi
- [ ] Arbitro manuale dall'app (Pausa, Riprendi, Kick-off neutro, Robot danneggiato) con
  `control.json`
- **Accettazione**: un test unitario per ogni regola nuova; mondo `test_referee_2026`
  (ribaltato → damaged e ritorno; stop solo al robot tolto; palla sul tetto → niente gol)

## Fase 19 — Webots dentro l'app
**Dipende da**: 17. **Parallela con**: 12-16, 18. **Branch**: `fase-19-vista`.
**File principali**: `app/` (Partita, Telemetria, Campo di prova), `controllers/referee/referee.py`
(`live.json`), nuovo `scripts/webots_prefs.py`.
- [ ] Vista 2D dal vivo (SVG) da `live.json`, anche in "Veloce"
- [ ] Replay 2D da `poses.csv`: barra del tempo, eventi, traiettorie, mappa di calore, cursore
  condiviso con la Telemetria
- [ ] "Guarda in 3D" pulito: `--batch` (niente benvenuto), opzione "solo campo"
  (`--fullscreen`), `webots_prefs.py` (conf su Linux, plist su macOS, registro su Windows)
- [ ] Sensori e pin dal vivo nel Campo di prova
- **Accettazione**: `test_app` (route, file live), `test_webots_prefs` (percorsi finti dei 3
  sistemi); il selftest controlla `live.json` e `poses.csv`

## Fase 20 — Pacchetto unico
Uno zip per Mac e uno per Windows, con Webots dentro: si scompatta e doppio clic su ICARO Sim.
**Dipende da**: 15, 19. **Branch**: `fase-20-pacchetto`.
**File principali**: nuovo `scripts/package.py`, `ICARO Sim.*`, `scripts/match.py`
(`find_webots`), nuovo `.github/workflows/package.yml`, `README.md`.
- [ ] `package.py`: repo, Webots R2025a in `webots/`, controller compilati, strumenti PlatformIO
  e Arduino IDE; su Windows Python embeddable
- [ ] Lanciatori e `find_webots()` preferiscono il pacchetto; su Mac via la quarantena e, per i
  Command Line Tools (non ridistribuibili), l'app offre `xcode-select --install`
- [ ] `package.yml` (a mano o tag `v*`): Webots con SHA256 fissato, test con il Webots del
  pacchetto, Release (0,5-1,5 GB per sistema)
- **Accettazione**: `test_package` (elenco file, percorsi, lanciatori); il workflow del
  pacchetto verde su macOS e Windows
