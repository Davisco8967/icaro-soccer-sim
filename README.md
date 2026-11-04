# I.C.A.RO Soccer Sim

Simulatore [Webots](https://cyberbotics.com) per RoboCupJunior **Soccer Infrared**
(ex Lightweight, regolamento 2026) del team I.C.A.RO.

L'obiettivo è provare **lo stesso codice Arduino C++ del robot vero** in simulazione:
campo regolamentare, palla IR da 42 mm, anello IR, sensori di linea, IMU, ultrasuoni,
trazione omni, kicker e dribbler. Poi partite 2 v 2 con arbitro automatico.

Stato: fasi 1-8 completate e strumenti della fase 9 pronti: campo 3D, palla IR, robot omni
parametrico con tutti i sensori, kicker e dribbler, sketch Arduino di esempio, partite 2 v 2 con
arbitro automatico (`worlds/match_2v2.wbt`), strumenti (lanciatore, telemetria, replay, camera)
e procedura di taratura. Manca solo la taratura sul robot vero.

## Partita 2 v 2

Apri `worlds/match_2v2.wbt` e premi play: gialli (Y1, Y2) contro blu (B1, B2), due tempi da 10
minuti. Punteggio e tempo in alto a sinistra, eventi nella console e in `logs/match_<data>.jsonl`.
Per cambiare lo sketch di una squadra cambia il campo `controller` dei suoi due robot; per la
durata, `--half` nei `controllerArgs` dell'arbitro.

Da riga di comando (dopo `make build`):

```sh
python3 scripts/match.py --yellow esempio_attaccante --blue esempio_attaccante --half 120 --fast --record
```

`--fast` gioca senza grafica il più veloce possibile; `--record` salva il replay in
`logs/match_<data>/replay.html` (aprilo con `python3 -m http.server` da quella cartella).

## Telemetria e camera

Nel mondo, sul robot: `telemetry TRUE` scrive `logs/telemetry_<nome>.csv` con tutti i sensori e i
comandi a ogni passo (per i grafici, ad esempio in un foglio di calcolo); `camera TRUE` aggiunge
una camera frontale leggibile dallo sketch con `cameraPixel(x, y)`. Piano completo in [`docs/ROADMAP.md`](docs/ROADMAP.md),
misure e modelli in [`docs/SPEC.md`](docs/SPEC.md).

## Requisiti

- Webots **R2025a**
- macOS: Command Line Tools (`xcode-select --install`). Linux: `make`, `g++`, `xvfb`
- Windows 10/11: Python 3 da [python.org](https://www.python.org/downloads/windows/), con la
  casella "Add python.exe to PATH" spuntata (serve anche a Webots per l'arbitro). `make` e il
  compilatore sono già dentro Webots

## Uso

```sh
make build   # compila i controller
make test    # lancia i test di simulazione senza grafica (fallisce anche sui warning)
make unit    # test senza Webots (C++ e Python)
```

Su Windows apri il Prompt dei comandi nella cartella del progetto e scrivi gli stessi comandi
(`make build`, `make test`, `make unit`; in PowerShell `.\make build`). Li esegue `make.cmd`, che
trova Webots da solo e usa il `make` e il `g++` che Webots installa. Negli script scrivi `python`
al posto di `python3`, ad esempio `python scripts\match.py --fast`.

La texture del campo è generata: dopo aver cambiato misure o colori in
`scripts/gen_field_texture.py`, lancia `python3 scripts/gen_field_texture.py` e committa i PNG.

Per vedere la simulazione: apri Webots, `File > Open World`, scegli un file in `worlds/`.

## Uno sketch nuovo

1. Copia `sketches/esempio_attaccante/` in `sketches/<nome>/` e rinomina il `.ino` in `<nome>.ino`.
   Usa solo `Arduino.h`, `<icaro_hal.h>` e `<icaro_common.h>`: lo stesso file va sul robot vero.
2. Crea `controllers/<nome>/Makefile` con `SKETCH = <nome>` e
   `include ../../libraries/arduino_sim/sketch.mk`, e `controllers/<nome>/<nome>.cpp` con
   `#include "Arduino.h"` e `#include "../../sketches/<nome>/<nome>.ino"`.
3. In un mondo metti `IcaroRobot { controller "<nome>" }`, poi `make build`.

## Taratura sul robot vero

Tutti i parametri da tarare sono in [`docs/KNOBS.md`](docs/KNOBS.md); come misurarli è in
[`docs/TARATURA.md`](docs/TARATURA.md). Le tre prove registrate usano lo stesso sketch sul robot e in
simulazione (`sketches/prova_taratura`):

```sh
python3 scripts/run_trial.py                                   # prove in simulazione -> logs/prova_sim.csv
python3 scripts/compare_runs.py logs/prova_sim.csv prova_vera.csv --aligned logs/confronto.csv
```

## Struttura

```
worlds/        mondi Webots (test_*.wbt = test automatici)
protos/        campo, palla, robot (parametrici); RCJWorldInfo con passo e knob di contatto
controllers/   un controller Webots per sketch, arbitro, test
libraries/     icaro_hal (interfaccia hardware), icaro_common (codice comune agli sketch),
               sim_models (modelli fisici), arduino_sim (shim Arduino), sim_geom e sim_test (test)
sketches/      codice del robot, uguale a quello che va sul microcontrollore
docs/          specifica, roadmap, regolamento ufficiale
scripts/       generatori, setup, runner dei test, lanciatore partite, taratura
tests/unit/    test senza Webots (make unit)
```
