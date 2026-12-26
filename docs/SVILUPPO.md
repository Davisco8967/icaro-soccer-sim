# Sviluppo: terminale, test e struttura

Per usare il simulatore basta l'app (vedi il [README](../README.md)). Qui ci sono le stesse cose
da terminale, i test e come è fatto il progetto.

## Requisiti

- Webots **R2027a**. Se non è nella cartella di default, imposta `WEBOTS_HOME` (la cartella di
  Webots, su Mac `Webots.app`). Nel pacchetto unico è già dentro ([sotto](#il-pacchetto-unico)).
- macOS: Command Line Tools (`xcode-select --install`). Linux: `make`, `g++`, `xvfb`.
- Windows 10/11: Python 3 da python.org con "Add python.exe to PATH". `make`, `sh` e `g++` sono
  dentro Webots: `make.cmd` li trova da solo.

## Comandi

```sh
make app     # apre l'app in una finestra sua (come il doppio clic su ICARO Sim)
make build   # compila tutti i controller (e crea quelli degli sketch nuovi)
make unit    # test senza Webots: C++, sketch compilati come per il microcontrollore, Python
make test    # compila, lancia ogni worlds/test_*.wbt senza grafica, poi l'autotest dell'app
```

Su Windows gli stessi comandi nel Prompt dei comandi, nella cartella del progetto (in
PowerShell `.\make build`). Negli script scrivi `python` al posto di `python3`.

Un test di mondo passa solo se Webots esce con 0 **e** stampa `PASS test_<nome>`; anche un
warning di Webots lo fa fallire. Lo schema da copiare è `controllers/test_smoke/`.
`python3 app/icaro_app.py --selftest` gioca una partita breve attraverso l'app (robot a 3 ruote
contro quello standard, con telemetria) e controlla punteggio, CSV, regolamento, la vista 2D dal
vivo (`live.json`) e il replay 2D (`poses.csv`); poi fa
un'anteprima della camera omnidirezionale e ci fa girare `icaro_base`, che deve vedere la palla
dove è.

Un mondo ha al massimo 10 minuti (`TIMEOUT_S` di `scripts/run_worlds.py`; quelli più lenti, come
`test_omni_striker`, sono in `TIMEOUTS`). Se non finisce, il runner chiude Webots con tutto
quello che ha lanciato, così il mondo dopo parte pulito. Un mondo solo:
`make test WORLDS="worlds/test_hall.wbt"`.

Webots stesso, raramente, va in crash: nella CI del 7 dicembre 2026 `test_omni_striker` è finito
con `free(): corrupted unsorted chunks` e uscita 134 mentre riavviava il controller del robot,
su un commit che non toccava quel mondo; in locale lo stesso mondo è passato 4 volte su 4 con lo
stesso risultato. Se un mondo fallisce così (uscita 134, `Aborted`, senza un `FAIL` del test),
rilancialo da solo in locale; se passa, rilancia nella CI solo il job fallito ("Re-run failed
jobs"). Un `FAIL` scritto dal test invece è un errore vero.

## Partita

```sh
python3 scripts/match.py --yellow esempio_attaccante --blue esempio_attaccante --half 120 --fast --record --telemetry
```

- `--fast`: senza grafica, il più veloce possibile. Senza: Webots in tempo reale.
- `--yellow-robot` / `--blue-robot`: una configurazione di `robots/` (vedi sotto).
- `--yellow-camera` / `--blue-camera`: lo script di `openmv/` della camera omnidirezionale di
  quella squadra (accende la camera sui suoi robot).
- Robot 2 diverso dal robot 1 (fase 16): `--yellow2` / `--blue2` (sketch), `--yellow2-robot`
  / `--blue2-robot`, `--yellow2-camera` / `--blue2-camera` (`none` = senza camera). Senza,
  il robot 2 è uguale al robot 1. Esempio attaccante + portiere:
  `python3 scripts/match.py --yellow esempio_attaccante --yellow2 esempio_portiere --fast`, oppure
  `--yellow esempio_squadra` (stesso sketch, ruolo da `robotNumber()`).
- `--light {normale,scarsa,forte,finestra}`, `--flicker 0..1`, `--audience`: luce, sfarfallio
  e pubblico della sala (SPEC §4.6).
- `--seed N`: un altro seme del rumore dei sensori, quindi un'altra partita (stesso seme,
  stessa partita); dal seme viene anche il sorteggio del primo calcio d'inizio (fase 18:
  senza seme batte sempre il giallo).
- Ogni partita ha la sua cartella `logs/match_<data>/`: `info.json` (squadre, impostazioni,
  risultato), `events.jsonl` (log dell'arbitro), `poses.csv` (palla e robot 10 volte al
  secondo), `replay.html` (`--record`) e `telemetry_<robot>.csv` (`--telemetry`). L'app apre il
  replay con un clic; da terminale serve un server web: `python3 -m http.server` in quella
  cartella. `python3 scripts/stats.py logs/match_<data>` stampa gol, falli e possesso.
- Vista dall'app (fase 19, SPEC §6bis): durante la partita l'arbitro scrive `live.json` nella
  cartella (`--live`) e la scheda Partita disegna il campo 2D da lì (`GET /api/match/live`);
  per una partita finita il replay 2D legge `poses.csv` (`GET /api/match/poses?id=`, che dà
  anche eventi e file di telemetria) e condivide il cursore con la scheda Telemetria.
- Inquadratura della vista 3D (fase 22): `--view tribuna` (come il mondo, da dietro il lato
  lungo), `--view alto` (dall'alto, porta blu a destra come il campo 2D dell'app), `--view
  palla` (segue la palla). `match.py` scrive i campi del `Viewpoint` nel mondo della partita
  (`VIEWS`); nell'app è la scelta accanto a "Guarda in 3D". Con `--fast` non serve.
- Vista 3D dentro l'app (fase 27a): `--stream` fa partire Webots ridotto a icona (`--minimize
  --no-rendering`, su Linux senza schermo con `xvfb-run`) con `--stream=w3d --port=1234`:
  Webots manda la scena e i suoi cambiamenti su un WebSocket alla prima porta libera da 1234 e
  lo scrive ("Streaming server listening on port N", letto da `match.stream_port`). Nell'app
  è "Nell'app" accanto a "Guarda in 3D" (predefinito; "Finestra di Webots" fa come prima).
- Finestra di Webots pulita: senza `--fast` né `--stream` Webots parte con `--batch --mode=realtime`;
  `--field-only` (casella "solo campo") aggiunge `--fullscreen`. Prima,
  `scripts/webots_prefs.py` toglie dalle preferenze di Webots la ricerca degli aggiornamenti
  e il tour del primo avvio (`--show` per vedere cosa cambia; `ICARO_NO_WEBOTS_PREFS=1` per
  non toccarle).
- Arbitro manuale (fase 18): i pulsanti dell'app (pausa, ripresa, kick-off neutro, robot
  danneggiato) scrivono `control.json` nella cartella della partita, che l'arbitro automatico
  legge ogni 0,2 s di simulazione. Da terminale, durante una partita:
  `python3 -c "import sys; sys.path.insert(0, 'scripts'); import match; match.referee_command('logs/match_<data>', 'pause')"`.
- Regole dell'arbitro (SPEC §6, fase 18): oltre a fuori, difesa multipla, spinta e mancanza
  di progresso, l'arbitro chiama **danneggiato** un robot ribaltato, fermo da 20 s, partito
  prima del via, o fuori (o in difesa multipla) 3 volte in un minuto: resta fuori un minuto e
  non rientra al kick-off finché non è "riparato". Il robot tolto vede `startSignal()` falso.
  Chi va fuori campo rientra in un angolo alla prima interruzione dopo il minuto (regole 2027).
  Le soglie sono in `controllers/referee/rcj_rules.py` (`DEFAULTS`, elenco in `docs/KNOBS.md`).
- Regole personalizzate (fase 32, SPEC §6): nell'app il riquadro **Regole dell'arbitro** sotto
  "Gioca" sceglie un punto di partenza (Regolamento 2027, Allenamento, Solo gol) e cambia
  regola per regola; i valori diversi dal regolamento sono evidenziati, quelli di una regola
  spenta in grigio. Le scelte restano nel browser, valgono per partite e serie, e si salvano
  o ricaricano come file (Esporta / Importa). Da terminale lo stesso file:
  `python3 scripts/match.py --rules regole.json` (anche `series.py --rules`), con
  `{"preset": "allenamento", "lop_time": 15}`. Ogni partita lo copia in `rules.json` nella sua
  cartella e l'evento `match_start` elenca le regole diverse dal regolamento. Per aggiungere una
  regola: chiave in `DEFAULTS`, descrizione in `SETTINGS` (gruppo, testo, tipo, limiti) e, se
  dipende da un interruttore, `REQUIRES`; l'app costruisce il modulo da sola
  (`rcj_rules.describe_settings()` nello stato, `refereeRules` in `app.js`).

## Serie: la versione nuova è davvero migliore?

Una partita sola dice poco. Una serie gioca molte partite veloci tra due versioni, ognuna con
un seme diverso, e dice se la differenza è vera (SPEC §7):

```sh
python3 scripts/series.py --a mio_sketch --b esempio_attaccante --matches 20 --half 60 --parallel 2
```

- A gioca gialla nelle partite dispari e blu nelle pari; `--a2` / `--b2` danno uno sketch
  diverso al robot 2, `--a-robot` / `--b-robot` una configurazione di `robots/`.
- `--parallel K`: K partite insieme, una per core del processore (in più rallentano tutte).
- Dopo ogni partita il terminale scrive quanto manca alla fine (`about 12 min left`): le
  partite che restano, K alla volta, ognuna lunga quanto la media di quelle finite (`series.eta`).
- Alla fine: vinte, pari e perse di A, differenza reti media con l'intervallo al 95%, partite
  decise vinte con l'intervallo di Wilson, falli, possesso e il verdetto ("A è meglio",
  "B è meglio", "pari", "gioca più partite"). Tutto in `logs/series_<data>/`; di nuovo con
  `python3 scripts/stats.py logs/series_<data>`.
- Nell'app: scheda Partita, riquadro "Serie di partite". A sono i Gialli, B i Blu. Mentre la
  serie gira, accanto all'avanzamento c'è il tempo che manca ("circa 12 min alla fine"), che
  scende da solo tra una partita e l'altra.

Si può anche aprire `worlds/match_2v2.wbt` in Webots e premere play: lo sketch di una squadra è
il campo `controller` dei suoi due robot, la durata è `--half` nei `controllerArgs`
dell'arbitro, il log va in `logs/match_<data>.jsonl`.

## Palestra di situazioni

Scheda **Palestra** dell'app: scegli o disegni una situazione (palla e robot si trascinano; la punta
davanti al robot lo gira, quella della palla le dà velocità), scegli lo sketch e quante prove, e leggi
quante volte riesce. Con "Confronta con" due versioni giocano le stesse prove. **Prova tutte** passa
in rassegna le situazioni salvate: da fare prima di cambiare il codice della gara. Dal replay di una
partita **Allena questo momento** apre la situazione di quell'istante.

- Da terminale: `python3 scripts/scenarios.py run rigore --yellow nuovo --against vecchio --tries 20`,
  `... all --yellow nuovo`, `... list`. Le situazioni sono file in `situazioni/`: vanno in git.
- Dove sta cosa: `controllers/referee/drill.py` (formato, controlli, variazioni, esiti; senza Webots),
  `scripts/scenarios.py` (file, lancio, statistica), `app/drill_app.py` (route `/api/situazioni…`),
  `drillTab` in `app/ui/app.js`. Formato ed esiti: SPEC §6ter.
- Un obiettivo nuovo va in `GOALS` e in `Drill._outcome`, un esito nuovo in `WHY` e in `DRILL_WHY` di
  `app.js`, con un caso in `tests/unit/test_scenarios.py`.
- Quando scrivi una situazione provala anche col robot **fermo**: se riesce lo stesso non misura niente.
- Insidia di Webots: se la palla viene spostata e spinta nello stesso passo resta ferma, perciò
  `place_ball` e `roll_ball` sono in passi diversi (lo controlla il test).

## Autotuning

Riquadro **Regola da solo i numeri** in fondo alla Palestra: scegli i numeri dello sketch che possono
cambiare (con minimo e massimo) e le situazioni; il computer prova tante versioni e propone la migliore,
che diventa uno sketch **nuovo**. Per proporre un numero già pronto, un commento sulla sua riga:

```cpp
const float CHASE_DUTY = 0.5f;   // going to the ball @regola 0.3 .. 0.9
#define FRONT_DEG 12             // @regola 5 .. 25
```

- Da terminale: `python3 scripts/tune.py <sketch> --exam palla_alle_spalle` (`--list` elenca i numeri,
  `--set NOME=MIN..MAX` ne sceglie altri, `--resume tune_...` riprende). Metodo e verdetti: SPEC §6quater.
- Dove sta cosa: `scripts/tune.py` (lettura dello sketch, ricerca `search()` senza Webots, copie, file),
  `app/tune_app.py` (route `/api/regola…`), `tuneCard` in `app/ui/app.js`.
- **Una sola compilazione**: lo sketch viene copiato in `sketches/icaro_regola_<nome>/` (nascosto dagli
  elenchi, fuori da git, cancellato alla fine) e lì i numeri scelti diventano
  `icaro_tune_value("NOME", valore)`, che legge la variabile d'ambiente `ICARO_TUNE`. Un numero usato
  dove il C++ vuole una costante (grandezza di un array, `case`, `#if`) non compila: l'errore lo dice.
