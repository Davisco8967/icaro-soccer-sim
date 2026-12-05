# Sviluppo: terminale, test e struttura

Per usare il simulatore basta l'app (vedi il [README](../README.md)). Qui ci sono le stesse cose
da terminale, i test e come è fatto il progetto.

## Requisiti

- Webots **R2025a**. Se non è nella cartella di default, imposta `WEBOTS_HOME` (la cartella di
  Webots, su Mac `Webots.app`).
- macOS: Command Line Tools (`xcode-select --install`). Linux: `make`, `g++`, `xvfb`.
- Windows 10/11: Python 3 da python.org con "Add python.exe to PATH". `make`, `sh` e `g++` sono
  dentro Webots: `make.cmd` li trova da solo.

## Comandi

```sh
make app     # apre l'app nel browser (come il doppio clic su ICARO Sim)
make build   # compila tutti i controller (e crea quelli degli sketch nuovi)
make unit    # test senza Webots: C++, sketch compilati come per il microcontrollore, Python
make test    # compila, lancia ogni worlds/test_*.wbt senza grafica, poi l'autotest dell'app
```

Su Windows gli stessi comandi nel Prompt dei comandi, nella cartella del progetto (in
PowerShell `.\make build`). Negli script scrivi `python` al posto di `python3`.

Un test di mondo passa solo se Webots esce con 0 **e** stampa `PASS test_<nome>`; anche un
warning di Webots lo fa fallire. Lo schema da copiare è `controllers/test_smoke/`.
`python3 app/icaro_app.py --selftest` gioca una partita breve attraverso l'app (robot a 3 ruote
contro quello standard, con telemetria) e controlla punteggio, CSV e regolamento; poi fa
un'anteprima della camera omnidirezionale e ci fa girare `icaro_base`, che deve vedere la palla
dove è.

Un mondo ha al massimo 10 minuti (`TIMEOUT_S` di `scripts/run_worlds.py`; quelli più lenti, come
`test_omni_striker`, sono in `TIMEOUTS`). Se non finisce, il runner chiude Webots con tutto
quello che ha lanciato, così il mondo dopo parte pulito. Un mondo solo:
`make test WORLDS="worlds/test_hall.wbt"`.

## Partita

```sh
python3 scripts/match.py --yellow esempio_attaccante --blue esempio_attaccante --half 120 --fast --record --telemetry
```

- `--fast`: senza grafica, il più veloce possibile. Senza: Webots in tempo reale.
- `--yellow-robot` / `--blue-robot`: una configurazione di `robots/` (vedi sotto).
- `--yellow-camera` / `--blue-camera`: lo script di `openmv/` della camera omnidirezionale di
  quella squadra (accende la camera sui suoi robot).
- `--light {normale,scarsa,forte,finestra}`, `--flicker 0..1`, `--audience`: luce, sfarfallio
  e pubblico della sala (SPEC §4.6).
