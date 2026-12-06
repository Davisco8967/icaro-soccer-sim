# Teensy virtuale — progetto e stato del lavoro

> Fasi 12-15 della [ROADMAP](ROADMAP.md). Questo file dice cosa ha chiesto il team, come è
> fatto il Teensy virtuale, cosa è finito e cosa manca, passo per passo: chi riprende il
> lavoro a metà (persona o Claude) parte da §7.

## 1. Cosa ha chiesto il team

Il team programma il robot vero (un **Teensy 4.x**; in futuro forse altre schede) dall'Arduino
IDE e, adesso, da **VS Code con PlatformIO**. Il codice legge i sensori con **pin diretti e
librerie**: `pulseIn`/`digitalRead` per i TSSP, `analogRead` (anche con multiplexer) per la
linea, librerie come Adafruit BNO055 per l'IMU.

Vuole un **robot virtuale che dall'editor sembri un Teensy collegato via USB**:

- scegli la scheda e la porta del robot simulato, premi **Upload/Carica**: il robot nel
  simulatore si riavvia con il programma nuovo, come un Teensy dopo il flash;
- il **Serial Monitor** (e il Serial Plotter dell'Arduino IDE) mostra le stampe del robot
  virtuale e gli può scrivere;
- il robot si comporta come farebbe quello vero con quel codice.

Deve funzionare **sia da PlatformIO sia dall'Arduino IDE**.

## 2. Cosa si può fare e cosa no

**Non si esegue il file `.hex`** compilato per il chip del Teensy (i.MX RT1062, Cortex-M7):
non esiste un emulatore di quel chip con tutte le sue periferiche, e scriverne uno vorrebbe
dire mesi di lavoro per un risultato più lento della simulazione.

Il Teensy virtuale compila **lo stesso codice sorgente per il computer**, con un **core Teensy
simulato**: le stesse funzioni (`pinMode`, `digitalRead`, `analogRead`, `pulseIn`,
`attachInterrupt`, `IntervalTimer`, `elapsedMillis`, `EEPROM`, `Wire`, `Serial`...), che
invece di toccare i registri del chip leggono e comandano il robot simulato attraverso i
**collegamenti** (quale dispositivo è su quale pin). Nell'editor si sceglie una scheda
apposta: "ICARO Sim · Teensy 4.1 (virtuale)" nell'Arduino IDE, l'ambiente `sim` in
PlatformIO.

Limiti che restano (da scrivere anche nel README quando la fase 14 è finita):

- il codice che scrive direttamente nei registri del chip (`GPIO6_DR`, `IMXRT_...`, DMA) o in
  assembly non compila;
- il tempo di calcolo del codice non si misura: costano tempo solo le chiamate al core
  (tabella della scheda, §3.5). Un ciclo di soli calcoli in simulazione non costa nulla;
- la memoria non è quella del Teensy (1 MB di RAM): un programma che sul vero finisce la
  memoria qui può funzionare.

## 3. Il core Teensy simulato (fasi 12-13)

### 3.1 Scheda

La scheda è una scelta **di compilazione**, come sul vero:

- `ARDUINO_SIM_BOARD_<NOME>` (es. `ARDUINO_SIM_BOARD_TEENSY41`) seleziona la tabella della
  scheda in `libraries/arduino_sim/boards.h` e le macro che il build vero passa con `-D` a
  ogni file (`arduino_sim/core_macros.h`: `ARDUINO`, `TEENSYDUINO`, `CORE_TEENSY`, `F_CPU`,
  `USB_SERIAL`, `LAYOUT_US_ENGLISH`, `__IMXRT1062__`, `ARDUINO_TEENSY41`), così il codice
  con `#ifdef` per scheda prende la strada giusta. `sketch.mk` include `core_macros.h` per
  primo in ogni sorgente (`-include`): anche i file di una libreria le vedono prima del loro
  primo `#include`, come sul vero;
- senza scheda resta il core "generico" di prima (gli sketch di esempio con `icaro_hal.h`
  non cambiano);
- chi sceglie la scheda: per gli sketch in `sketches/`, il file `sketch.yaml` della cartella
  (`default_fqbn: teensy:avr:teensy41`, il formato di Arduino CLI) e `scripts/sketches.py`
  scrive `BOARD = teensy41` nel Makefile del controller; in PlatformIO l'ambiente `sim`
  (fase 14); nell'Arduino IDE il menu Scheda (fase 15).

Tabella della scheda (una `struct` per scheda): pin digitali, pin analogici (`A0`...),
pin PWM, risoluzioni predefinite di `analogRead` e `analogWrite`, numero di porte seriali,
dimensione della EEPROM, costo in tempo di ogni chiamata (§3.5). Una scheda nuova (ESP32,
STM32, Mega) = una tabella in più e le sue macro.

### 3.2 Pin e collegamenti

```
sketch ──► Arduino API (arduino_sim/pins.cpp) ──► PinBus (interfaccia astratta)
                                                     │
                     WiredRobot (arduino_sim/wired_robot.cpp): pin → dispositivo
                                                     │ RobotIo (interfaccia)
                     simulatore: funzioni di icaro_hal.h + hal_sim.h (solo simulatore)
                     test unitari: un RobotIo finto
```

- `arduino_sim` non include mai Webots: `WiredRobot` parla con il robot solo attraverso
  `RobotIo`. Nel simulatore `RobotIo` usa le funzioni di `icaro_hal.h` (già senza Webots) e
  poche funzioni in più in `libraries/icaro_hal/hal_sim.h` (nome del robot, parametri del
  PROTO, lettura analogica della bocca...). `hal_sim.h` non fa parte dell'interfaccia del
  robot vero e gli sketch non la includono mai.
- I **collegamenti** sono il campo PROTO `wiring` (MFString, una riga per dispositivo) e
  si cambiano nella scheda Robot dell'app. Parser puro in
  `libraries/sim_models/pin_wiring.h`; gemello Python `check_wiring` in `scripts/boards.py`
  (stessa sintassi, stessi errori, messaggi in italiano), che `scripts/robots.py` usa per i
  controlli dell'app. Sintassi (pin = numero o `A<n>`):

```
ir 0-15 = 2 3 4 5 6 7 8 9 10 11 12 24 25 26 27 28   TSSP, uscita attiva bassa
line 0-15 = mux s0=14 s1=15 s2=16 s3=17 sig=A10      linea dietro un CD74HC4067
line 0-3 = A0 A1 A2 A3                               linea su pin analogici
ultrasonic 0 = trig=20 echo=21                       sonar trigger/eco
motor 0 = pwm=2 dir=3                                driver PWM + direzione
motor 1 = in1=4 in2=5                                driver a due ingressi PWM
encoder 0 = a=30 b=31                                encoder in quadratura
kicker = 33                                          impulso HIGH = tiro
dribbler = pwm=36   (oppure servo=36 per un ESC)
ball = A5           (analogico; un pin digitale = barriera on/off)
button = 12 start   (start: premuto 0,2 s a ogni via dell'arbitro; switch: segue il via)
led 0 = 13
buzzer = 14
battery = A9 ratio=0.25                              partitore: V_pin = ratio × V_batt
imu = bno055 i2c=0x28                                BNO055 su Wire (pin 18 e 19)
imu = bno055 i2c=0x29 sda=17 scl=16 mount=p4         su Wire1, chip montato capovolto
```

### 3.3 Segnali (dai modelli che esistono già)

| Dispositivo | Cosa vede il codice |
|---|---|
| TSSP (`ir`) | `digitalRead` = LOW per `irPulseUs(i)` µs in ogni periodo di 833 µs della palla (fase propria della palla), HIGH nel resto; `pulseIn(pin, LOW)` = la durata del prossimo impulso, e costa il tempo che aspetta |
| Linea | `analogRead` = `lineRead(i)` riscalato alla risoluzione; con il multiplexer il canale è quello scelto da S0-S3 al momento della lettura |
| Ultrasuoni | impulso su trig → eco HIGH per 58 µs/cm dopo il ritardo del sonar; `pulseIn(echo, HIGH)` |
| Batteria | `analogRead` = `ratio × batteryVolts()` sulla tensione di riferimento della scheda (3,3 V) |
| Palla in bocca | analogico (0-1023 riscalato) o digitale |
| Motori | duty da `analogWrite` (risoluzione e verso dal driver) → `setMotor(i, duty)` |
| Encoder | conteggi di `encoderCount(i)` → fronti su A e B in quadratura, con gli interrupt |
| Kicker, dribbler | fronte HIGH → `kick(1)`; PWM o impulso servo → `setDribbler(duty)` |
| LED, buzzer, pulsante | `setLed`, frequenza di `tone()` (telemetria), pulsante dal segnale dell'arbitro |
| IMU (`imu`) | una BNO055 sul bus I2C dei suoi pin: i registri del datasheet, con l'orientamento, la deriva e il rumore dell'IMU del simulatore (§3.6) |

### 3.4 Interrupt e timer

- `attachInterrupt` su un pin: la funzione viene chiamata quando il segnale del pin cambia
  come richiesto (RISING, FALLING, CHANGE, LOW, HIGH). Gli encoder generano i fronti a ogni
  passo, in ordine, con i livelli di A e B coerenti durante la chiamata.
- `IntervalTimer`: la funzione viene chiamata ogni volta che il tempo simulato supera la sua
  scadenza (dentro `delay`, `delayMicroseconds`, tra un `loop()` e l'altro, dopo le chiamate
  che costano tempo). In ritardo al più di una chiamata, mai saltata.
- `noInterrupts()`/`interrupts()`: le chiamate aspettano finché gli interrupt tornano attivi.

### 3.5 Tempo della CPU

- Ogni chiamata al core costa un tempo (tabella della scheda, **[knob]**: `digitalRead`,
  `digitalWrite`, versioni `Fast`, `analogRead`, `analogWrite`, `micros`, byte di `Serial`,
  giro di `loop()`...). Il tempo si accumula in nanosecondi (`time_debt.h`) e fa avanzare la
  simulazione quando arriva a un passo intero (4 ms).
- Con una scheda vera, `loop()` viene chiamato di continuo come sul Teensy (non più una volta
  per passo): ogni giro costa almeno "giro di `loop()`" (`yield` del core).
- I valori iniziali sono stime dalla documentazione PJRC; `sketches/misura_tempi` li misura
  sul Teensy vero e la sezione "Tempi del Teensy" di `TARATURA.md` dice come copiarli.

### 3.6 Il resto del core

`elapsedMillis`/`elapsedMicros`, `IntervalTimer`, `EEPROM.h` (un file per robot in `logs/`,
resta tra una prova e l'altra), `Servo.h`, `String` completa (`indexOf`, `substring`,
`trim`...), classi base `Print`/`Stream` (le librerie che prendono uno `Stream&` compilano),
`Serial` che riceve input. Gli header del core Teensy che le librerie includono da soli
(`Print.h`, `Stream.h`, `WString.h`, `WProgram.h`, `avr/pgmspace.h`...) rimandano ad
`Arduino.h`.

**I2C** (`libraries/arduino_sim/Wire.h`, `wire_spi.cpp`): `Wire`, `Wire1`, `Wire2` con
l'interfaccia di `WireIMXRT` del Teensy (buffer di 136 byte, `setClock` a 100 k, 400 k o
1 MHz, `endTransmission` che dà 0, 2 per il NACK, 4 se il bus non è pronto, `requestFrom`
anche con indirizzo interno) sui pin I2C della scheda (`boards.h`, tabella `i2c`; `setSDA`
e `setSCL` accettano i pin alternativi). Ogni transazione costa il suo tempo sul bus: 1 bit
di start, 9 per byte (indirizzo compreso), 1 di stop. I dispositivi si trovano con
`PinBus::i2c(sda, scl, indirizzo)`: `WiredRobot` ci mette quelli dei collegamenti. `SPI.h`
ha le impostazioni e `transfer` (legge 0, costa il suo tempo): niente dispositivi SPI.

