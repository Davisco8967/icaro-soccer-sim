# I.C.A.RO Soccer Sim

Simulatore [Webots](https://cyberbotics.com) per RoboCupJunior **Soccer Infrared**
(ex Lightweight, regolamento 2026) del team I.C.A.RO.

L'obiettivo è provare **lo stesso codice Arduino C++ del robot vero** in simulazione:
campo regolamentare, palla IR da 42 mm, anello IR, sensori di linea, IMU, ultrasuoni,
trazione omni, kicker e dribbler. Poi partite 2 v 2 con arbitro automatico.

Stato: fase 6 completata: campo 3D, palla IR, robot omni parametrico con tutti i sensori, kicker e
dribbler, e lo sketch Arduino di esempio `sketches/esempio_attaccante` che gioca da solo
(`worlds/striker_demo.wbt`). Piano completo in [`docs/ROADMAP.md`](docs/ROADMAP.md),
misure e modelli in [`docs/SPEC.md`](docs/SPEC.md).

## Requisiti

- Webots **R2025a**
- macOS: Command Line Tools (`xcode-select --install`). Linux: `make`, `g++`, `xvfb`

## Uso

```sh
make build   # compila i controller
make test    # lancia i test di simulazione senza grafica (fallisce anche sui warning)
make unit    # test senza Webots (C++ e Python)
```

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

## Struttura

```
worlds/        mondi Webots (test_*.wbt = test automatici)
protos/        campo, palla, robot (parametrici); RCJWorldInfo con passo e knob di contatto
controllers/   un controller Webots per sketch, arbitro, test
libraries/     icaro_hal (interfaccia hardware), icaro_common (codice comune agli sketch),
               sim_models (modelli fisici), arduino_sim (shim Arduino), sim_geom e sim_test (test)
sketches/      codice del robot, uguale a quello che va sul microcontrollore
docs/          specifica, roadmap, regolamento ufficiale
scripts/       generatori, setup, runner dei test di mondo
tests/unit/    test senza Webots (make unit)
```
