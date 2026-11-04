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
contro quello standard, con telemetria) e controlla punteggio, CSV e regolamento.

## Partita

```sh
python3 scripts/match.py --yellow esempio_attaccante --blue esempio_attaccante --half 120 --fast --record --telemetry
```

- `--fast`: senza grafica, il più veloce possibile. Senza: Webots in tempo reale.
- `--yellow-robot` / `--blue-robot`: una configurazione di `robots/` (vedi sotto).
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
               sim_models (modelli fisici), arduino_sim (shim Arduino), sim_geom e sim_test (test)
sketches/      codice del robot, uguale a quello che va sul microcontrollore
robots/        configurazioni del robot salvate dall'app
scripts/       partite, sketch, robot, taratura, generatori, runner dei test
docs/          specifica, roadmap, regolamento ufficiale
tests/unit/    test senza Webots (make unit)
logs/          partite, telemetria, prove (ignorata da git)
```