- Si possono regolare solo costanti scritte come numero semplice (`const`, `constexpr`, `#define`),
  una volta sola nello sketch; quelle calcolate da loro (`const float META = VEL / 2;`) le seguono.
- La ricerca sta in `logs/tune_<data>.json`, con ogni prova fatta: fermarla o chiudere l'app non perde
  niente. Se lo sketch cambia nel frattempo non si riprende (`impronta`).

## Progetti PlatformIO

Il robot si programma con **VS Code e PlatformIO**, in file `.cpp` e `.h`; build e upload sul
Teensy da VS Code. Il simulatore usa la stessa struttura: ogni sketch in `sketches/<nome>/` è
un progetto PlatformIO, e lo stesso `src/` gira sul Teensy e sul robot simulato.

```
sketches/robot_ikaro/
  platformio.ini     [env:teensy41]: platform = teensy, board = teensy41, framework = arduino
  src/main.cpp       #include <Arduino.h>, setup() e loop() (anche altri .cpp e sottocartelle)
  include/*.h        header del progetto
  lib/<Nome>/        librerie private (src/ e include/, come le compila PlatformIO)
```

```sh
python3 scripts/sketches.py --new attaccante_2026                          # dal modello base
python3 scripts/sketches.py --new attaccante_2026 --from esempio_teensy      # copia di uno sketch
python3 scripts/sketches.py --new robot_ikaro --import ~/Documents/PlatformIO/Projects/robot   # progetto del robot
python3 scripts/sketches.py --new robot_ikaro --import ~/Documents/PlatformIO/Projects/robot --update
```

- **Cosa legge il simulatore.** Tutti i `.cpp` e `.c` di `src/` (sottocartelle comprese),
  `include/` e `src/` per gli header, la scheda `board = ...` e i `-D` di `build_flags`
  dell'ambiente del robot: il primo di `default_envs`, altrimenti il primo `[env:...]` con una
  scheda, mai `[env:sim]`; vale l'eredità da `[env]` e `${env.build_flags}`. Gli altri flag
  (`-O2`, `-Wall`...) sono per il compilatore del Teensy e restano fuori; un `-D` con spazi o
  virgolette (`-DNOME=\"x\"`) non passa e una nota lo dice. Senza scheda (gli esempi con
  `icaro_hal.h`) si usa la scheda generica.
- **Sottocartelle di `src/`** (`src/camera/camera.cpp`, `src/motors/motors.h`...): si
  compilano tutte; un `#include "camera/camera.h"` da `main.cpp` o `"../motors/motors.h"` da
  un'altra sottocartella funziona come in PlatformIO. Gli header di `include/` e `src/`
  vengono prima di quelli del simulatore (un vostro `line.h` vince su quello di
  `icaro_common`); le librerie dopo (il `Wire.h` del simulatore vince). Due sorgenti con lo
  stesso nome di file (`src/motors/pins.cpp` e il `pins.cpp` del core, o due `movement.cpp`)
  si compilano lo stesso: Webots mette tutti gli oggetti in una cartella, quindi gli altri
  passano da un file in `controllers/<nome>/build/sorgenti/` che li include.
- **Ogni file `.cpp` include `<Arduino.h>`** come vuole PlatformIO: niente prototipi
  automatici come con l'`.ino`, una funzione si dichiara prima di usarla (in un `.h`).
  `make unit` compila ogni `src/*.cpp` senza Webots e senza aggiungere `Arduino.h`.
- **La scheda** si cambia in `platformio.ini`, come per il robot vero: nell'app, accanto allo
  sketch, c'è "PlatformIO · Teensy 4.1" al posto del menu.
- **Il controller** `controllers/<nome>/` è solo un `Makefile` (`SKETCH = <nome>`,
  `PROJECT = platformio`, la scheda); `libraries/arduino_sim/sketch.mk` chiede a
  `scripts/sketches.py --libraries <nome>` sorgenti, cartelle, `-D` e librerie (serve Python,
  che c'è sempre con l'app). `make build` scrive il controller di uno sketch nuovo, e lo
  riscrive se cambia la scheda o se un `.ino` diventa un progetto.
