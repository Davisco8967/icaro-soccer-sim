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
- chi sceglie la scheda: per gli sketch in `sketches/`, che sono progetti PlatformIO,
  `board = teensy41` dell'ambiente del robot in `platformio.ini` (per un vecchio sketch
  `.ino`, il file `sketch.yaml` della cartella, `default_fqbn: teensy:avr:teensy41`) e
  `scripts/sketches.py` scrive `BOARD = TEENSY41` nel Makefile del controller; in PlatformIO
  l'ambiente `sim` (fase 14); nell'Arduino IDE il menu Scheda (fase 15). Progetti PlatformIO
  in `sketches/`: `docs/SVILUPPO.md` "Progetti PlatformIO".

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
sensor = cmps12 i2c=0x60                             chip descritto da componenti/cmps12.json
display = ssd1306 i2c=0x3c                           OLED 128x64 (height=32: 128x32)
switch 0 = 30 on                                     interruttore verso massa, chiuso alla partenza
push 0 = 31   (active=high: verso l'alimentazione)   pulsante
pot 0 = A3 value=0.5                                 potenziometro, posizione alla partenza (0-1)
strip 0 = 32 count=16                                WS2812 (rgbw: SK6812 con il bianco)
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

- **Campo di prova.** L'app (scheda "Campo di prova") apre `worlds/campo_prova.wbt` con
  `--extern-urls`: quattro robot con controller `<extern>`, uno per "porta" (`giallo1`,
  `giallo2`, `blu1`, `blu2`), e il supervisore `campo` (`controllers/campo_prova`) che rimette
  a posto palla e robot e dice all'app dove sono. Si accende con la finestra o veloce senza.
  Appena Webots annuncia un robot, l'app ci mette il programma che aveva l'ultima volta, o il
  **Teensy vuoto** (`controllers/teensy_vuoto`: `setup()` e `loop()` vuoti) se non ne ha.
- **Flash** = l'app riceve il programma compilato (`POST /api/flash/<robot>` da
  `tools/icaro_upload.py`, oppure "Carica" con uno sketch del progetto), ferma quello vecchio
  e lancia il nuovo con le variabili d'ambiente che imposterebbe `webots-controller`
  (`WEBOTS_CONTROLLER_URL=ipc://<porta di Webots>/<robot>`, percorso della libreria dei
  controller) e `ICARO_USB_SERIAL=stdio`. La simulazione aspetta, ferma, finché il programma
  nuovo si collega; il robot riparte da `setup()` dove si trova, con `millis()` da zero come
  un Teensy dopo il reset (`halMicros()` conta da `halBegin()`).
- **Programma che finisce da solo** (crash, errore nei collegamenti): al suo posto il Teensy
  vuoto, così la simulazione va avanti, e la pagina dice perché (codice d'uscita, ultime righe
  di errore). Un programma che esce entro 1 s dal flash lo dice anche `icaro_upload.py`. Se il
  Teensy vuoto stesso esce entro 5 s dall'avvio per 3 volte di fila (`SANE_S` e `RETRIES` in
  `flash_app.py`), il robot aspetta un flash.
- **Serial USB su TCP.** Con `ICARO_USB_SERIAL=stdio` il `Serial` del programma è il suo
  stdin e stdout (`libraries/arduino_sim/usb_link.h`); l'app li passa a un server TCP su
  `127.0.0.1`, uno per robot, porta `USB_PORT_BASE + n` **[knob]** (`scripts/flash.py`:
  8651 `giallo1` … 8654 `blu2`). Gli editor si collegano lì (PlatformIO:
  `monitor_port = socket://localhost:<porta>`); anche la vista Serial della pagina. Verso il
  programma i byte sono incorniciati: `FF 01` porta aperta (un monitor collegato), `FF 00`
  chiusa, `FF FF` il byte 0xFF. `while (!Serial)` aspetta un monitor, come sul vero; la
  velocità non conta, come sulla USB del Teensy. Le porte sono dell'app, non del programma
  né del campo: il monitor resta collegato tra un upload e l'altro, e tra campo e partita.