- Ogni partita ha la sua cartella `logs/match_<data>/`: `info.json` (squadre, impostazioni,
  risultato), `events.jsonl` (log dell'arbitro), `replay.html` (`--record`) e
  `telemetry_<robot>.csv` (`--telemetry`). L'app apre il replay con un clic; da terminale
  serve un server web: `python3 -m http.server` in quella cartella.

Si può anche aprire `worlds/match_2v2.wbt` in Webots e premere play: lo sketch di una squadra è
il campo `controller` dei suoi due robot, la durata è `--half` nei `controllerArgs`
dell'arbitro, il log va in `logs/match_<data>.jsonl`.

## Sketch nuovo

```sh
python3 scripts/sketches.py --new attaccante_2026                          # dal modello base
python3 scripts/sketches.py --new attaccante_2026 --from esempio_attaccante  # copia di uno sketch
```

Crea `sketches/<nome>/<nome>.ino` e il controller Webots `controllers/<nome>/` (un `Makefile`
che include `libraries/arduino_sim/sketch.mk` e un `.cpp` che include lo sketch). Se crei la
cartella dello sketch a mano, `make build` scrive da solo il controller che manca. Il nome:
minuscole, cifre e `_`, al massimo 31 caratteri, deve iniziare con una lettera.

Lo sketch usa solo `Arduino.h`, `<icaro_hal.h>` e `<icaro_common.h>`: lo stesso file compila per
il robot vero (`make unit` lo controlla).

## Sketch con i pin del Teensy

Uno sketch scritto per il Teensy, con `pinMode`, `digitalRead`, `analogRead`, `pulseIn`,
interrupt, `IntervalTimer`, `EEPROM`, gira sul robot simulato se sceglie la scheda:

```sh
python3 scripts/sketches.py --flags sketches/esempio_teensy/esempio_teensy.ino   # -DARDUINO_SIM_BOARD_TEENSY41
```

- La scheda sta in `sketches/<nome>/sketch.yaml` (`default_fqbn: teensy:avr:teensy41` o
  `teensy40`), lo stesso file che legge Arduino CLI. Si sceglie dal menu accanto allo sketch
  nella scheda Sketch dell'app; a mano, dopo aver cambiato il file, `make build` ricompila il
  controller. Una copia di uno sketch tiene la sua scheda.
- I pin dei dispositivi sono il campo `wiring` del robot (scheda Robot, sezione
  "Collegamenti"; sintassi in `libraries/sim_models/pin_wiring.h`, valori predefiniti in
  SPEC §5). Gli errori (pin che non esiste, pin usato due volte, sensore che il robot non ha)
  compaiono accanto alla riga.
- Esempi: `sketches/esempio_teensy` (l'attaccante di `esempio_attaccante` scritto solo con i
  pin), `sketches/prova_pin` (legge ogni dispositivo dai pin e lo confronta con l'HAL, mondo
  `test_pins`), `sketches/misura_tempi` (da caricare sul Teensy vero, `TARATURA.md`).
- Lo sketch aspetta con `delay`, `delayMicroseconds` o un ciclo che chiama `micros()`: il
  tempo simulato passa solo dentro le chiamate al core (limiti nel README).
- Uno sketch con i pin e uno con `icaro_hal.h` possono stare nella stessa partita. Nel
  simulatore le funzioni di `icaro_hal.h` stanno nel namespace `icarohal`, quindi uno
  sketch con i pin può avere le sue `setMotor` o `kick`.
- Progetto e scelte del Teensy virtuale: `docs/TEENSY_VIRTUALE.md`.

## Librerie Arduino

Una libreria (per esempio Adafruit BNO055) si copia in `librerie/<Nome>/`, com'è nella
cartella `libraries` dell'Arduino IDE o come la scarica `git clone`; lo sketch la usa con
l'`#include` di sempre. Altre cartelle di librerie (per esempio quella dell'Arduino IDE)
si aggiungono con `ICARO_LIBRERIE` (separate da `:`, su Windows da `;`); se il percorso visto
dalla cartella del controller ha spazi o è su un altro disco, `sketch.mk` lo dice e la
libreria va copiata in `librerie/`.

```sh
cd controllers/esempio_bno055 && python3 ../../scripts/sketches.py --libraries esempio_bno055   # cosa compila sketch.mk
python3 scripts/sketches.py --flags sketches/esempio_bno055/esempio_bno055.ino                 # flag di make unit
```

- `scripts/sketches.py` segue gli `#include` dello sketch, degli header che raggiunge e dei
  sorgenti di ogni libreria trovata (senza preprocessore: conta anche un `#include` dentro
  un `#if`). Si compila `src/` con le sottocartelle (formato 1.5, con `library.properties`),
  altrimenti la cartella e `utility/` (1.0); mai `examples/` ed `extras/`.
- Vincono gli header dello sketch e del core (`libraries/arduino_sim`, `icaro_hal`,
  `icaro_common`); se due librerie hanno lo stesso header vince quella con lo stesso nome,
  altrimenti la prima (una nota lo dice).