- **Il progetto del robot vero** sta nella sua cartella: "Importa progetto PlatformIO" (scheda
  Sketch dell'app, o `--import`) ne copia `platformio.ini`, `src/`, `include/`, `lib/` e le
  librerie già scaricate (`.pio/libdeps/`); il resto (`.pio/build`, `.vscode`, `.claude`,
  `test/`...) resta fuori. Gli script della OpenMV del progetto (`openmv/main.py`, o
  `openmv/<x>/main.py`) vanno in `openmv/<nome>/` (o `openmv/<nome>_<x>/`) del simulatore:
  sceglilo come script della camera del robot (Partita o Robot) e il codice legge la camera
  dalla sua seriale come sul robot vero (porta nella configurazione del robot, "Porta dello
  sketch"). Uno script del simulatore con lo stesso nome non viene mai sovrascritto. Serve
  per partite e serie; dopo una modifica in VS Code, "Aggiorna" (`--update`) ricopia tutto.
  Per provarlo su un robot senza copiarlo: "Collega PlatformIO" (sezione "Campo di prova e
  flash"). In alternativa si apre direttamente `sketches/<nome>/` in VS Code: PlatformIO
  compila per il Teensy lo stesso `src/` che usa il simulatore.
- **Gli sketch `.ino`** di prima (`sketches/<nome>/<nome>.ino`, scheda in `sketch.yaml`)
  funzionano ancora, come l'Arduino IDE (sezione "Campo di prova e flash"); gli esempi del
  progetto e il modello base sono tutti progetti PlatformIO.
- Il nome: minuscole, cifre e `_`, al massimo 31 caratteri, deve iniziare con una lettera.

## Sketch con i pin del Teensy

Uno sketch scritto per il Teensy, con `pinMode`, `digitalRead`, `analogRead`, `pulseIn`,
interrupt, `IntervalTimer`, `EEPROM`, gira sul robot simulato con la sua scheda:

```sh
python3 scripts/sketches.py --flags sketches/esempio_teensy/src/main.cpp   # -DARDUINO_SIM_BOARD_TEENSY41 ...
```

- La scheda è `board = teensy41` (o `teensy40`) nel `platformio.ini` del progetto (sezione
  "Progetti PlatformIO"); dopo averla cambiata, `make build` ricompila il controller. Uno
  sketch `.ino` la tiene in `sketches/<nome>/sketch.yaml` (`default_fqbn: teensy:avr:teensy41`)
  e la sceglie dal menu della scheda Sketch dell'app. Una copia di uno sketch tiene la sua scheda.
- I pin dei dispositivi sono il campo `wiring` del robot (scheda Robot, sezione
  "Collegamenti"; sintassi in `libraries/sim_models/pin_wiring.h`, valori predefiniti in
  SPEC §5). Gli errori (pin che non esiste, pin usato due volte, sensore che il robot non ha)
  compaiono accanto alla riga.
- Esempi: `sketches/esempio_portiere` (portiere sulla linea della propria area) ed
  `esempio_squadra` (attaccante come robot 1, portiere come robot 2; posizione, limiti e
  portiere in `libraries/icaro_common/field.h` e `goalie.h`), `sketches/esempio_teensy`
  (l'attaccante di `esempio_attaccante` scritto solo con i pin), `sketches/prova_pin` (legge ogni dispositivo dai pin e lo confronta con l'HAL, mondo
  `test_pins`), `sketches/misura_tempi` (da caricare sul Teensy vero, `TARATURA.md`).
- Lo sketch aspetta con `delay`, `delayMicroseconds` o un ciclo che chiama `micros()`: il
  tempo simulato passa solo dentro le chiamate al core (limiti nel README).
- Uno sketch con i pin e uno con `icaro_hal.h` possono stare nella stessa partita. Nel
  simulatore le funzioni di `icaro_hal.h` stanno nel namespace `icarohal`, quindi uno
  sketch con i pin può avere le sue `setMotor` o `kick`.
- Progetto e scelte del Teensy virtuale: `docs/TEENSY_VIRTUALE.md`.

## Librerie Arduino

Un progetto PlatformIO trova le sue librerie dove le trova PlatformIO: prima `lib/<Nome>/`
del progetto, poi quelle di `lib_deps` che PlatformIO ha scaricato in
`.pio/libdeps/<ambiente>/` (basta un build per il Teensy in VS Code; "Importa progetto
PlatformIO" le copia). Il simulatore non scarica niente: se manca un header, prima fai il build
in VS Code. Le librerie comuni a tutti gli sketch si copiano in `librerie/<Nome>/`, com'è nella
cartella `libraries` dell'Arduino IDE o come la scarica `git clone`; lo sketch la usa con
l'`#include` di sempre. Altre cartelle di librerie si aggiungono con `ICARO_LIBRERIE`
(separate da `:`, su Windows da `;`). Una libreria in un percorso che make non sa leggere (con
spazi, come `.pio/libdeps/teensy41/Adafruit BNO055`, o su un altro disco) si compila da una
sua copia in `controllers/<nome>/build/librerie/`, rifatta a ogni build.

```sh
cd controllers/esempio_bno055 && python3 ../../scripts/sketches.py --libraries esempio_bno055   # cosa compila sketch.mk
python3 scripts/sketches.py --flags sketches/esempio_bno055/src/main.cpp                       # flag di make unit
```

- `scripts/sketches.py` segue gli `#include` dello sketch, degli header che raggiunge e dei
  sorgenti di ogni libreria trovata (senza preprocessore: conta anche un `#include` dentro
  un `#if`). Si compila `src/` con le sottocartelle (formato 1.5, con `library.properties`;
  o con `library.json`, o in `lib/` e `.pio/libdeps/`, con gli header anche in `include/`),
  altrimenti la cartella e `utility/` (1.0); mai `examples/` ed `extras/`.
- Vincono gli header dello sketch e del core (`libraries/arduino_sim`, `icaro_hal`,
  `icaro_common`); se due librerie hanno lo stesso header vince quella con lo stesso nome,
  altrimenti la prima (una nota lo dice).
- `sketch.mk` si ferma con un messaggio se due sorgenti hanno lo stesso nome di file (Webots
  compila tutti gli oggetti in una cartella) o se un file di una libreria ha spazi nel nome.
  Per uno sketch `.ino` senza librerie in `librerie/` non chiama Python.
- La CI (job `adafruit`) prova le librerie Adafruit vere con `tests/adafruit/esempio_bno055`:
  per provarla in locale, copia le tre librerie in `librerie/` e l'esempio in `sketches/`,
  poi `make build` e `ICARO_ADAFRUIT=1` con il mondo `test_bno055` (non vanno nel commit).

## Campo di prova e flash

Il Teensy virtuale (fase 14, `docs/TEENSY_VIRTUALE.md` §4-§5): un programma compilato si
carica su un robot mentre Webots gira, e il suo `Serial` arriva al monitor dell'editor.

- **Dall'app**: scheda "Campo di prova", "Accendi" (3D nell'app, con la finestra di Webots o
  veloce). Per ogni robot
  "Carica" compila uno sketch del progetto e lo carica; "Riavvia" è il tasto reset,
  "Svuota" lo ferma, "Rimetti a posto" riporta il robot al suo posto. La vista Serial apre la
  porta USB del robot come un Serial Monitor (`while (!Serial)` va avanti). Il riquadro
  "Sensori e pin dal vivo" mostra cosa il programma del robot scelto legge e comanda.
- **Da PlatformIO** (il modo del team): nella stessa scheda, "Collega PlatformIO" con la
  cartella del progetto (quella con `platformio.ini`) e il robot. Poi in VS Code si sceglie
  l'ambiente `env:sim`, Upload e Monitor; `env:teensy41` resta quello del Teensy vero. L'app
  deve essere aperta: se il campo è spento, l'upload lo accende.
- **Dall'Arduino IDE 2**: nella stessa scheda, "Installa per l'Arduino IDE" (sketchbook vuota:
  quella dell'IDE). Riavviato l'IDE, scheda "ICARO Sim · Teensy 4.1 (virtuale)", porta "ICARO
  Sim · giallo 1" (le porte ci sono con l'app aperta), Carica e Serial Monitor. Da terminale:
  `python3 tools/arduino/icaro_arduino.py install` (`where` dice quale sketchbook usa l'IDE).
  Con Arduino CLI: `arduino-cli compile --fqbn icaro:sim:teensy41 --upload -p giallo1 <sketch>`
  e `arduino-cli monitor -p giallo1 --fqbn icaro:sim:teensy41`.
- **Da terminale**, con un programma già compilato per il simulatore:

  ```sh
  python3 tools/icaro_upload.py --robot blu1 --label prova controllers/prova_flash/prova_flash
  ```

  Le porte USB sono `socket://localhost:8651` (`giallo1`) … `8654` (`blu2`), `USB_PORT_BASE`
  in `scripts/flash.py`.
- **In partita**: nella scheda Partita, come sketch di una squadra, "Programmi caricati su
  giallo1 e giallo2" (o blu1 e blu2). I programmi caricati restano anche chiudendo l'app
  (`logs/campo/programmi/caricati.json`).
- **Dal vivo** (fase 19): ogni robot del campo riceve `ICARO_LIVE` (`flash.LIVE_ENV`) con il
  percorso di `logs/campo/dal_vivo/live_<robot>.json`; la HAL lo riscrive 4 volte al secondo
  (`libraries/sim_models/live_json.h`, i pin da `WiredRobot::pinsJson`), `GET
  /api/campo/live?robot=` lo legge. Un controller lanciato a mano con la stessa variabile
  scrive lo stesso file. Formato in SPEC §6bis.
- **Codice**: `scripts/flash.py` (porte USB, programmi, ambiente del controller extern),
  `app/flash_app.py` (campo, partita, rotte `/api/campo/*` e `/api/flash/<robot>`),
  `libraries/arduino_sim/usb_link.*` (il `Serial` del programma su stdin e stdout),
  `controllers/campo_prova` (supervisore del campo), `controllers/teensy_vuoto`,
  `tools/icaro_upload.py`, `tools/platformio/icaro_sim.py`, `tools/arduino/` (piattaforma
  `icaro:sim`, installazione `icaro_arduino.py`, `icaro_discovery.py`, `icaro_monitor.py`).
- **Prove**: unità in `tests/unit/test_flash*.py`, `test_platformio.py` e
  `test_arduino_ide.py`; mondo `test_flash`;
  il selftest dell'app (`make test`) accende il campo e gioca una partita con un programma
  caricato. Il job CI `platformio` usa PlatformIO vero; in locale, con PlatformIO installato:

  ```sh
  ICARO_PIO=pio python3 tests/platformio/check_platformio.py   # Linux: usa `script` per il monitor
  ```

  Il job CI `arduino` (e un passo del job `windows`) usa Arduino CLI vero, scaricato con la
  versione e lo SHA-256 fissati (`tests/arduino/get_arduino_cli.py`); in locale, con Arduino
  CLI installato (lavora in una sketchbook e una cartella dati temporanee):

  ```sh
  ICARO_ARDUINO_CLI=arduino-cli python3 tests/arduino/check_arduino.py
  ```

## Configurazioni del robot

`robots/<nome>.json` contiene solo i campi cambiati rispetto ai default di
`protos/IcaroRobot.proto`, ad esempio `{"wheelAngles": [60, 180, 300], "mass": 1.35}`. Senza
file (`standard`) il robot è quello di default. Le scrive la scheda Robot dell'app; committale
per condividerle con il team. Il controllo del regolamento lancia `worlds/test_rules_robot.wbt`
con quei campi (diametro, altezza, massa).

Nei mondi temporanei (`worlds/.match_*.wbt` e simili, ignorati da git) i campi vengono scritti
nei nodi `IcaroRobot` da `scripts/robots.py`.

Nella scheda Robot la **Vista dall'alto** (colonna di sinistra, resta in vista mentre si scorre)
disegna in scala il robot che si sta modificando, anche prima di salvarlo: il prisma del corpo
con il suo colore, le ruote (`wheelAngles`, `wheelDistance`, `wheelRadius`, `wheelWidth`), i
sensori IR e di linea sui loro anelli, gli ultrasuoni sul bordo, la bocca con il kicker
(`mouthDepth`, larga come in `IcaroRobot.proto`), i LED dietro e lo specchio della camera omni.
Avanti è in alto; passando sopra un pezzo si legge il suo numero (`ir 3`, `ruota 0`…). La card
**Pin della scheda** mostra tutti i pin del microcontrollore scelto nei componenti (Teensy 4.1
se nessuno): `~` PWM, `A0`… analogici, `SDA`/`SCL` I2C, e per ogni pin collegato il dispositivo
(`motor 0 pwm`, `ir 3`, `Wire SDA`), con gli errori dei collegamenti sotto. La calcola
`POST /api/robot/pins` con `boards.pin_usage()`, lo stesso parser di `check_wiring()`; i pin
PWM vengono dalla maschera `pwmPins` di `boards.h` o da `pin_pwm` dei componenti. Sopra i campi,
**Cerca un campo** filtra per nome o etichetta (anche il nome del gruppo) e **Solo cambiati**
lascia i campi cambiati a mano.

**Importa da Fusion** (riquadro Configurazioni, anche dalla palette Ctrl+K) trasforma un export di
Fusion (`.icaro.zip` dello script, oppure `.obj`/`.stl`) in un robot; formato e nomi riconosciuti in
`docs/FUSION.md`. **Script per Fusion** apre la cartella `tools/fusion/ICARO Sim Export` e mostra i
quattro passi da fare in Fusion. Scelto il file, la finestra di revisione manda i suoi byte a
`POST /api/robot/fusion/analizza` (non scrive niente) e mostra la vista dall'alto con i contorni
colorati per ruolo, le parti riconosciute con il loro ruolo (una tendina per correggerlo), il
componente elettronico abbinato, gli avvisi, gli slot dei componenti (con i "nuovo" che l'import
crea in `componenti/`) e i campi che verranno scritti. **Alto** (automatico, Z, Y), **Davanti**
(0/90/180/270°) e ogni ruolo cambiato finiscono in `opzioni` e rifanno l'analisi. **Crea robot**
manda gli stessi byte a `POST /api/robot/fusion/importa` con il nome (come i nomi dei robot:
`^[a-z][a-z0-9_]{0,30}$`, non `standard`), poi ricarica l'elenco e apre il robot nuovo. Le due
route ricevono il file come corpo grezzo (`App.RAW_BODY`, massimo 64 MB). Test:
`test_app.py` (`test_fusion`).

**Valori impossibili**: `robots.limit_problems` legge gli intervalli dal PROTO stesso (le chiamate
`checked(...)` e `mmOf(...)`) e rifiuta un robot che Webots cambierebbe di nascosto (50 kg, ruota di
raggio 0). Un campo nuovo del PROTO passato da `checked` è controllato senza scrivere altro. Un
robot sbagliato già salvato si apre lo stesso, per correggerlo.

## Banco di progetto

La card **Come andrà** del Costruttore (`scripts/design.py`, solo libreria standard) calcola dalla
configurazione, senza Webots e anche prima di salvare: velocità in ogni direzione, rotazione,
accelerazione, primo metro, frenata, corrente e tensione allo spunto, corrente media che la batteria
regge per un tempo, spazio per fermarsi sulla linea, zone cieche dell'anello IR; più gli avvisi in
parole e il confronto con un robot salvato. Usa gli stessi modelli dell'HAL (motore, batteria,
attrito delle ruote): se ne cambi uno, cambia anche `design.py`.

- API: `POST /api/robot/progetto` `{config, confronta}` → `{righe, robot, confronto}`. Da terminale:
  `python3 scripts/design.py standard tre_ruote`.
- Una riga nuova va in `ROWS`, un avviso in `_warnings`.
- Verifica: `tests/unit/test_design.py` confronta velocità e frenata con quelle misurate in Webots
  (`test_drive`, `test_electrics`): entro il 5%.
- Non sa quello che dipende dal gioco: urti, palla, sketch. È un modello: vale quanto i numeri che
  riceve, e il valore vero esce dal robot (`docs/TARATURA.md`).

## Distinta dei pezzi

La card **Distinta dei pezzi** del Costruttore scrive `pezzi` nel file del robot (metri e kg; x
avanti, y a sinistra, z da terra, del centro del pezzo):

```json
{"pezzi": [
  {"nome": "Motore", "massa": 0.082, "x": 0.05, "z": 0.025, "ruote": true, "dimensioni": [0.06, 0.028, 0.028]},
  {"nome": "Batteria", "massa": 0.12, "z": 0.06, "quantita": 1, "costo": 15, "link": "https://..."}
]}
```

- `ruote`: uno per ogni ruota, a distanza `x` dal centro lungo il suo asse. Solo `nome` e `massa` sono
  obbligatori. Controlli in `parts.check`.
- `robots.expand` trasforma la distinta in campi, come fa con i componenti: partite, banco di progetto
  e campo di prova la usano senza sapere che c'è. I campi che calcola (`parts.FIELDS`) non si
  possono scrivere anche a mano: sarebbero due verità.
- Un componente può avere `massa` (kg) e `costo` (€) accanto a `nome`: "+ Componenti scelti" li copia
  nella distinta.
- L'app chiede i totali a `POST /api/componenti/campi` (`config` → `distinta`): i conti stanno solo in
  Python. "Scarica CSV" è la lista della spesa (separatore `;`, si apre con Excel in italiano).

## Componenti elettronici

Il costruttore del robot (scheda Robot dell'app, riquadro **Componenti elettronici**) usa
componenti con i numeri del loro datasheet: un file JSON per componente in `componenti/<id>.json`
(id: lettere minuscole, cifre e `_`). Si creano dall'app ("+ Nuovo componente", sotto), si
scrivono a mano o si importano ("Importa…"); committali per condividerli con il team. Codice: `scripts/components.py` (solo
libreria standard, errori in italiano); controllo di tutti i file:
`python3 scripts/components.py --check`.

```json
{
  "formato": 1,
  "tipo": "solenoide",
  "nome": "Solenoide 12 V del kicker",
  "produttore": "...", "codice": "...", "datasheet": "https://...", "note": "...",
  "parametri": {"forza": 95, "corsa": 0.03, "massa_pistone": 0.1, "impulso": 0.02,
                "molla_ritorno": 2, "ricarica": 2}
}
```

Unità SI come nel PROTO. Tipi e parametri (elenco completo in `PARAMS` di `components.py`):

| Tipo | Parametri | Diventano |
|---|---|---|
| `microcontrollore` | `pin_digitali` (max 64), `pin_analogici` (pin di A0, A1...), `pin_pwm`, `i2c` (`[{"wire":0,"sda":18,"scl":19}]`), `risoluzione_adc`, `risoluzione_pwm`, `media_adc`, `vref`, `seriali`, `eeprom`, `f_cpu`, `led_builtin`, `macro`, `fqbn`, `platformio`, `tempi` | una scheda del core simulato |
| `solenoide` | `forza`, `corsa`, `massa_pistone`, `impulso`, `molla_ritorno`, `ricarica` | `kicker*` |
| `motore` | `coppia_stallo`, `velocita_vuoto` (rad/s alla ruota: rpm × 0,1047), `tensione_nominale`, `corrente_stallo`, `attrito`, `inerzia_rotore`, `impulsi_giro`, `tolleranza` (relativa) | `motor*`, `encoderCountsPerTurn` (o `dribbler*`) |
| `driver_motori` | `interfaccia` (`pwm_dir` o `in1_in2`), `corrente_max` | `motorMaxTorque` = coppia di stallo × corrente_max / corrente_stallo; controllo dei collegamenti |
| `multiplexer` | `canali` (8 o 16) | controllo dei collegamenti (s0-s2 o s0-s3) |
| `sensore_ir` | `portata` (m), `morbidezza` (ottave), `rumore` (µs) | `irRange`, `irSoftness`, `irNoise` |
| `sensore_linea` | `portata` (m), `rumore` (relativo) | `lineSensorRange`, `lineSensorNoise` |
| `ultrasuoni` | `apertura` (rad), `portata` (m), `rumore` (relativo) | `ultrasonicAperture`, `ultrasonicMaxRange`, `ultrasonicNoise` |
| `imu` | `rumore_direzione` (°), `deriva` (°/min), `rumore_giroscopio` (°/s) | `imuHeadingNoise`, `imuDrift`, `gyroNoise` |
| `batteria` | `tensione` (V), `calo` (V/min), `resistenza` (Ω), `capacita` (Ah), `tensione_scarica` (V) | `batteryVoltage`, `batteryDropPerMinute`, `batteryResistance`, `batteryCapacity`, `batteryEmptyVoltage` |
| `ruota` | `raggio`, `larghezza` (m), `massa` (kg) | `wheelRadius`, `wheelWidth`, `wheelMass` |

Gli ultimi sei usano le unità dei campi del PROTO (per l'IMU gradi, non radianti).

**Nel robot**: `robots/<nome>.json` sceglie un componente per slot,
`{"componenti": {"microcontrollore": "nano", "kicker": "mio_solenoide", "motori": "...",
"driver_motori": "drv8833", "dribbler": "...", "multiplexer": "cd74hc4067", "sensori_ir": "...",
"sensori_linea": "...", "ultrasuoni": "...", "imu": "...", "batteria": "...", "ruote": "..."}}`.
Nel Costruttore gli slot sono in tre gruppi (Scheda ed elettronica, Movimento e tiro, Sensori:
`SLOT_GROUPS` di `app.js`; uno slot nuovo di `SLOTS` che non è in un gruppo finisce nell'ultimo).
`robots.set_fields` li espande nei campi del PROTO quando scrive un mondo; un campo scritto a mano
nella configurazione vince sul componente. Un parametro che il componente non dà resta al default
del PROTO. I collegamenti (`wiring`) si controllano sulla scheda del microcontrollore scelto (senza:
Teensy 4.1), con gli ingressi del driver e i canali del multiplexer.

**Microcontrollori**: `components.py --header` scrive `libraries/arduino_sim/boards_custom.h`
(generato, ignorato da git), che `core_macros.h` include e `boards.h` usa al posto delle sue
tabelle quando si compila con `-DARDUINO_SIM_BOARD_<ID>` (id in maiuscolo). Lo scrivono da soli
`sketch.mk` (se `BOARD` non è un Teensy), `make unit`, l'import dall'app e lo script PlatformIO.
`scripts/boards.py` elenca i microcontrollori insieme ai Teensy: uno sketch li sceglie con
`default_fqbn` (es. `arduino:avr:nano`, dal campo `fqbn`) o con la board PlatformIO (campo
`platformio`, es. `nanoatmega328`). Senza `tempi` (ns di ogni chiamata, come `CpuCosts` di
`boards.h`) le chiamate non costano tempo e `loop()` gira una volta per passo, come il core
generico; con `tempi` la scheda è "vera". Il core è quello Arduino del simulatore: le API proprie
di un'altra famiglia (es. `ledcWrite` dell'ESP32) non ci sono, e una macro come `__AVR__` in
`macro` può far prendere a una libreria strade che qui non compilano.

**Editor dei componenti** (Costruttore, "+ Nuovo componente", o un clic su un componente della
libreria; ✎ accanto allo slot, "+ nuovo …" sotto uno slot vuoto, ⧉ duplica). Il modulo si
costruisce da `GET /api/componenti`: per ogni parametro `params[tipo]` dà etichetta, unità,
obbligatorio e `input` (il tipo di campo: `number`, `int`, `choice`, `pins`, `i2c`, `names`,
`text`, `costs`, da `components.input_of`, cioè l'attributo `ui` dei controlli di `PARAMS`);
`fields[tipo]` dice quali campi del robot cambia ogni parametro con il valore del robot standard
(`components.used_fields`); `boards` i pin delle schede del simulatore, per partire da quelli;
`used_by` i robot che usano ogni componente (uno usato non si elimina: `components_delete`
risponde con i loro nomi). A ogni tasto la pagina manda il modulo a `POST
/api/componenti/controlla` (`{id, component}`, risponde sempre 200 con `ok`, `error`, `exists`:
l'errore compare sotto il suo parametro) e "Salva" a `POST /api/componenti/salva` (`replace` per
sovrascrivere; un microcontrollore riscrive `boards_custom.h`). "Parti da" riempie i parametri
con i valori del robot standard, con i pin di Teensy 4.1/4.0 o con un altro componente dello stesso
tipo. "Scarica JSON" salva il file per un compagno. Uno slot che ha chiesto il componente lo
sceglie appena salvato. Gli errori di un JSON importato sono in italiano con riga e colonna.

Esempi in `componenti/`: `nano` (Arduino Nano), `drv8833`, `cd74hc4067`, `cd74hc4051`, `cmps12`,
`hmc5883l`, `ina219`, `mpu6050`.
I componenti riusano i modelli fisici del simulatore; un modello nuovo è un tipo nuovo in `PARAMS` e `SLOTS` più il suo modello in `libraries/sim_models`.
Test: `tests/unit/test_components.py` (anche: ogni campo di `SLOTS` è un `SFFloat` del PROTO),
`test_app.py` (`test_components`: import, modulo, salvataggio, eliminazione di uno usato).

### Dispositivi nuovi (fase 39)
**Un sensore I2C dal datasheet, senza scrivere C++**: componente di tipo `dispositivo_i2c`. Ogni voce di
`registri` ha `registro` ("0x02") e una `grandezza` misurata dal simulatore oppure un `valore` fisso
(`scrivibile: true` se lo sketch lo può cambiare), poi `formato` (`u16be` = 16 bit senza segno, prima il
byte alto), `scala`, `zero`, `sposta` (bit a sinistra), `numero` per le grandezze che sono tante (`ir`, `linea`,
`distanza`, `encoder`). Nel registro finisce `misura × scala + zero`, arrotondato e tenuto nel formato.
`byte_per_registro: 2` per i chip a registri di 16 bit (INA219), `autoincremento_bit7` per quelli ST,
`periodo` e `avvio` in secondi. Un registro che non c'è risponde 0. Si mette sul robot con la riga
`sensor = <componente> i2c=0x..`, che "+ Dispositivo…" del Costruttore scrive da sola.

Dal file al robot: `robots.set_fields` trova le righe `sensor` e scrive il campo PROTO `i2cDevices`
(`components.device_lines`, una riga di testo per chip; mai a mano, `robots.GENERATED`), che
`libraries/sim_models/i2c_table.h` legge. Le grandezze stanno in due elenchi uguali: `components.QUANTITIES`
(con le etichette) e `i2cQuantities()`; il valore lo dà `WiredRobot::quantity()`. Un test li confronta.

**Display e LED**: `sim_models/ssd1306.h` capisce i comandi del datasheet, quindi vanno le librerie
vere (Adafruit_SSD1306 con GFX provata nella CI). È buio finché non si accende la pompa di carica
(0x8D 0x14) e, senza i comandi 0xA1 0xC8, l'immagine è capovolta, come sui moduli veri. Per le strisce c'è
`libraries/arduino_sim/Adafruit_NeoPixel.h`, scritta per ICARO con la stessa interfaccia: quella vera usa i
registri del chip. `show()` tiene ferme le interruzioni 30 µs per LED, come sul robot. `[env:sim]` di
PlatformIO ignora quella vera (`lib_ignore`).

**Comandi**: `POST /api/campo/comando` (`{robot, kind: switch|push|pot, n, value}`) riscrive
`logs/campo/comandi_<robot>.txt`, che il programma rilegge ogni 50 ms (`ICARO_CONTROLS`,
`halSimControl`); in partita, senza quel file, valgono le posizioni dei collegamenti (`on`, `value=`).
Il pannello dell'app viene dalla chiave `panel` del file dal vivo (`WiredRobot::panelJson`): anche
gli indirizzi I2C a cui lo sketch parla e nessuno risponde.

**Robot del Campo di prova**: `modello` di `POST /api/campo/start`, ricordato in `logs/campo/robot.txt`
(vale anche per il campo aperto da un Upload). Con un robot diverso dallo standard il mondo è una copia
temporanea di `campo_prova.wbt`, tolta quando il campo si spegne.

`boards.wiring_warnings` avvisa (senza bloccare) se un potenziometro è su un pin senza ADC o il PWM di un
motore su uno che non lo fa. Test: `test_pins.cpp` (`testI2cTable`, `testPanel`), `I2cDeviceTest` di
`test_components.py`, `test_controls` e `test_robot_of_the_field` di `test_flash_app.py`, mondo `test_devices`.

## Robot da Fusion

Guida per il team e formato del file: `docs/FUSION.md`. Pezzi:

- `tools/fusion/ICARO Sim Export/` — script Python che gira **dentro Fusion** (API `adsk`): per ogni
  corpo visibile una mesh (`TriangleMeshCalculator`, cm → m), percorso delle occorrenze, Codice
  parte e Descrizione dei componenti, colore, massa e baricentro; scrive `<nome>.icaro.zip`.
  Le funzioni senza `adsk` sono provate da `tests/unit/test_fusion_export.py`; l'API usata è
  elencata in testa al file con le pagine della documentazione Autodesk. Non è mai stato
  provato in Fusion dalla CI: dopo una modifica va lanciato a mano su un progetto vero.
- `scripts/fusion_import.py` — `read_export` (zip, `.obj`, `.stl`), `analyze` (gruppi e ruoli,
  asse in alto dedotto dalle ruote, davanti dal kicker, campi, slot, componenti nuovi dalle righe
  `icaro ...`, collegamenti adattati) e `import_robot` (scrive `robots/<nome>.json`,
  `robots/<nome>/mesh_<k>.obj` una per colore, e i componenti nuovi in `componenti/`).
- `protos/IcaroRobot.proto` — `bodyMeshes` (al massimo 32 file `.obj`/`.stl`, percorsi
  `../robots/<nome>/...` validi sia da `worlds/` sia da `protos/`) e `bodyMeshColors` disegnano la
  forma al posto del prisma; `centerOfMassX`/`Y` spostano il baricentro. Il bounding object resta
  il prisma. `robots.py` controlla i percorsi (`mesh_problems`) e cancellando un robot toglie le sue
  mesh.
- App: `POST /api/robot/fusion/analizza` e `/importa` (corpo: i byte del file), `/cartella`.

Test: `tests/unit/test_fusion_import.py` (un robot sintetico Z in alto e Y in alto, ruoli,
elettronica, file sbagliati), mondo `test_fusion_robot` (il robot di esempio
`robots/esempio_fusion` sta fermo e dritto sulle ruote con la sua forma).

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
- La finestra (fase 27b, `app/app_window.py`): all'avvio l'app apre la pagina con un browser
  basato su Chromium già presente, in modalità app (`--app=URL`: niente schede né barra degli
  indirizzi) e con un profilo tutto suo in `build/app-window` (`--user-data-dir`), che tiene
  la finestra separata dal browser di tutti i giorni e ne ricorda grandezza e posizione
  (`--window-size` solo la prima volta). Cerca Microsoft Edge su Windows (Program Files,
  `%LOCALAPPDATA%`, poi la chiave del registro `App Paths`; poi Chrome), Chrome, Edge, Brave o
  Chromium in `/Applications` o `~/Applications` su macOS, i comandi `google-chrome`,
  `chromium`, `microsoft-edge`… nel `PATH` su Linux. Se non ne trova o non parte, apre il
  browser predefinito come prima. `--browser` apre sempre il browser predefinito, `--no-browser`
  nessuno dei due; `--selftest` (e quindi la CI) non apre niente. Il pulsante Esci chiude il
  server come sempre; la finestra resta aperta con "ICARO Sim è chiuso" e si chiude a mano.
  Test in `tests/unit/test_app_window.py` (percorsi, `PATH` e registro finti).
- `app/ui/`: la pagina (HTML, CSS e JavaScript semplice, grafici in SVG). Niente librerie
  esterne né internet: funziona anche offline in gara.
- Vista 3D nella pagina (fase 27a): Partita e Campo di prova mostrano la scena che Webots manda
  in streaming (`match.py --stream`) con il client web di Webots (`<webots-view>`, WebGL). La
  porta arriva alla pagina in `GET /api/match/live` e `GET /api/campo` (`stream`); la pagina
  si collega a `ws://127.0.0.1:<porta>` in broadcast (comanda l'app, non il client) e, appena
  la scena è caricata, rimanda `real-time` (il client mette Webots in pausa mentre carica).
  Il client non è nell'installazione di Webots (solo `resources/web/streaming_viewer`, che lo
  prende da `cyberbotics.com/wwi/R2027a/`): `app/webview.py` lo serve a `/wwi/` con gli
  indirizzi riscritti, da `resources/web/wwi` di Webots se un nostro Webots lo porta, se no
  dalla copia `build/wwi/R2027a/` (circa 4 MB). La copia si riempie da sola: all'avvio
  dell'app se manca, e file per file quando la pagina li chiede; `python3 app/webview.py
  fetch` la scarica tutta (per un computer che in gara resta offline). Senza internet e senza
  copia la pagina lo dice e resta "Finestra di Webots". Il client usa id globali (`view3d`,
  `canvas`, `progress`...): la pagina non li usa (`tests/unit/test_webview.py`) e ha una sola
  vista 3D, che passa da una scheda all'altra.
- Un lavoro alla volta (compilazione, partita, prova) in un thread; la pagina chiede lo stato
  ogni mezzo secondo. Il pulsante Ferma chiude Webots.
- `tests/unit/test_app_fuzz.py` manda richieste sbagliate a ogni route: la risposta deve essere un
  messaggio (`UserError`, `ValueError`), mai un errore interno. Le route nuove ci entrano da sole.
- Una route nuova va in `App.ROUTES`; `tests/unit/test_app.py` controlla che ogni chiamata di
  `app.js` esista nel server e che ogni `$("id")` di `app.js` esista in `index.html`.
- Aspetto (fase 21): i colori sono variabili CSS in cima a `style.css`, per il tema chiaro e
  per quello scuro. Il tema segue il sistema; il pulsante in alto lo fissa (automatico, chiaro,
  scuro) e la scelta resta nel browser (`localStorage`, chiave `icaro.theme`, letta da uno
  script in testa a `index.html` per non far lampeggiare la pagina). Su un telefono (sotto
  600 px) la pagina non scorre di lato: le tabelle larghe stanno in `.table-wrap`.
- Sistema visivo (fase 31): in cima a `style.css` i token (colori dei due temi, scala dei
  caratteri `--fs-*`, spazi `--sp-*`, raggi, ombre, `--ring` per il fuoco, durate); le regole
  nuove usano quelli, non numeri sparsi. Componenti comuni: `.btn` con `.primary`, `.ghost`,
  `.danger` e le misure `.small`/`.large`, `.card-head` (titolo e `.card-actions`), `.badge`,
  `.empty`, `.seg`. Ogni sezione comincia con `.page-head` (titolo come nella barra, una riga
  sullo scopo, i pulsanti principali in `.page-actions`). Le spiegazioni lunghe vanno in
  `<details class="help"><summary>Come funziona</summary>…</details>`, chiuse all'inizio.
  Attenzione: `--header-h` lo scrive `app.js` misurando l'intestazione, non usarlo per darle
  un'altezza (si allungherebbe all'infinito); per quello c'è `--bar-h`.
- Navigazione per progetto (fase 28b): le sezioni stanno in una barra a sinistra (`nav#tabs`,
  gli stessi pulsanti `data-tab` di prima, quindi `showTab()` non cambia), divise in
  Inizio, Sviluppo (Codice, Campo di prova), Robot (Costruttore, Camera), Gara (Partita, Palestra) e Analisi
  (Telemetria, Taratura). Il pulsante in fondo la riduce alle sole icone (chiave
  `nav-collapsed`); sotto 600 px diventa una barra orizzontale in alto. In cima alla barra il
  blocco Progetto: uno sketch (`#project-select`, chiave `project`) e una configurazione del
  robot (`#project-robot`, chiave `project-robot`); sceglierli li mette in tutte le tendine
  degli sketch (Partita, Camera) e dei robot (`.robot-select`), che poi restano libere. Il
  progetto scelto si legge in alto, accanto al nome dell'app. Scorciatoie (oggetti `nav`,
  `project` e `palette` in `app.js`): Ctrl+K (⌘K sul Mac) apre la palette dei comandi
  (sezioni, Compila tutto, tema, progetti e robot; frecce, Invio, Esc), Alt+1…9 (fuori dai campi di
  testo) porta alle sezioni nell'ordine della barra. Non toccano i tasti del replay, che
  ignorano Ctrl, ⌘ e Alt.
- Interfaccia nuova (fase 50). Regole da tenere quando si aggiunge qualcosa:
  - **Colori**: la cornice (`header`, `.sidebar`) è verde campo nei due temi e ridefinisce lì i token;
    il giallo e il blu dicono solo le squadre; `--accent` (verde) è per link, fuoco e cose scelte;
    `--select` per i segmenti e le spunte; `--part` per i disegni meccanici. I colori scuri sono
    scritti due volte (sistema scuro, tema fissato) e devono restare uguali.
  - **Un solo pulsante arancione per sezione** (`.btn.primary`): la cosa da fare lì. Gli altri
    pulsanti importanti sono `.btn.strong`. Lo controlla `PageTest.test_sections`; i contrasti li
    controlla `PageTest.test_text_can_be_read` (almeno 4,5 a 1).
  - La pallina `#nav-ball` rotola alla sezione aperta (`nav.ball()`, chiamata da `showTab`).
  - Il campo 2D è `makePitch(id dell'svg, id della nota, panchina)`: `pitch` in Partita, `home.pitch`
    in Inizio (senza la striscia "fuori gioco"). Il robot dall'alto è `robotTab.drawTopOf(svg, val)`.
- Annulla e Ripeti del Costruttore (`robotTab.history`): ogni modifica a `robotTab.edit` deve finire in
  `markDirty()`, che tiene lo stato di prima; quelle a meno di `UNDO_JOIN_MS` sono un passo solo. Si
  riparte da capo quando si apre o si salva un robot. In un campo di testo Ctrl+Z resta del browser.
- L'indice dei passi del Costruttore (`#rb-steps`) si costruisce dalle schede con un `.rb-step`: una
  scheda nuova con il suo numero ci compare da sola.
- "Accendi e carica": `POST /api/campo/carica` con `accendi` (le scelte di `/api/campo/start`) accende
  il campo se è spento, nello stesso lavoro; senza `accendi` a campo spento è un errore.
- **File del team**: si scrivono con `files.write_whole` (`scripts/files.py`), mai con `open(..., "w")`
  sul file buono; un `OSError` che arriva alla pagina passa da `files.problem`. Chi legge un file che
  può essere rovinato (tutti quelli che un utente o un'app uccisa possono toccare) controlla la forma e
  lo salta o alza `UserError`: aggiungi il formato nuovo a `tests/unit/test_broken_files.py`.
- Inizio (fase 50, oggetto `home`): la sezione che si apre per prima. Il progetto scelto, l'ultima
  partita con `poses.csv` rigiocata in continuo (ferma con "riduci movimento" del sistema e quando la
  sezione è nascosta), le cose da fare con il loro stato, il robot dall'alto con i numeri del banco
  di progetto (`POST /api/robot/progetto`).
- Partita (fase 50): da 1240 px in su `.match-stage` mette squadre e impostazioni a sinistra, con
  Gioca sempre visibile in fondo, e tabellone e campo a destra; sotto, tutto in colonna.
- Primi passi (fase 34, oggetto `welcome` di `app.js`): in cima a Inizio quattro passi con il
  loro stato letto da `GET /api/status` (Webots e compilatore, tutti gli sketch "pronto", almeno
  una partita giocata, uno sketch che non è un esempio `esempio_*`/`prova_*`) e il pulsante del
  passo dopo ("Gioca 1 minuto" sceglie 1 min e preme Gioca). "Nascondi" lo toglie (chiave
  `welcome-hidden`) e con i quattro passi fatti sparisce da solo; la palette (Ctrl+K) ha "Primi
  passi" per rivederlo (`welcome.open`).
- Secondo avvio: se l'app è già aperta sullo stesso progetto (file di contatto
  `~/.icaro-sim/app.json` con la stessa cartella e il server che risponde), il lanciatore riapre la
  sua finestra invece di avviare un secondo server su un'altra porta (`running_app`). `--new`
  avvia comunque un'altra app; `--port` e `--no-browser` saltano il controllo.
- Ogni campo del Costruttore ha il nome del campo come `aria-label` (lettori di schermo e
  ricerca dei campi del browser); i colori di una lista sono "nome 1", "nome 2", …
- Avvisi (`toast`): si chiudono con ×, uno uguale a uno già in vista lo sostituisce, al massimo
  quattro. Dopo "Esci" la pagina non chiama più il server (`APP_CLOSED`) e i timer si fermano.
- Pulsanti durante un lavoro: `setBusy` disabilita ogni `[data-act]`; uno disabilitato per un
  motivo suo (es. "Carica" a campo spento) porta `data-off="1"` e resta disabilitato alla fine.
- Campo di prova: le schede dei robot si rifanno solo se cambia qualcosa oltre alla posa (la posa
  si aggiorna al suo posto), così una tendina aperta non si chiude ogni secondo. "Riavvia",
  "Togli il programma" e "Rimetti a posto" stanno nel menu ⋯ (`<details class="menu">`, si
  chiude con un clic fuori).
- Il controllo del regolamento scrive i problemi in italiano (`rules_text` di `icaro_app.py`
  traduce le righe di `test_rules_robot`; una riga che non conosce resta com'è).
- Replay 2D da tastiera, nella scheda Partita e fuori dai campi di testo: spazio avvia o
  ferma, ← → un secondo (con ⇧ dieci), `,` `.` un passo, G il prossimo gol, Home e Fine
  l'inizio e la fine. Lo spazio su un pulsante preme il pulsante;
  Home e Fine vanno al replay solo con il fuoco nel replay.
- Campo di prova, flash e partite con i programmi caricati stanno in `app/flash_app.py`
  (classe `FieldMixin` e le sue `ROUTES`; `/api/flash/<robot>` riceve il programma come corpo
  della richiesta e la usa solo `icaro_upload.py`, `TOOL_ROUTES`). All'avvio l'app scrive il
  file di contatto `~/.icaro-sim/app.json` e lo toglie alla chiusura: lo leggono
  `icaro_upload.py` e la discovery dell'Arduino IDE (le porte ci sono finché l'app risponde).
- Le funzioni della camera omnidirezionale stanno in `app/omni_app.py` (classe `OmniMixin`, che
  `App` eredita, e le sue `ROUTES`): script, foto, soglie LAB e blob (con la stessa libreria
  immagine degli script), script su foto senza Webots, anteprima e camera in campo (lavori).
  Le foto stanno in `logs/omni_photos/`, le anteprime in `logs/omni_preview/`.
- Webots viene cercato da `match.find_webots()`: prima quello del pacchetto unico (`webots/`
  accanto al progetto), poi `WEBOTS_HOME`, poi le cartelle di default.
- Su macOS senza Command Line Tools lo stato del compilatore ha il pulsante "Installa i Command
  Line Tools" (`POST /api/compilatore/installa`, apre `xcode-select --install`); nel pacchetto
  le etichette in alto mostrano la sua versione (`pacchetto.json`).

## Il pacchetto unico

Uno zip per Mac e uno per Windows con Webots R2027a dentro, i controller già compilati e, per
Windows, Python embeddable: chi lo scarica non installa nient'altro (sul Mac i Command Line
Tools, che Apple non lascia ridistribuire: li chiede il lanciatore). Lo fa
`scripts/package.py`; il workflow `.github/workflows/package.yml` li fa tutti e due:

- **a mano**: GitHub → Actions → Package → Run workflow; gli zip sono negli artifact del giro
  (`ICARO-Sim-dev-<numero>-mac.zip` e `-windows.zip`);
- **una release dal sito**: Run workflow su `main` scrivendo la versione nel campo (ad esempio
  `v1.0`). Il job `version` controlla prima la forma (`v` e numeri), che si parta da `main` e
  che il tag non esista; se i due zip passano, il job `release` crea il tag sul commit provato
  e la release con i due zip, da linkare al team. Non serve un terminale;
- **con un tag** `v*` (ad esempio `git tag v1.0 && git push origin v1.0`): come sopra, dal
  commit del tag;
- **in una PR** che cambia come si fa o si apre il pacchetto (`scripts/package.py`,
  `scripts/match.py`, il workflow, i lanciatori, `Makefile`, `make.cmd`): provato prima del merge.

Ogni zip viene estratto in un'altra cartella e provato come lo usa il team: il lanciatore con
`--selftest`, senza altri Webots e, su Windows, con il PATH di un PC senza Python. Lo stesso
per gli installer, sotto.

### Gli installer

Dalla stessa cartella `dist/ICARO-Sim` il workflow fa anche gli installer (fase 25), che vanno
nella release accanto agli zip:

```sh
python3 scripts/package.py installer --system mac --folder dist/ICARO-Sim --version v1.0 --out dist
python scripts\package.py installer --system windows --folder dist\ICARO-Sim --version v1.0 --out dist
```

- **Windows**: `ICARO-Sim-<V>-windows-setup.exe`, fatto con Inno Setup 6 (`ISCC.exe`, già
  sull'immagine `windows-latest`; in locale da jrsoftware.org) dallo script
  `tools/windows/icaro_sim.iss`. Installa per l'utente, senza amministratore, in
  `%LOCALAPPDATA%\Programs\ICARO-Sim`: ICARO Sim scrive nella sua cartella (`build\`,
  `logs\`, `robots\`, sketch nuovi), che in Program Files non sarebbe scrivibile. Menu Start,
  icona sul desktop a scelta, disinstallazione da Impostazioni → App. L'`AppId` è sempre lo
  stesso: una versione nuova aggiorna la vecchia, cancella prima `webots\` e `python\` e
  lascia i file del team; la disinstallazione toglie i file installati, `build\`, `webots\` e `python\`.
- **Mac**: `ICARO-Sim-<V>-mac.dmg` con `ICARO Sim.app` e il collegamento ad Applicazioni.
  L'app ha il pacchetto in `Contents/Resources/ICARO-Sim` e come programma
  `tools/macos/icaro-sim`, che al primo avvio e a ogni versione nuova (confronta
  `pacchetto.json`) lo copia con `ditto --noqtn` in `~/Library/ICARO-Sim` e apre lì
  `ICARO Sim.command` nel Terminale. Perché una copia: dentro l'app la cartella può essere di
  sola lettura (app aperta dal dmg, o spostata da macOS in un posto nascosto, la "App
  Translocation") e un'app nuova trascinata sopra la vecchia cancellerebbe robot, log e
  sketch. Costa lo spazio del pacchetto due volte. `ICARO_SIM_HOME` cambia la cartella (il
  workflow la usa per provare in una cartella nuova).

Insidie:

- **Firma**: né l'`.exe` né l'app sono firmati. SmartScreen (Windows) e Gatekeeper (Mac)
  chiedono conferma al primo avvio; per toglierla servono un certificato di firma per Windows
  e un account Apple Developer (firma e notarizzazione). L'app per Mac non va firmata ad hoc:
  la cartella del pacchetto dentro cambierebbe la firma a ogni copia.
- **Niente spazi** nella cartella di installazione (`ICARO-Sim`, `~/Library/ICARO-Sim`): `make`
  e le ricette degli sketch non li reggono. Un nome utente Windows con spazi finisce comunque
  nel percorso (`C:\Users\Nome Cognome\...`): da provare su un PC così.
- **Percorsi lunghi** (Windows): il più lungo del pacchetto è circa 156 caratteri (dentro
  `webots\projects\samples`), più `C:\Users\<nome>\AppData\Local\Programs\`: resta sotto 259.
- **Prova nel workflow**: Windows installa in silenzio (`/VERYSILENT`) nella cartella
  predefinita, controlla menu Start e file, lancia `ICARO Sim.cmd --selftest` dalla cartella
  installata e disinstalla. Mac monta il dmg, copia l'app come il Finder, la marca come
  scaricata e lancia `Contents/MacOS/icaro-sim --selftest` (con argomenti il lanciatore gira
  lì, senza Terminale).

Da terminale, sul sistema del pacchetto e dopo `make build`:

```sh
python3 scripts/package.py fetch --system mac --dest dl     # Webots (e Python per Windows), SHA-256 controllato
python3 scripts/package.py build --system mac --webots webots/Webots.app --version v1.0 --out dist
python3 scripts/package.py list --system mac                # cosa entra
```

Su Windows `--webots "C:\Program Files\Webots" --python dl\python-3.12.10-embed-amd64.zip`.
Sul Mac `make build` usa `webots/Webots.app` se c'è (come nel workflow), altrimenti
`/Applications/Webots.app`.

Cosa c'è in `ICARO-Sim/`: i file del repository (`git ls-files`, senza `.github/` e senza `CLAUDE.md`, che sono per lo sviluppo), i controller
compilati, `webots/` (Webots.app sul Mac, la cartella di Webots su Windows), `python/` (Windows)
e `pacchetto.json` (versione, sistema, Webots, Python). I lanciatori, `make`, `make.cmd` e
`find_webots()` preferiscono Webots e Python del pacchetto quando ci sono.

Insidie:

- **Python embeddable** non guarda `PYTHONPATH` né la cartella dello script: legge solo il suo
  file `python312._pth`, che `package.py` riscrive con le cartelle di `PYTHON_PATHS` e l'API
  Python di Webots. Uno script Python in una cartella nuova va aggiunto lì:
  `tests/unit/test_package.py` fallisce finché manca, e anche se due moduli hanno lo stesso
  nome o uno nasconde la libreria standard.
- **Controller sul Mac**: `package.py` aggiunge a ognuno il percorso
  `@executable_path/../../webots/Webots.app` (rpath) per trovare Webots dentro il pacchetto e
  lo firma di nuovo (`codesign --sign -`), perché `install_name_tool` toglie la firma. Per
  avere spazio per quel percorso in più il `Makefile` linka i controller con
  `-Wl,-headerpad_max_install_names` (`LFLAGS`, solo sul Mac); con programmi linkati prima
  serve `make clean` e poi `make build`, altrimenti `install_name_tool` dice "larger updated
  load commands do not fit".
- **Quarantena** (Mac): uno zip dal browser marca ogni file come scaricato e macOS fermerebbe
  Webots e i controller. Il lanciatore la toglie al primo avvio (`xattr -r -d
  com.apple.quarantine`); Webots.app viene copiato e compresso con `ditto`, che tiene firma e
  collegamenti simbolici.
- **Prima partita più lenta**: il pacchetto ha i programmi dei controller ma non gli oggetti
  di `build/` (i loro file `.d` hanno i percorsi del computer che l'ha fatto), così il primo
  `make` di uno sketch lo ricompila con il compilatore di chi lo usa; dalla volta dopo no.
- **Percorsi lunghi** (Windows): "Estrai tutto" di Esplora file si ferma a 259 caratteri,
  cartella di destinazione compresa. `package.py build` stampa il percorso più lungo del
  pacchetto.
- **Webots e macOS 15.8 / 26.7** (anche fuori dal pacchetto): prima di ascoltare sulla sua
  porta Webots prova a collegarsi a `localhost` lì e, se ci riesce, la crede occupata. Il Qt
  6.5.3 di Webots R2027a lo scopre chiamando `connect()` una seconda volta: fino a macOS 15.7
  una connessione rifiutata rispondeva EINVAL, da 15.8 e 26.7 risponde EISCONN (con
  ECONNREFUSED ancora in `SO_ERROR`). Così Webots trova occupate tutte le porte da 1234 a 1244
  e si chiude ("failed to open TCP server"). Sui runner di GitHub non parte con macOS 15.8.2 e
  26.7.2, parte con 15.7.9; Ruby ha corretto lo stesso problema (bug #22223). `scripts/match.py` compila
  al primo uso `tools/macos/connect_fix.c` in `build/macos/libicaro_connect_fix.dylib` (Command
  Line Tools) e ogni comando di Webots (`webots_command`, `run_worlds.py`) parte con
  `/usr/bin/env DYLD_INSERT_LIBRARIES=<libreria>`: `connect()` restituisce l'errore vero di
  `SO_ERROR` quando dice EISCONN per una connessione che non c'è. Funziona perché Webots è
  firmato ad hoc, senza hardened runtime; passa da `env` perché macOS toglie le variabili
  `DYLD_*` ai programmi protetti come la shell. Appena caricata, la libreria si toglie
  dall'ambiente: i programmi che Webots lancia non la ricevono (i controller, e
  `bash -c "otool -l ..."` che Webots esegue su ogni controller: `otool` è arm64e e con una
  libreria che non lo è si fermerebbe subito). Webots aperto a mano resta senza correzione.
  La libreria si compila con `DEVELOPER_DIR` sui Command Line Tools, come il `Makefile`: con un
  Xcode più vecchio dei Command Line Tools (visto su macOS 27) il suo linker si ferma con "tapi
  error: unknown architecture", la libreria non nasce e Webots si chiude.
- **Webots ridotto a icona sul Mac** (anche fuori dal pacchetto): avviato con `--minimize`
  (partite veloci, serie, `make test`) e senza una finestra salvata, Webots R2027a non la
  mostra mai, non inizializza OpenGL e non carica il mondo: resta lì senza scrivere nulla. Capita
  a ogni avvio con un Webots appena installato, come quello del pacchetto (visto sui runner
  con macOS 15.7 e 15.8, con e senza la correzione di `connect()`). Con `MainWindow/maximized`
  vero il costruttore della finestra la mostra prima (`restorePreferredGeometry`), poi Webots
  la riduce a icona: `scripts/webots_prefs.py` lo imposta prima di ogni avvio ridotto a icona
  sul Mac (`prepare(..., minimized=True)`, da `webots_command` e `run_worlds.py`). Webots
  aperto a mano si apre quindi a tutto schermo.
- **DLL del C++** (Windows): un programma caricato sul campo di prova parte con il `PATH`
  che gli dà `scripts/flash.py`, uguale a quello di `webots-controller`: `lib\controller`,
  `msys64\ucrt64\bin` e `msys64\ucrt64\bin\cpp` (dove stanno `libstdc++-6.dll` e le altre).
  Su un PC senza un altro g++ nel `PATH`, senza l'ultima esce subito con il codice
  3221225781 (0xC0000135, DLL non trovata): lo ha trovato il primo giro del workflow.

## Senza installare Webots: analisi (dicembre 2026)

Domanda del team: far girare il simulatore senza Webots, con installer per Windows e macOS.

Quanto dipende da Webots oggi (misurato su `main`, `de9295d`):

- **fisica**: robot, ruote omni con attrito asimmetrico (`RCJWorldInfo.proto`), calciatore
  (`LinearMotor`), dribbler, palla, pareti e porte sono corpi e contatti ODE di Webots;
  passo di 4 ms (`basicTimeStep`);
- **sensori**: anello IR (`Receiver` infrarosso), sensori di linea e ultrasuoni
  (`DistanceSensor` sulla texture del campo), IMU, encoder; i modelli del robot vero
  (`libraries/sim_models/`, circa 3200 righe) sono già indipendenti, li alimenta solo
  `libraries/icaro_hal/hal_webots.cpp` (629 righe);
- **camera omnidirezionale**: un cubo di `Camera` di Webots disegna la scena con OpenGL
  intorno allo specchio (`docs/CAMERA_OMNI.md`): serve un motore di rendering vero;
- **arbitro**: `controllers/referee/` usa il `Supervisor` (pose, gol, rimesse);
- **mondi e robot**: 6 PROTO (`IcaroRobot.proto` da solo 60 KB di geometria generata),
  31 mondi, 30 dei quali sono test; la vista "Guarda in 3D" è la finestra di Webots;
- **compilatore**: su Windows sketch e controller si compilano con il `g++` (MinGW) che
  arriva con Webots; sul Mac servono i Command Line Tools in ogni caso.

Sketch, `icaro_hal.h`, `arduino_sim`, modelli dei sensori, app e regole dell'arbitro
(`rcj_rules.py`) non dipendono da Webots.

Il pacchetto unico (sopra) già contiene Webots: chi lo scarica non installa Webots e non
deve conoscerlo. Strade valutate:

1. **Webots dentro, installer veri** (consigliata): dal pacchetto attuale un `.exe` per
   Windows (Inno Setup, menu Start, disinstallazione) e un `.dmg` per il Mac
   (`ICARO Sim.app` da trascinare in Applicazioni), fatti dal workflow Package e messi nella
   release. Costo: giorni. Restano gli avvisi di SmartScreen e Gatekeeper finché non si
   firmano (certificato Windows, account Apple Developer).
2. **Motore proprio**: fisica 2,5D, sensori, renderer per la camera omni e vista 3D nel
   browser da scrivere, 30 test e la taratura da rifare, MinGW da distribuire a parte su
   Windows. Costo: mesi; rischio alto di perdere fedeltà rispetto a quella già tarata.
3. **Ibrido**: motore proprio leggero solo per serie di partite veloci senza camera, Webots
   per il resto. Non toglie Webots dal pacchetto.

Seconda proposta del team: partire dal sorgente di Webots R2027a (tag `R2027a`, 3 dicembre
2026, Apache 2.0), togliere il superfluo e integrarlo, con una versione desktop e una web.
Misure sul tag: `src/ode` 89.000 righe e `src/wren` 18.000 righe senza Qt (Wren ha già il ramo
emscripten per il browser); `src/webots/nodes` 68.000 righe, 90 file su 268 con Qt; interfaccia
(`gui`, `scene_tree`, `editor`, `vrml`) tutta su Qt. Proposta: tenere ODE (con l'attrito
asimmetrico di Cyberbotics) e Wren e scrivere sopra un motore ICARO piccolo, nativo e in
WebAssembly; un `hal_engine.cpp` al posto di `hal_webots.cpp`, sketch invariati. Fasi: A
installer con il pacchetto di oggi, B fisica, C sensori, D arbitro, E grafica e camera omni,
F app desktop, G web, H Webots fuori dal pacchetto quando tutti i test passano. In attesa della
scelta del team.

## Il Webots di ICARO

Dalla fase 26 il progetto usa Webots **R2027a** (prima R2025a): stessi mondi e PROTO, cambiano
la riga `#VRML_SIM R2027a utf8`, l'immagine Docker della CI (`cyberbotics/webots:R2027a-ubuntu26.04`),
gli installer scaricati (SHA-256 in `scripts/package.py` e in `.github/workflows/ci.yml`) e, su
Windows, la cartella di Webots: `msys64\ucrt64\bin` invece di `msys64\mingw64\bin` (Webots
R2027a si compila con MSYS2 UCRT64). Le preferenze di Webots stanno sotto `Webots-R2027a`.

Webots compilato da noi: il workflow `.github/workflows/webots.yml` prende il sorgente di Webots
(github.com/cyberbotics/webots, tag `R2027a`, licenza Apache 2.0), toglie quello che ICARO non
usa con `python3 scripts/webots_fork.py strip <sorgente>` e lo compila per Mac e Windows con gli
stessi passi dei workflow di Webots (`make distrib`); il risultato è un artifact (il `.dmg` e
il setup `.exe` di Webots). Oggi `strip` toglie tutte le cartelle di `projects/` tranne
`default/` (robot, esempi, oggetti, veicoli, persone: circa 7.900 file) e le righe che le
nominano nelle liste di `scripts/packaging`: i nostri mondi non usano nessun PROTO di Webots
(`tests/unit/test_webots_fork.py` lo controlla). Si compila tutto solo prima di una release
(scelta del team): le prove di tutti i giorni usano Webots R2027a ufficiale, che è lo stesso
codice. Prossimi pezzi da togliere, uno alla volta e con una compilazione di prova: le API Java
e MATLAB, ROS, la documentazione.

**Nella release.** Il workflow Package chiama `Webots ICARO` (`workflow_call`, circa 20 minuti)
quando fa una release (tag `v*` o a mano con la versione) e quando lo si lancia a mano con
`webots: icaro`; scarica gli artifact `webots-icaro-mac` (`.dmg`) e `webots-icaro-windows`
(setup `.exe`) e li usa al posto del Webots ufficiale (`package.py fetch --no-webots` scarica
solo Python embeddable). Nelle prove delle pull request resta il Webots ufficiale R2027a, con
SHA-256 controllato, che è più veloce. In entrambi i casi `python3 app/webview.py fetch` mette il
visore della vista 3D in `build/wwi` e `package.py` lo copia nel pacchetto: la vista 3D
dell'app funziona anche senza internet. La release prende solo gli artifact `ICARO-Sim-*`, non
gli installer di Webots.

## Texture

Sono generate da script con la sola libreria standard, e `make unit` controlla che i PNG nel
repository siano quelli che gli script scrivono:
- campo e cunei: dopo aver cambiato misure o colori in `scripts/gen_field_texture.py`, lancia
  `python3 scripts/gen_field_texture.py` e committa i PNG;
- numeri dei robot e parquet della sala: `scripts/gen_textures.py`, poi
  `python3 scripts/gen_textures.py` e commit dei PNG (`tests/unit/test_scene_looks.py`).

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
sketches/      codice del robot, progetti PlatformIO (platformio.ini, src/, include/, lib/) uguali a quelli
               che vanno sul microcontrollore
librerie/      librerie Arduino degli sketch, una cartella per libreria (come in Arduino IDE)
openmv/        script della camera omnidirezionale (main.py della OpenMV)
robots/        configurazioni del robot salvate dall'app
componenti/    componenti elettronici (microcontrollori, solenoidi, motori, driver, multiplexer)
scripts/       partite, sketch, robot, taratura, generatori, runner dei test
tools/         upload sul robot simulato (icaro_upload.py), PlatformIO (platformio/),
               Arduino IDE (arduino/: piattaforma icaro:sim, discovery, monitor)
docs/          specifica, roadmap, regolamento ufficiale
tests/unit/    test senza Webots (make unit)
tests/adafruit/ sketch di prova con le librerie Adafruit vere (solo nella CI, job adafruit)
tests/platformio/ tests/arduino/  prove con PlatformIO e Arduino CLI veri (solo nella CI)
logs/          partite, telemetria, prove (ignorata da git)
```