**BNO055** (`libraries/sim_models/bno055.h`, dal datasheet BST-BNO055-DS000): registri delle
pagine 0 e 1 con i valori di reset, avvio in 400 ms e reset in 650 ms senza ACK, modi con i
tempi di cambio (19 ms verso CONFIG, 7 ms dagli altri), scritture permesse solo in CONFIG
come sul chip, unità (`UNIT_SEL`), rimappatura (`AXIS_MAP_CONFIG`/`SIGN`, montaggi P0-P7),
frequenze delle uscite (tabella 3-14 nei modi di fusione, configurazione dei sensori negli
altri), ognuna calcolata con il moto del passo in cui cade il suo istante, Eulero,
quaternione, gravità, accelerazione lineare, temperatura. Le letture a raffica vedono un solo
campione (registri "shadow"). L'orientamento è quello dell'`InertialUnit` girato dell'errore
di yaw di `headingDeg()` (deriva e rumore dello stesso passo), il giroscopio z è `gyroZ()`,
l'accelerazione dall'`Accelerometer`: nei modi relativi chip heading (orario) +
`headingDeg()` (antiorario) è costante. `resetHeading()` riazzera la deriva solo di
`headingDeg()`: quella del chip continua, come sul vero. Nord e campo della Terra sono **[knob]**
(`TARATURA.md`, IMU).