- `sketch.mk` si ferma con un messaggio se due sorgenti hanno lo stesso nome di file (Webots
  compila tutti gli oggetti in una cartella) o se una libreria è in un percorso con spazi.
  Senza librerie in `librerie/` non chiama Python.
- La CI (job `adafruit`) prova le librerie Adafruit vere con `tests/adafruit/esempio_bno055`:
  per provarla in locale, copia le tre librerie in `librerie/` e l'esempio in `sketches/`,
  poi `make build` e `ICARO_ADAFRUIT=1` con il mondo `test_bno055` (non vanno nel commit).

## Configurazioni del robot

`robots/<nome>.json` contiene solo i campi cambiati rispetto ai default di
`protos/IcaroRobot.proto`, ad esempio `{"wheelAngles": [60, 180, 300], "mass": 1.35}`. Senza
file (`standard`) il robot è quello di default. Le scrive la scheda Robot dell'app; committale
per condividerle con il team. Il controllo del regolamento lancia `worlds/test_rules_robot.wbt`
con quei campi (diametro, altezza, massa).

Nei mondi temporanei (`worlds/.match_*.wbt` e simili, ignorati da git) i campi vengono scritti
nei nodi `IcaroRobot` da `scripts/robots.py`.

## Telemetria e camera

- `IcaroRobot { telemetry TRUE }` (o `--telemetry`, o la casella nell'app) scrive tutti i
  sensori e i comandi a ogni passo in `logs/telemetry_<robot>.csv`; a fine partita il
  lanciatore li sposta nella cartella della partita. All'intervallo l'arbitro riavvia i
  controller e il file continua, non riparte da zero.
- `IcaroRobot { camera TRUE }` aggiunge una camera frontale, letta dallo sketch con
  `cameraPixel(x, y)`.

## Camera omnidirezionale

Specifica in SPEC §4.5, taratura in [`TARATURA.md`](TARATURA.md), storia del lavoro in
[`CAMERA_OMNI.md`](CAMERA_OMNI.md).

```sh
python3 scripts/openmv_scripts.py                          # script della camera in openmv/
python3 scripts/openmv_scripts.py --new mio --from icaro_base
python3 libraries/openmv_sim/runner.py --offline foto.bmp --script openmv/icaro_base/main.py --frames 150
```

- `IcaroRobot { omniCamera TRUE omniScript "icaro_base" }`: la camera e il suo script
  (`openmv/<nome>/main.py`). Lo sketch legge i byte da `Serial1` (`omniUartPort`).
- Architettura: `libraries/icaro_hal/omni_camera.cpp` (dentro il controller) prende le 6 viste
  di Webots intorno allo specchio, calcola l'immagine con `sim_models/omni_optics.h`,
  `cube_env.h` e `omni_sensor.h`, e la passa a `libraries/openmv_sim/runner.py`, processo
  figlio che esegue lo script con CPython un fotogramma alla volta (lockstep, `protocol.py`).
  I byte che lo script scrive sulla UART tornano al controller e arrivano allo sketch con i
  tempi del baud (`sim_models/uart.h`).
- Un **modello OpenMV** nuovo: una voce in `MODELS` (e il sensore in `SENSORS`) di
  `libraries/openmv_sim/models.py`, e il nome nella scelta di `omniCameraModel` in
  `protos/IcaroRobot.proto`.
- Una **funzione della libreria immagine** nuova: in `libraries/openmv_sim/image.py` (o un
  modulo in `openmv_modules.py`), con un costo in `OP_COST_US` se lavora sui pixel e un test in
  `tests/unit/test_openmv_image.py` (confronto con un calcolo a forza bruta). Una funzione che
  manca dà `NotSimulatedError`: meglio un errore chiaro di un risultato diverso dalla camera vera.
- Test: gli esempi girano sulla foto `tests/unit/data/omni_fixture.bmp.gz`
  (`test_openmv_examples.py`, posa e oggetti scritti nel test); la catena intera in
  `test_omni_openmv`; lo sketch `esempio_camera` in `test_omni_striker`. Le geometrie e le
  soglie dipendono dallo specchio: se cambi apposta l'ottica o il sensore, rifai la foto di
  prova come scritto in cima a `test_openmv_examples.py` (è l'Anteprima della scheda Robot
  con il robot standard e la posa proposta: `logs/omni_preview/<data>.bmp`, poi gzip).
- La camera è lenta (circa 1/20 del tempo reale con OpenGL software): `test_omni_striker` è il
  mondo più lungo di `make test`.

## Taratura da terminale

```sh
python3 scripts/run_trial.py                                   # prove in simulazione -> logs/prova_sim.csv
python3 scripts/compare_runs.py logs/prova_sim.csv prova_vera.csv --aligned logs/confronto.csv
```

Procedura completa in [`TARATURA.md`](TARATURA.md), elenco dei parametri in [`KNOBS.md`](KNOBS.md).

## L'app

- `app/icaro_app.py`: server web con la sola libreria standard di Python. Ascolta solo su
  `127.0.0.1` (porta 8642 o la successiva libera) e ogni chiamata all'API vuole il codice
  casuale generato all'avvio, così altre pagine o altri computer non possono usarla.
- `app/ui/`: la pagina (HTML, CSS e JavaScript semplice, grafici in SVG). Niente librerie
  esterne né internet: funziona anche offline in gara.
- Un lavoro alla volta (compilazione, partita, prova) in un thread; la pagina chiede lo stato
  ogni mezzo secondo. Il pulsante Ferma chiude Webots.
- Una route nuova va in `App.ROUTES`; `tests/unit/test_app.py` controlla che ogni chiamata di
  `app.js` esista nel server.
- Le funzioni della camera omnidirezionale stanno in `app/omni_app.py` (classe `OmniMixin`, che
  `App` eredita, e le sue `ROUTES`): script, foto, soglie LAB e blob (con la stessa libreria
  immagine degli script), script su foto senza Webots, anteprima e camera in campo (lavori).
  Le foto stanno in `logs/omni_photos/`, le anteprime in `logs/omni_preview/`.
- Per il pacchetto unico futuro: Webots viene cercato da `match.find_webots()`, basterà
  aggiungere lì la cartella del pacchetto.

## Texture del campo

È generata: dopo aver cambiato misure o colori in `scripts/gen_field_texture.py`, lancia
`python3 scripts/gen_field_texture.py` e committa i PNG.

## Struttura

```
ICARO Sim.*    lanciatori dell'app (doppio clic)
app/           l'app: server Python e pagina (ui/)
worlds/        mondi Webots (test_*.wbt = test automatici)
protos/        campo, palla, robot (parametrici); RCJWorldInfo con passo e knob di contatto
controllers/   un controller Webots per sketch, arbitro, test
libraries/     icaro_hal (interfaccia hardware), icaro_common (codice comune agli sketch),
               sim_models (modelli fisici), arduino_sim (shim Arduino), sim_geom e sim_test (test),
               openmv_sim (la OpenMV simulata: libreria immagine, moduli, runner)
sketches/      codice del robot, uguale a quello che va sul microcontrollore
librerie/      librerie Arduino degli sketch, una cartella per libreria (come in Arduino IDE)
openmv/        script della camera omnidirezionale (main.py della OpenMV)
robots/        configurazioni del robot salvate dall'app
scripts/       partite, sketch, robot, taratura, generatori, runner dei test
docs/          specifica, roadmap, regolamento ufficiale
tests/unit/    test senza Webots (make unit)
tests/adafruit/ sketch di prova con le librerie Adafruit vere (solo nella CI, job adafruit)
logs/          partite, telemetria, prove (ignorata da git)
```