- **File di contatto** `~/.icaro-sim/app.json` (porta e codice dell'app, leggibile solo
  dall'utente; `ICARO_SIM_APP` per un altro percorso): lo legge `tools/icaro_upload.py`.
- **Programmi ricordati.** L'app copia ogni programma in `logs/campo/programmi/<robot>-<n>`
  (gli ultimi 4 per robot: il build dello sketch può continuare mentre gira) e scrive in
  `caricati.json` quello che ogni robot ha; "Svuota" lo toglie.
- **In partita.** Nella scheda Partita una squadra può giocare con "Programmi caricati su
  giallo1 e giallo2" (o blu1 e blu2): i suoi robot hanno controller `<extern>` e l'app ci
  mette quei programmi (il Teensy vuoto su un robot senza programma). All'intervallo
  l'arbitro riavvia i controller: il programma extern esce con codice 0, Webots riannuncia il
  robot e l'app rilancia lo stesso programma. Un programma che esce da solo riparte; dopo 3
  uscite rapide di fila il robot passa al Teensy vuoto e la scheda Campo di prova dice
  perché. Un upload durante la partita va al robot della
  partita; il campo di prova si spegne quando la partita parte (stessi robot, stesse porte).
- **Prova tecnica (fatta, R2027a).** Un controller extern che finisce e uno nuovo che si
  collega allo stesso robot mentre Webots gira funziona: Webots lo riannuncia
  (`ipc://<porta>/<robot>` su stdout con `--extern-urls`) e aspetta. Il controller
  "caricatore" con `restartController` non serve. Mondo `test_flash`: due programmi caricati
  uno dopo l'altro, il robot cambia comportamento senza riavviare Webots.

## 5. Gli editor (fasi 14-15)

- **PlatformIO** (fatto). Il pulsante "Collega PlatformIO" della scheda Campo di prova
  aggiunge (o riscrive) nel `platformio.ini` del progetto l'ambiente `[env:sim]`; la prima
  volta salva il file com'era in `platformio.ini.prima_di_icaro`. Le righe
  (`tools/platformio/icaro_sim.py`, `platformio_env()`):

  ```ini
  [env:sim]
  platform = native@1.2.1
  lib_compat_mode = off
  extra_scripts = pre:<simulatore>/tools/platformio/icaro_sim.py
  custom_icaro_sim = <simulatore>
  custom_icaro_webots = <cartella di Webots>
  custom_icaro_board = TEENSY41          ; dalla riga board = teensy41/teensy40 del progetto
  upload_port = giallo1
  monitor_port = socket://localhost:8651
  ```

  Lo script aggiunge il core simulato (gli stessi sorgenti di `sketch.mk`), le sue cartelle
  di include, la libreria dei controller di Webots e la macro della scheda; converte i `.ino`
  come il framework Arduino; su Windows mette prima nel PATH il g++ di Webots (sugli altri
  sistemi il compilatore del computer). Upload, che sulla piattaforma native eseguirebbe il
  programma, lo manda invece all'app con `tools/icaro_upload.py` (nome nell'app: la cartella
  del progetto). Si sceglie `env:sim` nella barra di PlatformIO, Upload e poi Monitor; le
  `lib_deps` del progetto si compilano con il core simulato.