### 3.7 Librerie Arduino

Come nella sketchbook dell'Arduino IDE: una cartella per libreria in `librerie/` (più le
cartelle di `ICARO_LIBRERIE`). `scripts/sketches.py` trova quelle che servono seguendo gli
`#include` (sketch, header raggiunti, sorgenti delle librerie trovate) e `sketch.mk` le
compila nel controller; `make unit` le passa con `-isystem` (i loro avvisi non sono del
team). Formato 1.5 (`library.properties` e `src/`, con le sottocartelle) o 1.0 (cartella e
`utility/`). Gli header del core e dello sketch vincono; tra due librerie con lo stesso
header vince quella che ha il suo nome. Nell'app: elenco delle librerie di ogni sketch e
"Apri librerie" (scheda Sketch). Prova: `tests/adafruit/esempio_bno055` con Adafruit
BNO055, BusIO e Unified Sensor vere (job `adafruit` della CI).

## 4. Flash: caricare un programma sul robot simulato (fase 14)

- **Campo di prova sempre acceso**: l'app apre Webots con un mondo i cui robot hanno
  controller `<extern>`. Ogni robot è una "porta": `giallo1`, `giallo2`, `blu1`, `blu2`.
- **Flash** = l'app riceve il programma compilato (`POST /api/flash/<robot>`), chiude quello
  vecchio e lancia `webots-controller --robot-name=<robot> <programma>` (IPC, solo su questo
  computer). La simulazione non si ferma; il robot riparte da `setup()`.
