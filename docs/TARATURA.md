# Taratura sim-to-real

Come rendere la simulazione uguale al **nostro** robot e al **nostro** campo. Ogni numero da
tarare è un *knob*: l'elenco completo, con i valori attuali e il file dove stanno, è in
[`KNOBS.md`](KNOBS.md) (generato da `scripts/knobs.py`). Qui c'è come misurarli.

## Come si lavora

1. **Misura** sul robot vero (sezioni sotto).
2. **Cambia il knob** dove indicato in `KNOBS.md`: un campo del PROTO nel mondo (es.
   `IcaroRobot { wheelRadius 0.024 }`) per una prova, oppure il default nel file `.proto` per
   tutti i mondi. Poi `python3 scripts/knobs.py` per aggiornare `KNOBS.md`.
3. **Verifica** con il test indicato (`make test`) o con il mondo di prova.
4. Alla fine, **le tre prove registrate** (ultima sezione) sul robot e in simulazione, e
   `scripts/compare_runs.py` per vedere cosa resta da sistemare.

Strumenti: metro, bilancia da cucina (1 g), cronometro o video a 60 fps (meglio 240 fps col
telefono), una rampa (righello o profilato a U), il monitor seriale.

## Misure del robot

Si misurano una volta e basta: `bodyRadius` (metà del diametro massimo), `bodyHeight`,
`mass` (tutto il robot), `centerOfMassHeight` (appoggia il robot su una matita e trova il
punto d'equilibrio di lato), `wheelAngles` (posizione delle ruote, gradi antiorari dal
davanti), `wheelRadius`, `wheelDistance` (centro robot → centro ruota), `wheelWidth`,
`wheelMass`, posizione e numero dei sensori (`irSensorAngles`, `irRingRadius`,
`irRingHeight`, `lineSensorAngles`, `lineSensorRadius`, `lineSensorHeight`,
`ultrasonicAngles`, `ultrasonicHeight`), bocca (`mouthDepth`: quanto entra la palla oltre la
linea che unisce le due punte davanti, massimo 15 mm; `mouthHeight`), `encoderCountsPerTurn`
(conta gli impulsi in 10 giri di ruota a mano). Verifica: `test_rules_robot`, `test_sensors`.

## Palla

- **`ballRollingFriction`** (ρ, metri). Rampa di altezza h (2–3 cm) che finisce in piano sulla
  moquette; lascia la palla da ferma, misura la distanza d percorsa in piano. Allora
  c_rr ≈ h / d e ρ = c_rr × 0,02135. Ripeti 5 volte, usa la media. Verifica:
  `test_ball_roll` (calcola da solo la distanza attesa dal knob).
- **`ballWallBounce`**: fai rotolare la palla contro il muro a velocità nota (video) e misura
  quella di ritorno: rapporto = rimbalzo. **`ballCarpetBounce`**: lasciala cadere da 30 cm,
  altezza del rimbalzo h₂ → √(h₂/0,30).
- `centerOfMassOffset`: solo se la palla "sbanda" rotolando dritta (0,386 mm misurati).

## Trazione

- Motore: `motorStallTorque`, `motorNoLoadSpeed`, `motorNominalVoltage` dalla scheda del
  motore (default ServoCity 638260). `batteryVoltage`: tensione della batteria carica.
- **Velocità massima** (prova 1): con duty fisso, velocità a regime dagli encoder o da un
  video. Se il vero è più lento a parità di duty: `motorNoLoadSpeed` reale sotto carico, o
  `motorFrictionTorque` (vedi sotto).
- **`motorFrictionTorque`**: il duty minimo che fa partire una ruota sollevata, d₀:
  attrito ≈ d₀ × `motorStallTorque`.
- **Accelerazione**: tempo per arrivare al 90% della velocità (prova 1). In simulazione è
  circa 0,2 s; se il vero è più lento aumenta `motorRotorInertia` o `mass`.
- **`wheelCarpetFriction`**: con duty 1 da fermo le ruote slittano? Se nel vero no e in
  simulazione sì, aumentalo; se il robot vero sgomma, abbassalo. **`wheelLateralFriction`**:
  spingi il robot di lato con un dinamometro a ruote ferme: forza / peso.
- Verifica: `test_drive` (confronta con la cinematica ideale dai knob).

## Batteria

`batteryDropPerMinute`: tensione a inizio e fine di 10 minuti di gioco, diviso 10. In alternativa,
più fedele (non usare tutti e due, il calo si conterebbe due volte):

- **`batteryResistance`**: tensione a riposo V₀, poi con un carico che prende una corrente nota I
  (pinza amperometrica o multimetro): (V₀ − V) / I. Misura dove si alimentano i driver, così
  dentro ci sono anche cavi, connettori e interruttore.