- **Arduino IDE 2 / Arduino CLI** (fatto; l'IDE 2 esegue Arduino CLI per ogni pulsante).
  Il pulsante "Installa per l'Arduino IDE" della scheda Campo di prova (o
  `python3 tools/arduino/icaro_arduino.py install`) scrive la piattaforma `icaro:sim` in
  `<sketchbook>/hardware/icaro/sim/` (installazione a mano prevista dalla specifica delle
  piattaforme Arduino):
  - `platform.txt`, copiato da `tools/arduino/icaro/sim/`: ricette di compilazione per il
    compilatore del computer, upload, porte e monitor;
  - `boards.txt`, dalle schede di `libraries/arduino_sim/boards.h`: "ICARO Sim · Teensy 4.1
    (virtuale)" (`icaro:sim:teensy41`) e 4.0 (`icaro:sim:teensy40`);
  - `cores/icaro/`, un file per sorgente del core simulato (gli stessi di `sketch.mk` e di
    PlatformIO) che include il sorgente della cartella del simulatore: la piattaforma segue
    il simulatore senza copiarlo;
  - `platform.local.txt`, i percorsi di quel computer: simulatore, Python, compilatori (su
    Windows quelli di Webots, attraverso `icaro_arduino.py run`, che mette le loro cartelle
    nel PATH), include e libreria dei controller di Webots.

  La sketchbook è quella dell'IDE: `directories.user` di `~/.arduinoIDE/arduino-cli.yaml`
  ("Posizione della sketchbook" nelle preferenze), poi la configurazione di Arduino CLI, poi
  il default del sistema (`~/Arduino` su Linux, `Documenti/Arduino` su macOS e Windows). Una
  cartella `hardware/icaro/sim` che non ha scritto l'app non viene toccata. Spostato il
  simulatore o Webots, si reinstalla (l'app lo dice).

  Le porte "ICARO Sim · giallo 1" … "ICARO Sim · blu 2" (protocollo `icaro`, indirizzo il
  nome del robot) vengono da una *pluggable discovery* (`tools/arduino/icaro_discovery.py`):
  ci sono finché l'app è aperta. **Carica** compila lo sketch e lo manda al robot della porta
  con `tools/icaro_upload.py` (nome nell'app: lo sketch). **Serial Monitor** (e il Serial
  Plotter) passano da una *pluggable monitor* (`tools/arduino/icaro_monitor.py`) che apre la
  porta USB del robot nell'app (la stessa di PlatformIO) e copia i byte nei due versi: per il
  programma la porta si apre come quando un monitor si collega al Teensy, la velocità non
  conta. Le librerie del Library Manager finiscono nella sketchbook e compilano con il core
  simulato, come quelle di `librerie/`. Niente driver e niente porte COM.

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
- **Scheda generica.** Senza scheda (`board =` in `platformio.ini` o `sketch.yaml`) il core si comporta come prima (stesso numero di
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

Scelte della fase 14:

- **Variabili d'ambiente invece di `webots-controller`.** L'app lancia il programma da sé con
  le variabili che imposterebbe il lanciatore di Webots: stdin e stdout restano suoi (sono la
  porta USB), e codice d'uscita ed errori arrivano direttamente. `flash.controller_env()` le
  calcola per macOS, Linux e Windows.
- **`--extern-urls`.** Webots dice su stdout quali robot aspettano un programma, con o senza
  finestra; la riga INFO che dice lo stesso con la finestra può finire solo nella sua console.
- **Porte USB dell'app.** Restano aperte da quando servono la prima volta alla chiusura
  dell'app: il monitor di PlatformIO non si scollega a ogni upload né quando i robot passano
  dal campo alla partita. La vista Serial della pagina è un monitor come gli altri.
- **Il Teensy vuoto dopo un crash, sul campo.** Un robot senza programma non ferma la
  simulazione degli altri tre. In partita invece riparte il programma della squadra, come un
  Teensy che si resetta, finché non esce 3 volte di fila appena partito.
- **Tempo da `halBegin()`.** `millis()` e `micros()` partono da zero a ogni avvio del
  programma, come dopo il reset di un Teensy; prima seguivano il tempo della simulazione, che
  al secondo programma caricato non è più zero.
- **Upload di PlatformIO.** La piattaforma native non ha un upload: lo script sostituisce
  `env.Alias` per il solo alias `upload` (`env.AddMethod`), così il resto del build di
  PlatformIO resta quello standard. `native@1.2.1` è la versione provata dal job CI
  `platformio` (con PlatformIO 6.2.0).
- **Etichetta del programma.** L'app mostra il nome che arriva con l'upload: lo sketch per
  "Carica", la cartella del progetto per PlatformIO (il file è sempre `.pio/build/sim/program`).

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
| 14.1 | Prova tecnica: controller extern sostituito mentre Webots gira; mondo `test_flash` | fatto (`2eac9fe`, `e6a81a0`) |
| 14.2 | `Serial` sulla porta USB dell'app (`usb_link`), `while (!Serial)`, porte TCP e programmi (`scripts/flash.py`) | fatto (`74ac585`, `8d68edf`, `28e838d`) |
| 14.3 | Campo di prova (`campo_prova.wbt`, supervisore `campo`, Teensy vuoto), flash dall'app, scheda "Campo di prova", tempo da `halBegin()` | fatto (`076cb13`, `0c81d41`, `b341b12`, `317b1d3`) |
| 14.4 | `tools/icaro_upload.py`, `[env:sim]` di PlatformIO, job CI `platformio` | fatto (`b341b12`, `1077e3f`, `d6941eb`) |
| 14.5 | Partita con i programmi caricati sui robot; programmi ricordati; selftest | fatto (`1a0befa`, `d737962`) |
| 15.1 | Piattaforma `icaro:sim` (`platform.txt`, `boards.txt` da `boards.h`, core che include i sorgenti, `platform.local.txt`), installazione (`tools/arduino/icaro_arduino.py`) | fatto (PR "Fase 15") |
| 15.2 | Pluggable discovery e pluggable monitor (porte "ICARO Sim", Serial Monitor sulla porta USB dell'app) | fatto (PR "Fase 15") |
| 15.3 | App: "Installa per l'Arduino IDE" (scheda Campo di prova); job CI `arduino` e passo Arduino del job `windows` con Arduino CLI 1.6.0 vero | fatto (PR "Fase 15") |
| 15.4 | Collaudo con il codice vero del team, come 13.5 | da fare |

Quando un passo è finito: "fatto" con l'hash del commit, e la casella della ROADMAP. Le fasi
12, 13, 14 e 15 sono finite (restano 13.5 e 15.4, che aspettano il codice del team): la
catena del Teensy virtuale è completa, dall'app, da PlatformIO e dall'Arduino IDE.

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
- `--extern-urls` scrive il nome del robot codificato come in un URL (`ipc://1234/yellow%201`):
  va decodificato (`flash.extern_announced`). Nella variabile `WEBOTS_CONTROLLER_URL` il nome
  con lo spazio va bene così com'è (provato con una partita).
- Webots annuncia un robot a ogni avvio, dopo ogni fine del suo programma e dopo il riavvio
  dell'arbitro, e la riga INFO "Waiting for local or remote connection" dice la stessa cosa:
  si leggono solo le righe `ipc://` e non si contano gli annunci.
- Un programma extern lanciato quando Webots non lo aspetta ancora riprova per circa 50 s
  ("Cannot connect to Webots instance, retrying"): per questo il riavvio all'intervallo non
  ha bisogno di aspettare l'annuncio.
- `pio device monitor` vuole un terminale vero: con l'input da una pipe si chiude subito. Il
  job CI lo lancia dentro `script -qec "<comando>" /dev/null`.
- Webots con la finestra non parte nella sessione cloud (xvfb: "X11 connection broke"): le
  prove automatiche usano Webots veloce senza finestra; la finestra si guarda su macOS.
- Su Windows `usb_link.cpp` include `windows.h`: con `NOUSER` e `NOGDI` e senza le macro
  `near` e `far`, perché `test_pins.cpp` compila tutto il core in un file e i nomi di Arduino
  (`INPUT`) si scontrerebbero con `winuser.h`.
- Un programma copiato in `logs/campo/programmi/` può essere ancora in uso su Windows (il file
  non si cancella mentre gira): `keep_program()` lo lascia e lo toglie la volta dopo.
- Su Windows, se alla fine di `test_flash` il programma veniva ucciso prima di
  `simulationQuit`, alla chiusura Webots stampava `Warning: QWindowsPipeWriter: write failed.
  (The pipe has been ended.)` e il mondo falliva anche con il PASS. Ora il test fa uscire
  Webots con il programma ancora collegato: Webots lo chiude come all'intervallo e la scheda
  si chiude dopo.
- La discovery dell'Arduino IDE non deve mai collegarsi alle porte USB dei robot per vedere se
  ci sono: per il programma sarebbe un monitor che apre e chiude la porta (`while (!Serial)`
  andrebbe avanti). Guarda invece se risponde l'indirizzo dell'app scritto nel file di
  contatto (`~/.icaro-sim/app.json`).
- Le ricette dell'Arduino IDE leggono `"` come virgolette e `{...}` come proprietà: un
  percorso del simulatore, di Webots o di Python con quei caratteri non si può usare
  (`icaro_arduino.slash` lo dice all'installazione). Su Windows i percorsi vanno con `/`.
- Su Windows `g++` di Webots trova `cc1plus` e le sue DLL solo con le cartelle di MinGW nel
  PATH: per questo le ricette chiamano `icaro_arduino.py run <Webots> g++ ...` invece del
  compilatore direttamente (come `make.cmd` e PlatformIO).
- `sketch.mk` cerca le librerie solo per un controller che fa girare uno sketch di `sketches/`:
  `teensy_vuoto` ha il suo `.cpp` e nessuno sketch, e con una libreria in `librerie/` il suo
  `make` si fermava ("sketch sconosciuto"). Sul Mac bastava `librerie/README.md`: il make 3.81
  di Apple con `librerie/*/` trovava anche i file; `librerie/*/.` trova solo le cartelle.
- Ogni scheda di `boards.txt` vuole `upload.protocol` (qui `icaro`) oltre a `upload.tool`:
  senza, Arduino CLI rifiuta Carica con "A programmer is required to upload" e chiede un
  programmatore (lo ha trovato il primo giro del job CI `arduino`).
- Su Windows il programma caricato (`scripts/flash.py`, `controller_env`) vuole nel `PATH`
  anche `msys64\ucrt64\bin\cpp`, come `webots-controller`: lì stanno le DLL del C++. Senza,
  su un PC senza un altro g++ nel `PATH` esce subito con 3221225781 (DLL non trovata); lo ha
  trovato il workflow del pacchetto (fase 20), che prova senza niente intorno.
- Gli strumenti che Arduino CLI lancia (`icaro_upload.py`, `icaro_arduino.py`) scrivono in
  UTF-8: l'IDE legge così il loro output, mentre Python su Windows in una pipe scriverebbe in
  cp1252 e "è" arriverebbe rotto. `check_arduino.py` fa lo stesso: stampare un carattere che
  cp1252 non ha fermava il controllo (job `windows`).
- Aspettare un byte in un ciclo (`while (!Serial1.available()) {}`) non costa tempo simulato,
  perché quelle chiamate non hanno un costo in `CpuCosts`: senza niente, il tempo non andava
  avanti e Webots si bloccava. Ora (fase 34, `serialSpin` di `arduino_sim.cpp`) dopo 1000
  chiamate vuote a orologio fermo il tempo avanza: 50 µs su una scheda vera, un passo sulla
  generica. Uno sketch normale (una lettura per `loop()`) non lo vede mai.
- `map()` è quella del core Teensy 4 quando la scheda è un Teensy: con gli interi arrotonda
  (`map(512, 0, 1023, 0, 255)` è 128, con il core AVR 127), con un `float` calcola in virgola
  mobile (`map(0.5f, 0, 1, 0, 100)` è 50, non 0). Sulla scheda generica resta quella AVR.
- `unsigned long` è 32 bit sul Teensy e 64 bit su Mac e Linux: `micros()` torna a zero dopo
  71,6 minuti come sul robot, ma `micros() - prima` con due `unsigned long` su un computer a
  64 bit dopo il giro dà un numero enorme. `elapsedMillis`/`elapsedMicros` fanno la differenza a
  32 bit come sul Teensy; negli sketch conviene `uint32_t` per i tempi (su Windows `long` è 32
  bit e si comporta come il robot).