- **Serial USB su TCP**: il `Serial` del Teensy simulato va a un socket dell'app, una porta
  TCP fissa per robot **[knob]**. Gli editor si collegano lì (PlatformIO:
  `monitor_port = socket://localhost:<porta>`; Arduino IDE: pluggable monitor, fase 15).
  La velocità non conta, come sulla USB del Teensy; `while (!Serial)` aspetta che un monitor
  sia collegato, come sul vero.
- **File di contatto** `~/.icaro-sim/app.json` (porta e codice dell'app): lo leggono
  `tools/icaro_upload.py` e gli strumenti dell'Arduino IDE. Solo `127.0.0.1`.
- Prova tecnica da fare per prima: un controller extern che finisce e uno nuovo che si
  collega allo stesso robot mentre Webots gira. Se R2025a non lo accetta, il flash passa a un
  controller "caricatore" e `wb_supervisor_node_restart_controller`.

## 5. Gli editor (fasi 14-15)

- **PlatformIO**: il pulsante "Collega PlatformIO" dell'app aggiunge al `platformio.ini` del
  progetto un ambiente `[env:sim]` (`platform = native`, `lib_compat_mode = off`,
  `extra_scripts = pre:<simulatore>/tools/platformio/icaro_sim.py`, `upload_protocol =
  custom`, `upload_port = giallo1`, `monitor_port = socket://...`). Lo script aggiunge il core
  simulato, include e libreria dei controller di Webots, e il compilatore giusto (g++ di
  Webots su Windows, clang su Mac). Si sceglie `env:sim` nella barra di PlatformIO e si preme
  Upload; le `lib_deps` si compilano con il core simulato.
- **Arduino IDE 2 / Arduino CLI** (anche l'estensione Arduino di VS Code): piattaforma
  `icaro:sim` installata dall'app in `<sketchbook>/hardware/icaro/sim/`, con `boards.txt`,
  `platform.txt` (ricette per il compilatore del computer) e `platform.local.txt` (percorsi
  di quel computer). Porte virtuali con "pluggable discovery", Serial Monitor e Plotter con
  "pluggable monitor": niente driver. Le librerie del Library Manager compilano con il core
  simulato.

## 6. Scelte fatte (e perché)

- **Sorgente, non binario** (§2).
- **`PinBus` e `RobotIo` come interfacce**: il core resta senza Webots e si prova con
  `make unit` senza Webots; la stessa strada servirà a un futuro simulatore 2D veloce.
- **Collegamenti nel robot, scheda nel programma**: come nella realtà, il cablaggio è del
  robot (lo stesso per ogni programma), la scheda è una scelta di compilazione.
- **Controller extern per il flash**: Webots non si riavvia, i robot non si spostano, come
  quando si ricarica un Teensy sul campo.
- **Niente porte COM vere**: servirebbero driver firmati da installare (com0com su Windows);
  le porte esistono solo negli editor.

Scelte della fase 12, già nel codice (commit `c0c0ba6`): chi riprende non le rimette in
discussione senza un motivo scritto qui.

- **Tempo.** In nanosecondi; ogni chiamata costa il tempo della tabella della scheda;
  `yield()` dopo ogni `loop()`. `spend()` ferma l'orologio al confine del passo, a ogni fronte
  di un pin osservato e a ogni scadenza di un timer, così gli interrupt arrivano al momento
  giusto.
- **Encoder.** I conteggi di un passo arrivano come fronti distribuiti nel passo dopo (un
  passo di ritardo, 4 ms), in ordine e con A e B coerenti.
- **`pulseIn`.** Un timeout per ognuna delle tre attese (fine dell'impulso in corso, inizio,
  fine), come il core Teensy 4.
- **`IntervalTimer`.** Al massimo 4, come sul Teensy; se in ritardo, una sola chiamata.
- **Interrupt LOW/HIGH.** Una chiamata ogni volta che il pin arriva a quel livello (non di
  continuo finché ci resta).
- **`analogWrite` su Teensy.** duty = valore / 2^bit (con 8 bit, 255 non è il 100%: come sul
  vero).
- **`println`.** Manda `\r\n` come Arduino; la console di Webots toglie `\r`.
- **Collegamenti predefiniti.** Quelli del campo `wiring` sono d'esempio: restano finché non
  arriva il repository del robot vero, poi diventano i suoi.
- **Pulsante.** Predefinito `switch`: il pin è LOW finché l'arbitro dice di giocare, come il
  Communication Module del regolamento 2026 (un pin GPIO per partire e fermarsi). Così uno
  sketch solo con pin si ferma quando l'arbitro rimette i robot a posto dopo un gol. Con
  `start` il pin è premuto 0,2 s a ogni via (`kButtonPressS`, **[knob]**), come un pulsante
  vero: lo stop non si vede.
- **Scheda generica.** Senza `sketch.yaml` il core si comporta come prima (stesso numero di
  `loop()` per passo, costo zero), così gli sketch d'esempio e il test di determinismo non
  cambiano.

Scelte fatte finendo la fase 12:

- **Encoder nei collegamenti predefiniti.** Senza encoder uno sketch solo con pin non ha la
  direzione (la BNO055 arriva con la fase 13): `esempio_teensy` la ricava dall'odometria
  delle quattro ruote (in `test_striker` resta entro 1,5° dalla direzione dell'IMU). Non segue un robot spostato a
  mano dall'arbitro: per questo lo sketch la rimette a zero a ogni via.
- **Kicker dal pin.** Un fronte di salita è `kick(1)`: il solenoide vero non ha una potenza da
  scegliere, la decide la durata dell'impulso, che qui non conta (sempre piena potenza, con la
  ricarica dell'HAL). Se il team regola la potenza con la durata, va aggiunto qui.
- **HAL in un namespace nel simulatore.** `icaro_hal.h` mette le sue funzioni in
  `namespace icarohal` con `using namespace icarohal;` quando compila per il simulatore
  (`!defined(ARDUINO) || defined(ARDUINO_SIM)`). Uno sketch solo con pin che definisce
  `setMotor`, `kick` o `resetHeading` (nomi naturali sul robot vero, dove l'HAL non c'è) non
  va più in conflitto al link con `hal_webots.cpp`. Sul microcontrollore non cambia niente.
- **Scheda dall'app.** Menu accanto a ogni sketch (`POST /api/sketch/board`,
  `sketches.set_board`); la copia di uno sketch si porta dietro `sketch.yaml`.
- **Attese negli sketch d'esempio.** `prova_pin` e `esempio_teensy` aspettano con `delay` e
  `delayMicroseconds`: un'attesa attiva con `micros()` funziona, ma ogni giro costa tempo
  vero del computer (il calcolo è gratis nel tempo simulato, non nel tempo della CPU).

Scelte della fase 13:

- **Il chip segue l'IMU del simulatore.** La BNO055 non ha un rumore suo: ruota con l'errore
  di yaw di `headingDeg()` dello stesso passo e il suo giroscopio è `gyroZ()`. Così uno
  sketch con la BNO055 e uno con `icaro_hal.h` vedono la stessa direzione, e `test_bno055`
  può controllare l'heading al sedicesimo di grado. La taratura di rumore e deriva resta
  una sola (`imuHeadingNoise`, `imuDrift`).
- **Uscite all'istante giusto.** Ogni uscita (ogni 10 ms in IMU e NDOF) usa il moto del passo
  in cui cade, anche se lo sketch la legge più tardi: all'inizio di un passo l'ultima uscita
  viene da uno degli ultimi quattro passi, come su un chip vero che non si legge a ogni
  istante.
- **Calibrazione e fusione ideali.** `CALIB_STAT` è pieno appena il modo usa un sensore:
  calibrare il chip vero è un lavoro sul campo, non da simulare.
- **Header del core prima delle librerie.** Una copia di `Wire` o `SPI` in `librerie/` non
  si usa: quella del Teensy parla con i registri e qui non compilerebbe.
- **Niente preprocessore per trovare le librerie.** Un `#include` dentro un `#if` per un'altra
  scheda conta lo stesso: in `librerie/` di solito non ci sono librerie inutili, e trovarne
  una in più costa solo tempo di compilazione.

## 7. Stato e lavoro rimasto

| Passo | Cosa | Stato |
|---|---|---|
| 12.1 | `boards.h`, macro, scelta della scheda (`sketch.yaml`, `sketches.py`, `sketch.mk`); `make unit` con i flag della scheda | fatto (`c0c0ba6`, `057e618`, `ce2e524`) |
| 12.2 | `time_debt.h` in ns, costi delle chiamate, `loop()` continuo con una scheda; knob in `knobs.py` | fatto (`c0c0ba6`, `6243478`) |
| 12.3 | `pins.cpp` + `PinBus`; `pin_wiring.h` + gemello Python; `robots.py` (`MFString`, `check_wiring`) | fatto (`c0c0ba6`, `9aa0acd`, `c954f5b`, `4b718db`) |
| 12.4 | `WiredRobot` + `RobotIo` + `hal_sim.h`; segnali di §3.3; encoder e pulsante `switch` predefiniti; HAL nel namespace `icarohal` | fatto (`c0c0ba6`, `1e5c58e`, `5a28c59`, `1f97650`) |
| 12.5 | Interrupt, encoder, `IntervalTimer`, `elapsedMillis`, `EEPROM`, `Servo`, `String`, `Print`/`Stream`, input di `Serial` | fatto (`c0c0ba6`) |
| 12.6 | Test: `test_pins.cpp`; portabilità; mondo `test_pins` + `prova_pin`; `esempio_teensy` in `test_striker` | fatto (`a9cb8a7`, `88e2627`, `909c7e7`) |
| 12.7 | `misura_tempi` + `TARATURA.md`; app: Collegamenti (Robot), scheda dello sketch (Sketch); documenti | fatto (`d73bec1`, `c954f5b`, `36f855f`, documenti nel commit "docs: phase 12 done") |
| 13.1 | `Wire`/`Wire1`/`Wire2` con tempo del bus, `SPI.h`, tabella I2C delle schede, `test_wire` | fatto (`b60910e`) |
| 13.2 | BNO055 dai registri del datasheet, riga `imu` dei collegamenti, `Accelerometer` nel PROTO, `test_bno055` (unità e mondo con `prova_bno055`) | fatto (`a5fc59e`, `fe64396`, `16db561`) |
| 13.3 | `librerie/` e `ICARO_LIBRERIE`, `core_macros.h`, header del core Teensy; app (librerie dello sketch, "Apri librerie") | fatto (`4c2cb1e`, `ed29720`, documenti nel commit "docs: phase 13 done") |
| 13.4 | Job CI `adafruit` con `esempio_bno055` e le librerie Adafruit vere | fatto (`e50c451`) |
| 13.5 | Dispositivi del codice vero del team (ROADMAP): appena il repository è disponibile | da fare |
| 14.x | Prova extern, campo di prova, flash, Serial su TCP, `icaro_upload`, PlatformIO, `test_flash`, job CI | da fare |
| 15.x | Piattaforma Arduino IDE, discovery, monitor, installazione, job CI Arduino CLI | da fare |

Quando un passo è finito: "fatto" con l'hash del commit, e la casella della ROADMAP. Le fasi
12 e 13 sono finite (resta 13.5, che aspetta il codice del team); la prossima della catena è
la 14 (ROADMAP).

## 8. Insidie da ricordare

- Gli sketch con `icaro_hal.h` (esempi esistenti) devono continuare a funzionare uguali: il
  core generico non cambia comportamento (stesso numero di `loop()` per passo), e il test di
  determinismo di `run_worlds.py` lo controlla.
- `arduino_sim` e `Arduino.h` non devono mai includere Webots
  (`tests/unit/test_firmware_portability.py`).
- Windows: niente `M_PI`, `encoding="utf-8"` in ogni `open()` Python, e i percorsi con
  spazi (`C:\Program Files\Webots`) nei Makefile e nelle ricette di PlatformIO/Arduino.
- Un'attesa senza chiamate al core, come `while (!flag) {}` aspettando un interrupt, blocca il
  robot simulato: il tempo passa solo dentro le chiamate al core. Sul vero funziona. Va scritto
  nei limiti del README; nel codice del team di solito c'è `millis()` o `delay()` dentro il
  ciclo, e allora funziona.
- `println` manda `\r\n`: chi legge l'uscita di un controller (la camera omni, i test) deve
  togliere `\r`.
- Il `Makefile.include` di Webots genera i file di dipendenza `.d` con `CFLAGS` e senza
  `CXXFLAGS`: le macro che scelgono la scheda vanno in `CFLAGS` (`sketch.mk`), altrimenti
  `boards.h` vede la scheda generica proprio lì e un `#error` sulla scheda ferma la build.
- Un supervisore che cambia il campo `controller` di un robot deve lasciar passare un passo
  prima di `restartController()`: il controller nuovo parte al passo dopo, e riavviarlo
  prima lo uccide (`test_striker`).
- Il core generico e quello Teensy sono due build diverse dello stesso codice: `make unit`
  compila ogni sketch con i flag della sua scheda e il core anche con
  `-DARDUINO_SIM_BOARD_TEENSY41`; un errore che esce solo su una scheda lo vede lì.
- Due letture I2C separate possono stare a cavallo di un'uscita nuova della BNO055, come sul
  chip vero: heading e giroscopio letti in due transazioni possono venire da uscite diverse.
  Per valori coerenti si legge a raffica (GYR_DATA ed EUL_DATA sono vicini: 12 byte da
  0x14), come fa `prova_bno055`.
- Il `Makefile.include` di Webots compila gli oggetti in un'unica cartella con il nome del
  file: due sorgenti con lo stesso nome (di una libreria e del core, o di due librerie) si
  sovrascriverebbero. `sketch.mk` si ferma prima e dice quali.
- Un file di libreria che usa `ARDUINO` prima di includere `Arduino.h` (Adafruit_Sensor.h lo
  fa) vede le macro solo perché `sketch.mk` le dà a ogni sorgente con `-include
  core_macros.h`: le macro del build vanno lì, non in `boards.h`.