- **`batteryCapacity`** e **`batteryEmptyVoltage`**: capacità scritta sulla batteria (1300 mAh =
  1,3 Ah) e tensione a cui smettete di usarla.
- **`electronicsCurrent`**: corrente del robot acceso con i motori fermi.
- **`motorStallCurrent`**: dalla scheda del motore.

## Motori diversi tra loro

**`motorGains`**: ruote sollevate, stesso duty su tutte, giri di ogni ruota dagli encoder; ogni
numero è quella velocità divisa per la media. Senza robot: **`motorTolerance`** (per esempio
0,05) dà a ogni ruota un errore a caso, per provare se lo sketch corregge la rotta.

## Anello IR

- **Curva distanza** (prova 3 o a mano): palla davanti a 0,2 / 0,3 / 0,5 / 0,75 / 1 / 1,5 /
  2 / 2,5 / 3 m, leggi `irPulseUs` del sensore davanti (media di 1 s). `irRange` è la distanza
  dove l'impulso scende sotto ~100 µs; `irSoftness` rende i gradini più dolci (vero più
  "liscio" → aumentalo); `irNoise` = deviazione standard a palla ferma.
- **Risposta angolare**: palla a 50 cm, ruota il robot di 10° alla volta e annota l'impulso
  di un sensore: `irResponseAngles` / `irResponseGains` (guadagno = intensità relativa; con
  i gradini conviene ricavarla dalla distanza a cui l'impulso cambia gradino).
- Verifica: `test_ir`.

## Sensori di linea

Robot fermo: valori `lineRead` su verde, su bianco, sul nero del cerchio. In simulazione
(5 mm d'altezza, moquette opaca) sono ~350 verde e ~700 bianco. Se il vero è diverso:
`lineSensorRange` sposta tutta la scala, `CARPET` (colore della moquette nella texture)
cambia il verde, `lineSensorHeight` l'altezza vera, `lineSensorNoise` il rumore. Verifica:
`test_line`; nello sketch usa la soglia che separa i tuoi valori veri.

## IMU

Robot fermo 5 minuti: deriva dell'heading in gradi al minuto → `imuDrift`; deviazione
standard di heading e gyro a robot fermo → `imuHeadingNoise`, `gyroNoise`. Verifica: `test_imu`.

BNO055 degli sketch con i pin (`libraries/sim_models/bno055.h`), solo per i modi assoluti
(COMPASS, NDOF): sul campo della gara, BNO055 in NDOF calibrata, robot fermo con il muso
verso la porta blu (+X, SPEC §1): l'heading letto è `bno055::northDeg` (con il chip montato
come dice `mount` nei collegamenti; predefinito P1, il suo +Y in avanti). `magHorizontalUt` e
`magDownUt` sono il campo della Terra (componente orizzontale e verso il basso, µT) del
luogo: il valore di partenza è il modello WMM2025 a Napoli; per un'altra città si legge
dal calcolatore del modello WMM (BGS o NOAA). Verifica: `test_bno055`.

## Ultrasuoni

Muro a 20 / 50 / 100 / 150 cm, robot dritto e poi girato di 15° e 30°: oltre l'angolo in cui
l'eco sparisce il cono è più stretto (`ultrasonicAperture`, apertura totale in radianti).
Deviazione standard / distanza → `ultrasonicNoise`. Verifica: `test_sensors`.

## Kicker

- **Velocità della palla** a potenza 0,3 / 0,6 / 1: video a 240 fps su un tratto di 30 cm.
  Regola `kickerForce` finché la simulazione dà le stesse velocità (`test_kicker` le stampa).
  `kickerStroke` e `kickerMass` sono valori "efficaci" (SPEC §4.3): non metterci quelli veri.
- **Test di potenza 2027** (robot sulla schiena, la palla non deve superare 1 m) sul campo vero: trova la potenza massima che lo passa; in
  simulazione `test_kicker` deve dare lo stesso risultato (altrimenti rivedi
  `ballRollingFriction` e `ballWallBounce`). Usa quella potenza nello sketch.
- `kickerRecharge`: tempo tra due tiri a piena potenza.

## Dribbler

Robot con la palla: gira sul posto sempre più veloce finché la perde, e annota la velocità
(gyro). In simulazione con i default la tiene fino a circa 1 rad/s. Se il vero la tiene
meglio aumenta `ballDribblerFriction` o `dribblerSqueeze`; motore: `dribblerStallTorque`,
`dribblerNoLoadSpeed` dalla scheda. Verifica: `test_dribbler`.

## Camera omnidirezionale

I campi `omni*` di `IcaroRobot` (scheda Robot, gruppo "Camera omnidirezionale"), le costanti
di `libraries/openmv_sim/models.py` e i campi di `RCJHall`. Modello in SPEC §4.5 e §4.6.
Strumenti in più: calibro, la OpenMV IDE sul computer, la scheda **Camera** dell'app.

- **Misure meccaniche** (calibro o CAD): distanza obiettivo-punta dello specchio
  (`omniMirrorDistance`), diametro dello specchio, altezza e spostamento della camera dal
  centro del robot (`omniCameraHeight`, `omniCameraOffsetX/Y`), diametri e spessore del
  supporto, materiale (`omniSupportIndex`: PMMA 1,49, policarbonato 1,58, PETG 1,57), massa di
  camera + specchio + supporto (`omniMass`). Per uno specchio tornito conviene il **profilo**:
  `omniMirrorShape "profilo"` e `omniMirrorProfile` con coppie r z in mm dalla punta (dal
  disegno del tornio, o misurate col calibro ogni 5 mm di raggio).
- **Obiettivo**: `omniLensFov` dalla scheda dell'obiettivo (2,8 mm sulla OV7725: 70,8°);
  distorsione (`omniLensK1`) da una foto di una griglia, se le righe dritte vengono curve.
- **Foto di riferimento**: robot vero in un punto noto del campo (per esempio x −0,35, y 0,2,
  30°, palla in 0,2, 0,45), foto dalla OpenMV IDE (salva come BMP o PNG). Nella scheda Robot
  fai l'**Anteprima** nella stessa posa, poi nella scheda Camera carica la foto vera e usa
  **Confronta con la foto vera** (cursore o affiancate). Se l'anello dello specchio è più
  grande o più piccolo, correggi `omniMirrorDistance` o la forma; se è spostato,
  `omniMirrorOffsetX/Y` o `omniCameraTilt`; se l'immagine è più slavata o più nitida,
  `omniMirrorDirt`, `omniMirrorRoughness`, `omniSupportDirt`; colori diversi:
  `omniMirrorColor` e `omniSupportColor`.
- **Soglie LAB**: nella scheda Camera trascina un riquadro sulla palla della foto vera: la
  tupla `(L_min, L_max, A_min, A_max, B_min, B_max)` è quella da scrivere nello script. Le
  soglie della simulazione (SPEC §4.5) sono solo un punto di partenza.
- **Tabella delle distanze**: script `taratura_distanze` sulla camera vera, palla a 30, 40,
  50, 75, 100, 150, 200 cm nella stessa direzione; le coppie (raggio, cm) vanno in `TABLE` di
  `icaro_base`. In simulazione la stessa tabella è nella card Anteprima ("Raggio
  nell'immagine → distanza"): se le due tabelle sono diverse, la geometria dello specchio non
  è ancora giusta.
- **Velocità dello script**: sulla camera vera stampa `clock.fps()` (lo fa già `icaro_base`)
  e confrontalo con quello della simulazione (console o scheda Camera, "In campo"). Se il
  vero è più lento, aumenta i costi in `OP_COST_US` di `models.py` (per uno script che fa
  una cosa sola, per esempio solo `find_blobs`, si tara una voce alla volta) o `speed` del
  modello. Rumore del sensore: `full_well` e `read_noise` in `SENSORS`, da una foto del campo
  con poca luce.
- **Seriale**: `omniUartBuffer` è il buffer della porta dello sketch (64 byte sul core
  Arduino); se lo sketch legge di rado, i byte persi compaiono nella telemetria
  (`uart_dropped`).
- **Luce della sala** (`RCJHall`): `light` come la sala della gara; se nelle foto vere ci
  sono bande orizzontali che si muovono, è lo sfarfallio delle lampade: aumenta `flicker`
  finché le bande dell'anteprima somigliano (0,05–0,3), `mainsHz` 50 in Europa.
- Verifica: `test_omni_openmv` (la catena intera vede la palla dove è) e `test_omni_striker`
  (`esempio_camera` segna); con una geometria nuova rifai la tabella e controlla che i test
  passino ancora.

## Tempi del Teensy

Solo per gli sketch scritti per una scheda (`sketch.yaml` con `default_fqbn:
teensy:avr:teensy41`, il Teensy virtuale di [`TEENSY_VIRTUALE.md`](TEENSY_VIRTUALE.md)). In
simulazione ogni chiamata al core costa il tempo che costa sul Teensy vero: `digitalRead`,
`analogRead`, `micros`, un byte su `Serial`, un interrupt... I valori sono i knob
`imxrt1062::*Ns` di [`KNOBS.md`](KNOBS.md), in `libraries/arduino_sim/boards.h`; quelli di
partenza sono stime dalla documentazione PJRC.

1. Carica `sketches/misura_tempi` sul Teensy del robot (Arduino IDE o PlatformIO, scheda
   Teensy 4.1 o 4.0, "Optimize: Faster"), con il robot sollevato: lo sketch usa solo il LED
   (pin 13) e legge `A0`, ma è meglio che le ruote non tocchino terra.
2. Apri il monitor seriale. Lo sketch misura ogni chiamata 2000 volte con il contatore dei
   cicli della CPU (`ARM_DWT_CYCCNT`), toglie il costo del ciclo vuoto e stampa una riga
   `TIME <nome> <ns>` per chiamata, poi le righe pronte da copiare.
3. Copia i valori in `boards.h`, nel blocco `namespace imxrt1062`, poi
   `python3 scripts/knobs.py`.
4. Verifica: `make unit` (`test_misura_tempi` esegue lo stesso sketch sul Teensy virtuale e
   controlla che misuri di nuovo la tabella di `boards.h`).

Il tempo dei calcoli dello sketch (moltiplicazioni, `sin`, cicli senza chiamate al core) in
simulazione non si conta: se lo sketch vero è lento per i calcoli, la simulazione sarà più
veloce del vero.

## Urti e campo

`robotBounce`, `ballRobotBounce`, `robotFriction`: solo se gli urti sembrano diversi dal
vero. `wedgeRise`: altezza del cuneo del campo della gara (1–3 cm).

## Simulazione e arbitro

`basicTimeStep` (4 ms) non va cambiato se non serve: kicker e dribbler sono tarati a 4 ms.
`randomSeed` e `noiseSeed`: stesso seme, stessa partita. Arbitro: `--half`, `--lop-time`.
`USB_PORT_BASE` (`scripts/flash.py`): le porte TCP dei Serial Monitor sul campo di prova (8651-8654);
si cambia solo se un altro programma del computer le usa già.

## Le tre prove registrate

Stesso codice sul robot e in simulazione: `sketches/prova_taratura`.

**Preparazione**: moquette piana, niente intorno; robot fermo, palla **1,5 m davanti**.
Dopo 2 s lo sketch fa da solo:

| Prova | Cosa fa | Cosa misura |
|---|---|---|
| 1 rettilineo | avanti a duty 0,4 per 0,8 s, stop 0,7 s, indietro, stop | velocità, accelerazione, frenata (encoder, gyro) |
| 2 rotazione | sinistra a duty 0,15 per 1 s, stop, destra, stop | velocità di rotazione, heading e gyro |
| 3 palla | avanti a duty 0,12 verso la palla finché è in bocca | curva IR per distanza, barriera della bocca |

Stampa una riga `CSV,...` ogni 10 ms sul seriale.

Il modo più comodo è la scheda **Taratura** dell'app: esegue le prove in simulazione con la
configurazione del robot scelta, carica il file del robot vero e mostra il confronto in una
tabella (verde ok, rosso da tarare) con il grafico sim/vero di ogni colonna. Se una colonna non
torna, cambia il valore nella scheda Robot, salva e rifai le prove. Da terminale:

1. **Robot vero**: carica lo sketch, apri il monitor seriale a 115200, salva tutto in un
   file (es. `prova_vera.csv`; le righe che non iniziano con `CSV,` vengono ignorate).
2. **Simulazione**: `make build`, poi `python3 scripts/run_trial.py` → `logs/prova_sim.csv`.
3. **Confronto**:
   ```sh
   python3 scripts/compare_runs.py logs/prova_sim.csv prova_vera.csv --aligned logs/confronto.csv
   ```
   Per ogni prova e colonna: RMSE, errore massimo, RMSE diviso l'escursione del vero; sopra
   0,15 → "da tarare". `logs/confronto.csv` mette i due andamenti affiancati: aprilo in un
   foglio di calcolo e fai il grafico di `enc0_sim` e `enc0_real`, ecc.

Cosa toccare se una colonna non torna:

| Colonna | Prova | Knob da guardare |
|---|---|---|
| `enc*` | 1, 2 | `motorNoLoadSpeed`, `motorFrictionTorque`, `motorRotorInertia`, `mass`, `wheelRadius`, `encoderCountsPerTurn` |
| `heading`, `gyro` | 2 | `wheelDistance`, `wheelCarpetFriction`, `imuDrift` |
| `ir_max` | 3 | `irRange`, `irSoftness`, `irResponseGains` |
| `ir_angle` | 3 | `irSensorAngles`, `irResponseGains` |
| `line_max` | tutte | `lineSensorRange`, `CARPET`, `lineSensorHeight` |
| `us*` | tutte | `ultrasonicAperture`, `ultrasonicHeight` |
| `mouth` | 3 | `mouthDepth` |
| `battery` | tutte | `batteryVoltage`, `batteryDropPerMinute` |

Ripeti finché le colonne importanti sono "ok". Conviene tenere i file delle prove vere nel
repo (es. `docs/prove/`) per rifare il confronto dopo ogni cambio.
