# Specifica tecnica — I.C.A.RO Soccer Sim

Fonte di verità per misure e comportamenti. Regolamento ufficiale 2027 copiato in
`docs/regolamento/` (repo `robocup-junior/soccer-rules`, commit `e98fe75`, 16 dicembre 2026).
Quando implementi una regola, cita la sezione di questo file nel codice o nel PR.

Valori marcati **[knob]** sono parametri di calibrazione: vanno esposti come campi PROTO
(o costanti in un solo file) perché verranno tarati sul robot vero. Elenco completo con i
valori attuali: `docs/KNOBS.md` (generato da `scripts/knobs.py`); come misurarli:
`docs/TARATURA.md`.

## 1. Convenzioni

- Webots **R2027a** esatto. Coordinate ENU, unità SI (m, kg, s, rad).
- Origine mondo: centro del campo, quota della moquette. **+X** lungo il lato lungo,
  verso la porta **blu**; porta **gialla** a −X. **+Z** in alto.
- Frame robot: +X avanti (direzione del kicker), +Y sinistra, +Z alto.
- Angoli esposti al firmware: gradi, antiorari positivi, 0 = avanti (stile Arduino/BNO055).

## 2. Campo (Soccer Infrared 2027)

| Elemento | Valore |
|---|---|
| Interno muri (totale) | 243 × 182 cm (X × Y) |
| Campo di gioco | 219 × 158 cm, la linea bianca fa parte del campo |
| Linea bianca | 2,0 cm (±10%), bordo esterno a 12 cm dal muro |
| Area esterna | 12 cm oltre la linea |
| Cuneo lungo i muri | base 10 cm, salita 2 cm ±10% **[knob]** verso il muro. Non dentro le porte: lungo i lati corti va dall'angolo al fianco esterno della porta, dietro la porta il pavimento è piatto. Agli angoli tagli a 45° (vedi disegno) |
| Muri | alti 22 cm (il regolamento ammette da 22 a 25), nero opaco, spessore libero (2 cm, fuori dai 243 × 182) |
| Porte | interno 60 cm (Y) × 10 cm (Z) × 7,4 cm (X), a scatola con tetto. Il 2027 disegna porte nuove profonde 4,2 cm e ammette quelle esistenti da 7,4: qui restano da 7,4, le più comuni. Pali sulla linea bianca con la linea dentro la porta (guida di costruzione e disegno): bocca sul bordo interno della linea, a \|x\| = 107,5 cm, fondo interno a 114,9 cm. Pannelli spessi 1 cm (non nel regolamento). Interno giallo (−X) / blu (+X) opaco, blu più chiaro del nero; esterno nero come i muri |
| Gol | la palla tocca la parete di fondo della porta |
| Aree di rigore | 80 cm (Y) × 25 cm (X) davanti a ogni porta, angoli anteriori raccordati R 15 cm, linea bianca 2 cm che fa parte dell'area. Misurato sul disegno: i 25 cm partono dal bordo interno della linea di confine, quindi il bordo esterno della linea dell'area è a \|x\| = 82,5 cm; raccordi concentrici R 15 (esterno) e R 13 (interno) |
| Linee della spinta | una per area: linea nera sottile (3 mm, come il cerchio) che segue la forma dell'area 5 cm dentro il bordo esterno della sua linea, quindi davanti a \|x\| = 87,5 cm, ai lati a \|y\| = 35 cm, raccordi R 10, fino alla linea bianca di confine |
| Cerchio centrale | Ø 60 cm (al centro della linea), linea nera sottile da 3 mm (spessore non nel regolamento; solo guida, non deve disturbare i sensori di linea più del reale) |
| Punti neutri | 5, Ø 1 cm neri: centro + 4 a (±64,5, ±40) cm. Testo: "45 cm dal lato corto, allineati ai lati delle aree"; il disegno quota 40 cm dalla linea laterale. Differenza ≤ 1 cm, non critica. Misurati sul disegno: (±64,5, ±39,0) cm, cioè allineati al centro della linea laterale dell'area |
| Moquette | verde (tonalità variabile per evento) **[knob]**: colore, attrito, attrito di rotolamento |

Disegno quotato: `docs/regolamento/SoccerField_2027_drawing_colour.png`.

Implementazione suggerita: PROTO `protos/RCJInfraredField.proto`. Linee e punti in una
texture generata da script Python stdlib (`scripts/gen_field_texture.py`, PNG scritto con
`zlib`), almeno 2 mm/pixel. I sensori di linea leggono il colore della texture (§4.2).

Implementazione (fase 1):
- Texture `protos/textures/rcj_field.png` 2048 × 1024 px sull'interno muri, cioè 1,19 × 1,78
  mm/pixel: Webots avvisa se i lati non sono potenze di 2. Il verde della moquette sta solo in
  `scripts/gen_field_texture.py` (`CARPET`), che scrive anche `rcj_carpet.png` per i cunei.
  Dopo una modifica: `python3 scripts/gen_field_texture.py` e commit dei due PNG.
- Il pavimento è un `Plane` e fa anche da bounding object (Webots legge il colore per i
  sensori infra-red solo da una texture su `Plane`).
- Cunei: lastre `Box` inclinate; dove si sovrappongono agli angoli formano il taglio a 45°.
- Campi PROTO: `wedgeRise` **[knob]**, `yellowGoalColor`, `blueGoalColor`, `wallColor`.
- Materiali di contatto per `WorldInfo.contactProperties`: `carpet` (pavimento e cunei),
  `wall`, `goal`.
- Pavimento della sala (fase 21, campo `hallFloor`, acceso di default): parquet 16 × 12 m
  sotto la base del campo (z = −2,1 cm), texture di 1 m ripetuta
  (`protos/textures/hall_floor.png`, da `scripts/gen_textures.py`). Solo per l'occhio: niente
  fisica, e i robot non lo vedono perché sta oltre i muri alti 22 cm (la camera e lo specchio
  non li superano).
- Ogni parte è un `Solid` statico con nome DEF (`WALL_PX`, `BLUE_GOAL_BACK`, `WEDGE_PX_PY`…),
  leggibile da un supervisor con `getFromProtoDef`.

## 3. Palla IR (v2, open source `robocup-junior/ir-golf-ball`)

| Dato | Valore |
|---|---|
| Diametro | 42,7 mm (r = 0,02135 m) |
| Massa | 57,95 g |
| Inerzia | 8866 g·mm², k = I/(m r²) = 0,34 (guscio + elettronica, non sfera piena) |
| Baricentro | spostato 0,386 mm dal centro **[knob]**, default 0 |
| Superficie | PCTG liscio: attrito con moquette, gomma, silicone **[knob]** |
| Colore | arancione (regolamento: la palla IR è "also orange"), campo `color` di `IRBall`: le camere la vedono |
| Emissione | IR 920–960 nm, portante 40 kHz, modulazione a gradini 1,2 kHz (periodo 833 µs) |

Modulazione (regolamento palla): 8 impulsi a intensità piena, poi 4 a 1/4, 4 a 1/16,
4 a 1/64, poi pausa di circa 346 µs. Ogni gruppo di impulsi dura circa 25 µs × n.
Per questo un ricevitore TSSP vede un impulso più lungo quando la palla è più vicina:
la durata è una funzione **a gradini del logaritmo dell'intensità**.

Implementazione suggerita: la palla è un `Robot` (come in rcj-soccersim) con un `Emitter`
`type "infra-red"` omnidirezionale che invia un pacchetto a ogni passo. In Webots il segnale
infra-red viene bloccato da qualunque Solid con bounding object (occlusione gratis, anche
da altri robot) ma non dal corpo del robot ricevente.

Implementazione (fase 2):
- `protos/IRBall.proto`: `Robot` con `Emitter` `infra-red` omnidirezionale (canale
  `irChannel`), controller `controllers/ir_ball` che invia un pacchetto a ogni passo.
  Inerzia isotropa 8866 g·mm², campo `centerOfMassOffset` **[knob]**. Materiale `ball`.
- `protos/RCJWorldInfo.proto`: il `WorldInfo` di tutti i mondi. Contiene `basicTimeStep`,
  `randomSeed` e i knob di contatto della palla: `ballCarpetFriction` (0,5),
  `ballRollingFriction` (0,0011 m), `ballCarpetBounce` (0,2), `ballWallFriction` (0,3),
  `ballWallBounce` (0,6, vale anche per le porte). Tutti **[knob]**, da tarare (fase 9).
- Attrito di rotolamento: è il `rho` di ODE, una coppia ρ·N contro il rotolamento, quindi
  una lunghezza. ρ / r è il coefficiente di resistenza al rotolamento c_rr (default 0,05).
  Una palla che rotola a velocità v su moquette piana si ferma dopo
  **d = v² (1 + k) r / (2 ρ g)**: 1,32 m a 1 m/s con i default. Misura sul vero: palla
  lasciata da una rampa alta h, distanza d percorsa in piano → c_rr ≈ h / d.
- Una palla lanciata senza rotazione prima striscia e poi rotola a v / (1 + k) ≈ 0,75 v.

## 4. Robot (Soccer Infrared 2027)

Limiti di regolamento (devono essere verificati da un test):
- entra in un cilindro Ø 22,0 cm, altezza ≤ 22,0 cm, massa ≤ 1500 g;
- zona di cattura ≤ 1,5 cm (la palla non entra nell'inviluppo convesso più di 15 mm);
- niente componenti che emettono IR (niente ToF, LiDAR, LED IR) → i sensori di linea del
  robot vero usano luce visibile;
- non arancione, giallo o blu.

Default del modello (da sostituire con le misure del nostro robot) **[knob]**:
Ø 21,7 cm, massa 1450 g, baricentro basso, altezza 15 cm.

PROTO `protos/IcaroRobot.proto`, tutto parametrico.

Aspetto e ordine dei nodi (fase 21; la fisica, cioè il `boundingObject` di 12 scatole, non
cambia):
- Corpo: due mesh `IndexedFaceSet` invece di 12 scatole. La parte bassa (davanti alla
  bocca) è trasparente come prima, la parte alta è il prisma a 12 lati.
- Piano di sopra: una fascia del colore della squadra (`teamColor`) sul bordo, un disco con il
  numero del robot (`robotNumber`; texture `robot_number_1.png` e `_2.png`, da
  `scripts/gen_textures.py`, moltiplicate per `teamColor`) leggibile da dietro, e una freccia
  bianca verso il davanti.
- Ogni raggio dei sensori di linea (64 ogni 4 ms in una partita) prova tutti i figli diretti
  del `Robot` che contengono una forma (`WbNodeUtilities::findIntersectingShape` in Webots
  R2027a). Per questo i dispositivi senza forma (ricevitori, emettitore, sensori di linea, a
  ultrasuoni, della bocca, IMU) stanno in nodi `Pose` e le parti del piano di sopra in una
  `Pose` sola. `tests/unit/test_scene_looks.py` controlla che resti così: rimettere un sensore
  direttamente nel `Robot` rende la simulazione più lenta senza altri segni.

### 4.1 Trazione

- Numero di ruote omni e angoli **configurabili** (3 a 120°, 4 a 45/135/225/315°, o lista
  libera). Raggio ruota, distanza dal centro **[knob]**.
- Modello ruota omni: attrito asimmetrico (`ContactProperties.coulombFriction` a 2 valori,
  solo Box/Plane/Cylinder) come nello youBot di Webots, oppure rulli veri. Riferimento:
  sample Webots `projects/samples/howto/omni_wheels/worlds/omni_wheels.wbt`.
  Scegliere con un test che misura: slittamento laterale, velocità massima, drift di rotta.
- Motore DC con riduttore, default **ServoCity 638260**: 730 rpm a vuoto @ 12 V
  (ω₀ = 76,4 rad/s), coppia di stallo 0,196 N·m, corrente stallo 4,9 A, a vuoto 0,19 A,
  rapporto 16,44:1, massa 82 g. Scheda completa nel repo del robot
  (`Motore_Servocity_638260.md`).
- Il firmware comanda il **duty PWM** (−1…1), non la velocità. Modello in coppia a ogni
  passo: τ = τ_stall · (d · V_batt / V_nom) − (τ_stall / ω₀) · ω, con ω dal PositionSensor.
  Limiti di coppia e attrito interno **[knob]**.
- Encoder opzionali (PositionSensor) con risoluzione **[knob]**.

Implementazione (fase 3):
- `protos/IcaroRobot.proto`: tutti i numeri sono campi (knob): `wheelAngles` (default
  `[45 135 225 315]`, con `[60 180 300]` sono 3 ruote), `wheelRadius` 2,5 cm,
  `wheelDistance` 8,5 cm, `mass` 1,45 kg, `bodyRadius`, `bodyHeight`, `centerOfMassHeight`,
  motore (`motorStallTorque`, `motorNoLoadSpeed`, `motorNominalVoltage`, `motorMaxTorque`,
  `motorFrictionTorque`, `motorRotorInertia`), `encoderCountsPerTurn`, `batteryVoltage`.
  Il PROTO scrive i parametri per il controller in `Robot.customData` (non toccarlo a mano).
  Dispositivi: `motor i`, `encoder i`. Campo `extensionSlot` per sensori o dispositivi extra.
- Ruote omni: **attrito asimmetrico** (scelto rispetto ai rulli veri: stabile a 4 ms e
  leggero per 4 robot in tempo reale; `test_drive` misura velocità entro l'1% della
  cinematica ideale e deriva nulla). Materiale `omni wheel`, knob in `RCJWorldInfo`:
  `wheelCarpetFriction` (1,0, lungo il rotolamento) e `wheelLateralFriction` (0, lungo
  l'asse). Attenzione all'ordine in Webots R2027a: sul fianco di un `Cylinder` la prima
  direzione d'attrito è l'asse del cilindro, e con tre valori il terzo (della moquette)
  si somma agli altri due, quindi resta 0 (`WbSimulationCluster.cpp`).
- Il cilindro di contatto della ruota è largo 4 mm anche se la ruota disegnata è 2 cm: una
  ruota omni vera tocca con un rullo solo; un cilindro largo tocca con i due bordi, che
  strisciano uno contro l'altro quando il robot ruota (−10% di velocità di rotazione).
- Modello motore in `libraries/sim_models/dc_motor.h` (test in `make unit`), applicato da
  `hal_webots.cpp` a ogni passo in controllo di coppia con ω misurata dal PositionSensor.
  L'inerzia del rotore vista alla ruota (`motorRotorInertia`, 5·10⁻⁵ kg·m², stima per un
  motore da 28 mm × 16,44²) rende stabile il modello anche a ruota sollevata.
- Convenzione: duty positivo = la ruota spinge il robot in senso antiorario; tutti i motori
  a +d = rotazione a sinistra sul posto. Cinematica in `libraries/icaro_common/omni.h`.
- Velocità con duty 0,5 e 12 V: 1,35 m/s avanti e di lato con 4 ruote, 1,10 m/s avanti e
  0,95 m/s di lato con 3 ruote, 11,2 rad/s in rotazione. Costante di tempo circa 0,2 s.

- **Massa, baricentro e inerzia dai pezzi** (fase 37): la distinta `pezzi` di `robots/<nome>.json`
  (`scripts/parts.py`) dà `mass`, `centerOfMassX/Y/Height` e `bodyInertia` (6 numeri attorno al
  baricentro, come `inertiaMatrix` di Webots). Ogni pezzo è un parallelepipedo omogeneo; senza
  misure, un cubetto di 2 cm. Ruote, pistone del kicker, rullo del dribbler e camera omni sono
  corpi a parte (`wheelMass`…) e si sommano da soli. Senza distinta il corpo resta il cilindro pieno
  di sempre. Mondo `test_parts`: due corpi che differiscono di 0,001 kg·m² girano come devono.

### 4.2 Sensori

| Sensore | Modello reale | Implementazione Webots | Uscita firmware |
|---|---|---|---|
| Anello IR | N × TSSP58038 (default 16, equidistanti, raggio 9 cm) **[knob]** | Un `Receiver` `infra-red` al centro: direzione + intensità s = 1/r². Per ogni sensore: risposta angolare (tabella **[knob]**) × s → durata impulso con la scala a gradini del §3 + rumore | durata impulso in µs (0…≈500) per sensore |
| Sensori di linea | fotodiodi/fototransistor con LED visibile, sotto il robot | `DistanceSensor` `type "infra-red"` verso il basso: in Webots il valore dipende dal rosso della texture (verde basso, bianco alto). È solo il meccanismo di simulazione | `analogRead` 0…1023 per sensore |
| IMU | BNO055 o simile | `InertialUnit` + `Gyro` + `Accelerometer`, rumore e deriva di yaw **[knob]** | heading in gradi, velocità angolare; con i pin, i registri della BNO055 su I2C (§5) |
| Ultrasuoni | 4 × sonar (dietro/lati/avanti) **[knob]** | `DistanceSensor` `type "sonar"`, apertura e rumore **[knob]** | distanza in cm |
| Palla in bocca | barriera a luce visibile o micro-switch | `DistanceSensor` corto nella bocca | bool o analogico |
| Camera frontale (opzionale) | camera qualsiasi | `Camera` | immagine (`cameraPixel`, §6bis) |
| Camera omnidirezionale (opzionale) | OpenMV che guarda in alto uno specchio (§4.5) | 6 `Camera` + 6 `RangeFinder` intorno allo specchio, ottica e sensore simulati, script OpenMV vero | byte su `Serial1` (§4.4) |
| Pulsante start / LED | | segnale dell'arbitro / `LED` | bool |
| Batteria | LiPo 3S/4S | costante o curva di scarica **[knob]** | tensione |

Nota ponytail sul Receiver unico: l'occlusione vale per tutto l'anello, non per singolo
sensore. Se servirà, passare a un Receiver per sensore.

Implementazione (fase 4), tutti i numeri sono campi di `IcaroRobot` (knob):
- **Anello IR** (`libraries/sim_models/ir_ring.h`): dal Receiver al centro si ricava la
  posizione della palla (direzione × 1/√intensità); per ogni sensore si calcolano distanza e
  angolo veri dalla sua posizione sull'anello, guadagno dalla tabella
  `irResponseAngles`/`irResponseGains` (TSSP: 1 a 0°, 0,5 a 60°, 0 a 90°), intensità =
  guadagno / d². Soglia: il gruppo a piena potenza si vede fino a `irRange` (3 m) davanti.
  Impulso = 200 µs (piena) + 100 (1/4) + 100 (1/16) + 100 (1/64) per ogni gruppo sopra
  soglia, con gradini morbidi larghi `irSoftness` ottave e rumore `irNoise` (5 µs). Con i
  default, palla davanti: 500 µs entro ~30 cm, ~420 a 50 cm, 300 a 1 m, 200 a 2 m, ~120 a
  3 m, 0 oltre ~3,5 m. L'occlusione la fa Webots: blocca ogni Solid con bounding object
  tranne la palla e il robot che riceve.
- **Linea**: `DistanceSensor` `infra-red` verso il basso. Webots divide la distanza per
  0,8 · rosso · (1 − 0,5 · roughness) + 0,2 (`WbDistanceSensor.cpp`); la tabella lineare
  `1023 · (1 − d / lineSensorRange)` dà, a 5 mm dalla moquette opaca, circa 350 sul verde
  e 700–730 sul bianco. Soglia consigliata 512. Rumore relativo `lineSensorNoise` (2%).
- **IMU**: `InertialUnit` + `Gyro`; heading 0…360° antiorario, 0 = direzione a
  `halBegin()` o a `resetHeading()`, deriva `imuDrift` (0,5°/min) e rumore 0,2°; gyro in
  °/s con rumore 0,5 °/s (`libraries/sim_models/imu.h`). L'`Accelerometer` serve solo alla
  BNO055 degli sketch con i pin (§5).
- **Ultrasuoni**: `DistanceSensor` `sonar` a 10 cm d'altezza sul bordo, 5 raggi in un cono
  di 30°, uscita in cm, 400 cm se non c'è eco. Webots scarta le eco con incidenza oltre
  22,5° (pareti molto inclinate o pavimento).
- **Palla in bocca**: raggio corto davanti all'altezza del centro della palla; vero se la
  palla è entro `mouthThreshold` (1 cm). La bocca vera arriva in fase 6.
- **Batteria**: `batteryVoltage` meno `batteryDropPerMinute` × minuti; la vedono anche i
  motori.
- Rumore deterministico (`libraries/sim_models/noise.h`, seme `noiseSeed`): stesso seme,
  stessa partita anche tra macOS e Linux; la sequenza di rumore è la stessa anche su Windows
  (`tests/unit/test_noise.cpp` ne fissa il primo valore e gira anche nella CI Windows).

#### Elettrica (fase 35)

Tutti i campi nuovi valgono 0 (o vuoto) nel robot standard: senza misure il robot resta quello di
prima, con la stessa partita byte per byte a parità di seme.

- **Batteria** (`libraries/sim_models/battery.h`): tensione a vuoto = `batteryVoltage`, meno
  `batteryDropPerMinute`, meno la parte di carica usata tra `batteryVoltage` e
  `batteryEmptyVoltage` (retta su `batteryCapacity`, Ah). Ai morsetti si toglie `batteryResistance`
  (Ω: celle, cavi, connettori e interruttore insieme) per la corrente. Corrente e tensione
  dipendono l'una dall'altra: si risolvono insieme a ogni passo, per bisezione. Carica finita =
  0 V: il robot si ferma.
- **Correnti** (`dc_motor.h`): il motore prende I = (d · V_batt / V_nom − ω / ω₀) · I_stallo
  (`motorStallCurrent`, 4,9 A per il motore di default; `dribblerStallCurrent` per il dribbler) entro
  il limite del driver; con il PWM la batteria vede |d| · I. Si aggiunge `electronicsCurrent`
  (scheda, sensori, camera). I motori che frenano non ricaricano la batteria.
- **Motori diversi** (`motor_gains.h`): `motorGains` moltiplica la forza di ogni ruota (misurata),
  `motorTolerance` la estrae dal seme (deviazione standard relativa).
- Nella telemetria `motorN_current`, `battery_current` (A) e `battery_used_mah`; gli stessi nei dati
  dal vivo. Scelta di modello: all'intervallo l'arbitro riavvia i programmi e la carica usata
  riparte da zero, come con una batteria cambiata.
- Mondo `test_electrics`: con 0,2 Ω la partenza scende a 9,93 V come dice la legge di Ohm e il robot
  fa meno strada; con una ruota all'85% gira da solo di circa 24° in 2 m.

### 4.3 Attuatori della palla

- **Kicker**: solenoide con piastra, `SliderJoint` + `LinearMotor`. Impulso di forza,
  tempo di ricarica del condensatore **[knob]**. Test del regolamento: tiro verticale
  che non supera 100 cm (sotto, "Test kicker 2027").
- **Dribbler**: rullo in silicone Ø 12–15 mm che dà backspin, `HingeJoint` +
  `RotationalMotor`, attrito rullo–palla **[knob]**. Deve restare legale: la palla deve
  poter essere presa dagli avversari e continuare a girare.

Implementazione (fase 6), knob come campi di `IcaroRobot` e `RCJWorldInfo`:
- **Corpo e bocca**: il corpo è un prisma a 12 lati (vertici sul cerchio di Ø 21,7 cm) fatto
  di box, così la bocca si può ricavare nella faccia frontale: una fessura dritta larga
  palla + 3 mm, dal pavimento a `mouthHeight` (5 cm), profonda `mouthDepth` (14 mm ≤ 15 mm
  del regolamento) dalla linea che chiude l'inviluppo convesso. Le pareti dritte spingono la
  palla di lato invece che fuori.
- **Kicker**: piastra su `SliderJoint` con `LinearMotor` in forza: `kick(p)` spinge con
  p × `kickerForce` per `kickerPulse` (20 ms), poi la molla di ritorno; `kickerReady()`
  torna vero dopo `kickerRecharge` (2 s). Il colpo vero (1-2 cm in circa 5 ms) è più corto
  di un passo da 4 ms: con corsa e massa vere la piastra attraversa la palla in un passo.
  Per questo `kickerStroke` è una corsa *efficace* di 3,5 cm e `kickerMass` 120 g; si tara
  `kickerForce` (110 N) sulla velocità della palla misurata. Con i default: 3,1 m/s a
  potenza 0,3, 4,5 a 0,6, 6,1 a piena potenza.
- **Test kicker 2027** (`test_kicker`): robot sulla schiena con il kicker in su, palla nella
  zona di cattura, tiro in verticale; la palla non deve salire oltre 100 cm da terra. Con i
  default sale a 90 cm a potenza 0,3 (passa, con poco margine) e a 315 cm a piena potenza (non
  passa): gli sketch di esempio tirano a 0,3.
- **Dribbler**: rullo Ø 14 mm sopra la palla, a 55° sopra il centro, che la preme di
  `dribblerSqueeze` (1,5 mm); motore DC come le ruote; positivo = backspin. Contatto
  palla-rullo morbido (softCFM 0,01, silicone) con attrito `ballDribblerFriction` (1,5). La
  palla resta presa grazie al backspin: la moquette la spinge contro il robot. Con i default
  il robot gira di 180° con la palla a circa 1 rad/s; più veloce la perde (il regolamento
  vieta di avvolgerla: entra al massimo 15 mm, quindi la tiene solo il rullo).
- `ballRobotBounce` 0,1 (paraurti) e `ballKickerBounce` 0,5.

### 4.4 Porte seriali (UART)

- Lo sketch ha `Serial` (la console) e `Serial1`…`Serial8` come le schede con più seriali:
  `begin(baud)`, `available`, `read`, `peek`, `readBytes`, `readBytesUntil`,
  `readStringUntil`, `write`, `print` (`libraries/arduino_sim/Arduino.h`).
- Modello della linea in `libraries/sim_models/uart.h` (puro C++, deterministico): 8N1, cioè
  10 bit per byte sul filo; i byte di una scrittura partono uno dopo l'altro al baud; chi
  riceve li tiene in un buffer piccolo (64 byte come il core Arduino, per la camera
  `omniUartBuffer` **[knob]**) e perde quelli che lo trovano pieno; con baud diversi ai due
  capi (oltre circa il 4% di differenza) i byte arrivano storpiati.
- Oggi sulle porte c'è un solo dispositivo: la camera omnidirezionale, sulla porta
  `omniUartPort` (1 = `Serial1`). Telemetria: `uart_rx` (byte ricevuti) e `uart_dropped`
  (persi perché il buffer era pieno).

### 4.5 Camera omnidirezionale

Il robot vero ha una **OpenMV** sulla piastra in alto che guarda in su verso uno **specchio**
(tornito, conico, iperbolico...) tenuto da un tubo o cono di plastica trasparente; lo script
MicroPython della camera manda allo sketch, su una seriale, cosa vede. In simulazione gira
**lo stesso script** della camera vera e lo stesso sketch. Si accende con
`IcaroRobot { omniCamera TRUE }`; tutti i numeri sono campi `omni*` del PROTO **[knob]**
(elenco con i default in `docs/KNOBS.md`, gruppo "Camera omnidirezionale"). Stato e storia
del lavoro in `docs/CAMERA_OMNI.md`.

Catena:
```
IcaroRobot { omniCamera TRUE ... }      customData "omni_*=..." (lo scrive il PROTO)
hal_webots.cpp → omni_camera.cpp        (libraries/icaro_hal/)
  ├─ 6 Camera + 6 RangeFinder a 90° al centro dello specchio ("omni env/depth 0..5")
  ├─ ottica: un raggio (o più) per pixel   (libraries/sim_models/omni_optics.h, cube_env.h)
  ├─ sensore: luce → immagine RGB565      (libraries/sim_models/omni_sensor.h)
  ├─ script: python runner.py --script openmv/<nome>/main.py   (libraries/openmv_sim/)
  │   processo figlio in lockstep con il controller (protocol.py)
  └─ UART(3) dello script → Serial<omniUartPort> dello sketch, coi tempi del baud (§4.4)
```

- **Fisica** (campi del PROTO): modello OpenMV (`omniCameraModel`: H7 con OV7725 di
  default, H7 Plus, RT1062, Cam M7; sensori, fps e velocità del processore in
  `libraries/openmv_sim/models.py`); obiettivo (campo visivo, rettilineo o fisheye,
  distorsione k1 k2, messa a fuoco e apertura, vignettatura); posizione e inclinazione della
  camera; specchio (`omniMirrorShape`: iperbole, cono, sfera, parabola o profilo misurato
  `omniMirrorProfile` in coppie r z; diametro, distanza, disallineamento, riflettanza per
  colore, finitura tornito/lucido/spazzolato/stampato/pellicola con rugosità e righe, sporco,
  graffi); supporto (`omniSupport`: tubo, cono, colonnine o nessuno; diametri, spessore,
  indice di rifrazione, colore, sporco). Massa di camera, specchio e supporto `omniMass`
  (parte di `mass`).
- **Ottica** (`omni_optics.h`): per ogni pixel i raggi dell'obiettivo vanno allo specchio e
  attraverso il supporto (rifrazione, perdite di Fresnel, riflessi fantasma delle lampade,
  tinta, sporco). `cube_env.h` colora i raggi dalle 6 viste (`omniEnvResolution` px per lato,
  0 = 192) correggendo la parallasse con la profondità (`omniParallax`).
- **Sensore** (`omni_sensor.h`): esposizione, guadagno e bilanciamento del bianco automatici
  o fissi, rolling shutter e mosso dalla rotazione, sfarfallio delle lampade (§4.6), rumore
  (shot, lettura, pattern fisso), pixel caldi, bloom, gamma, RGB565 o grigi. Le impostazioni
  arrivano dallo script (`sensor.set_auto_gain`, `set_framesize`...).
- **Script** (`libraries/openmv_sim/`): CPython esegue il `main.py` della OpenMV con i moduli
  `sensor`, `image`, `time`, `pyb`/`machine` (UART, LED) simulati. Ciò che non è simulato dà
  un errore che lo dice (`NotSimulatedError`), mai un risultato diverso in silenzio. Il tempo
  dello script è virtuale e deterministico: un costo per funzione immagine e per riga di
  Python, costanti in `models.py` (unico posto) **[knob]**. Stesso seme e stessa scena,
  stessi byte. `omniScript` vuoto = `icaro_base`; un nome = `openmv/<nome>/main.py`. Nelle
  configurazioni `robots/*.json` lo script non si salva: lo scelgono la partita o la prova.
- **Esempi** in `openmv/`: `icaro_base` (palla, porte e un ostacolo; pacchetto di 21 byte su
  UART(3) a 115200: `A5 5A | seq | flag (bit 0 palla, 1 porta gialla, 2 porta blu,
  3 ostacolo) | 4 × (i16 angolo in 0,1°, u16 distanza in mm) | checksum = somma dei byte
  2…19 & 255`), `polare` (stesso pacchetto con `linpolar`), `linee_posizione` (posizione
  dalle porte e linea più vicina, testo `"P x y heading line_angle line_cm\n"`, 999 =
  sconosciuto), `minimo` (una soglia sola, per imparare), `taratura_distanze` (raggio in
  pixel della palla, per la tabella delle distanze). Lo sketch `esempio_camera` legge il
  pacchetto con `icaro::OmniLink` (`libraries/icaro_common/omni_link.h`, compila anche per il
  robot vero).
- **Geometria dell'immagine** (robot di default, QVGA 320 × 240): centro (160, 120), anello
  dello specchio da 0,7 a 105,6 px di raggio; vede il pavimento fino all'orizzonte. Il corpo
  del robot copre r < ~58 px, cioè il pavimento entro ~35 cm: lì palla e porte spariscono
  (**zona cieca**). Angolo nell'immagine = atan2(x − cx, cy − y), antiorario positivo, 0 =
  davanti al robot. La tabella raggio → distanza di `icaro_base` vale per la palla; per porte
  e robot, più alti, le distanze vengono lunghe.
- **File in `logs/`** (`<robot>` = nome del robot con i caratteri diversi da lettere, cifre,
  `-` e `_` cambiati in `_`): `omni_<robot>.bmp` (framebuffer con i disegni dello script,
  riscritto ogni 0,2 s di tempo reale), `omni_<robot>.json` (4 volte per secondo simulato:
  fps, ritardo, fotogrammi, byte mandati e persi, print, ultimi 96 byte), `omni_<robot>.snap`
  (se compare, la camera salva `omni_<robot>_raw.bmp`, l'ultimo fotogramma senza disegni, e
  lo cancella). Ogni `print` dello script esce in console come `[camera <robot>] testo`; un
  errore esce con riga e messaggio e la camera smette di mandare dati, come quella vera.
  Telemetria: `omni_fps`, `omni_latency_ms`, `uart_rx`, `uart_dropped`.
- **Senza Webots**: `runner.py --offline FOTO... --script ... --frames N [--out CARTELLA]
  [--last-frame]` fa girare lo script su foto BMP/PPM/PGM (anche della camera vera) e stampa
  una riga JSON per evento (`print`, `uart`, `frame`, `error`, `done`).
- **Anteprima**: `worlds/omni_preview.wbt` con `controllers/omni_preview` (`controllerArgs`:
  uscita, secondi, posa del robot e della palla) scrive l'immagine e un `.json` con centro,
  anello, decentramento, px per cm a 1 m, fin dove vede, cerchi del pavimento a 25, 50, 100 e
  150 cm e tabella raggio → distanza.
- **App** (`make app`): scheda **Camera** (script, foto, script su una foto con i pacchetti
  decodificati, editor delle soglie LAB con i blob, camera in campo con foto), card
  **Anteprima camera** nella scheda Robot, script della camera per squadra nella Partita.
  Riga di comando: `scripts/match.py --yellow-camera NOME --blue-camera NOME`.
- **Valori LAB in simulazione** (L, A, B), come punto di partenza: palla 51–69 / 20–47 /
  33–54; linea bianca 75–80 / ~0 / 4–6; verde 53 / −35 / 25; robot 24–35 / 0–9 / −6…3; muri
  L 14–21. Sulla camera vera vanno rimisurati (`docs/TARATURA.md`).
- **Limiti**: senza luci la camera vede nero (ogni mondo con la camera ha `Background` e
  `RCJHall`). È lenta: con l'OpenGL software di CI e cloud circa 1/20 del tempo reale
  (`test_omni_striker`, 12,8 s simulati: 4-10 minuti), quindi nelle partite veloci rallenta
  tutto.
- **Test**: C++ `test_omni_optics`, `test_omni_sensor`, `test_omni_setup`, `test_omni`,
  `test_omni_link`, `test_uart`, `test_child_process`; Python `test_openmv_image`,
  `test_openmv_runner`, `test_openmv_examples`, `test_openmv_scripts`, `test_app`; mondi
  `test_omni_env` (viste e ottica), `test_omni_openmv` (catena intera, digest ripetuto),
  `test_omni_striker` (`esempio_camera` segna dalle 4 partenze di `test_striker`); il
  selftest dell'app fa un'anteprima e ci fa girare `icaro_base`.

### 4.6 Sala: luci e pubblico

- `protos/RCJHall.proto`: la luce della sala, una sola `DirectionalLight` (Webots le vuole
  alla radice del mondo). `light`: `"normale"` (la luce di sempre), `"scarsa"`, `"forte"`,
  `"finestra"` (sole basso dal lato della porta blu, con ombre lunghe). `flicker` **[knob]**
  (0 luce ferma … 1; driver LED e neon 0,05–0,3) e `mainsHz` (50 in Europa): le lampade
  pulsano a 2 × `mainsHz`. Webots non disegna lo sfarfallio: lo vede solo la camera
  omnidirezionale (bande, per il rolling shutter), che legge i due campi **dal file del
  mondo** (`libraries/sim_models/hall.h`): un robot non supervisor non può leggere altri
  nodi, quindi un cambio fatto nell'albero della scena vale dopo aver salvato il mondo.
  Tutti i mondi con la luce hanno `RCJHall {}`.
- `protos/RCJAudience.proto`: persone intorno al campo con magliette di 12 colori (anche
  giallo, blu e arancione: il regolamento chiede ai robot di non confondersi). Solo visivo,
  niente fisica; `seed` sceglie chi sta dove. Nel mondo = pubblico presente.
- Dove si scelgono: app (Partita, Anteprima camera, Camera in campo: Luce, Sfarfallio,
  Pubblico) e `scripts/match.py --light {normale,scarsa,forte,finestra} --flicker 0..1
  --audience`. Test: `test_hall` (luci e pubblico), `tests/unit/test_hall.cpp` (lettura dal
  file), `test_knobs.py` (default di `hall.h` = default del PROTO).

## 5. Firmware: stesso codice sul robot e in simulazione

Il codice del robot è Arduino C++ (Teensy / ESP32 / STM32, da decidere).

- `libraries/icaro_hal/icaro_hal.h`: interfaccia unica tra strategia e hardware. Nessun
  header Webots. Funzioni di livello sensore (esempio, da rifinire):
  `irPulseUs(i)`, `lineRead(i)`, `headingDeg()`, `gyroZ()`, `ultrasonicCm(i)`,
  `ballInMouth()`, `setMotor(i, duty)`, `kick(power)`, `kickerReady()`,
  `setDribbler(duty)`, `startSignal()`, `setLed(i, on)`, `batteryVolts()`,
  più `irCount()`, `lineCount()`, angoli di montaggio, ecc.
- `libraries/icaro_hal/hal_webots.cpp`: implementazione per Webots (unico file che include
  Webots). Il robot vero avrà `hal_teensy.cpp` (o altro) nel suo repo.
- `libraries/arduino_sim/Arduino.h`: shim minimo per compilare sketch Arduino: `millis`,
  `micros`, `delay` (che fa avanzare la simulazione), `Serial.print/println` su stdout,
  `constrain`, `map`, `min/max`, `PI`, tipi interi. Con la scheda generica niente pin; con
  una scheda vera (Teensy 4.1 o 4.0) anche i pin: "Implementazione (fase 12)" qui sotto.
- Ciclo: `setup()` una volta, poi `loop()` a ogni passo di simulazione. `basicTimeStep`
  **[knob]** (default 4 ms = 250 Hz). `delay(ms)` avanza di ms.
- Uno sketch = un controller Webots: `controllers/<nome>/Makefile` sottile che compila
  `sketches/<nome>/` + `icaro_hal` + `arduino_sim`.
- Libreria comune opzionale per tutti gli sketch (angolo palla dall'anello IR, vettore di
  fuga dalla linea, cinematica omni): testabile senza Webots.

Implementazione (fase 5):
- `libraries/arduino_sim/`: `Arduino.h` (tempo, `Serial` su console, `constrain`, `map`,
  `min`/`max`, `random` deterministico, `String` ridotta; niente pin), `arduino_sim.cpp` e
  `arduino_main.cpp` (`main`: `halBegin`, `setup`, poi `loop` a ogni passo). `delay(ms)`
  avanza la simulazione di passi interi; `delayMicroseconds` si accumula e avanza di un
  passo quando arriva a 4 ms.
- Uno sketch = `sketches/<nome>/<nome>.ino` (più eventuali `.cpp`/`.h`), include
  `<icaro_hal.h>` e `<icaro_common.h>` come nell'IDE Arduino. Controller: due file,
  `controllers/<nome>/Makefile` (`SKETCH = <nome>` e `include ../../libraries/arduino_sim/sketch.mk`)
  e `controllers/<nome>/<nome>.cpp` (include `Arduino.h` e il `.ino`).
- `make unit` compila ogni sketch senza Webots (solo sintassi, con `-Wall -Wextra
  -Werror`) e `tests/unit/test_firmware_portability.py` vieta gli header Webots in
  `sketches/`, `icaro_hal.h`, `icaro_common` e `Arduino.h`.
- `sketches/esempio_attaccante`: posizione stimata dagli ultrasuoni, rotazione verso la
  porta, avvicinamento girando intorno alla palla, dribbler acceso quando la palla è vicina
  davanti, tiro a potenza 0,3 con la palla in bocca e la porta davanti. Regole 2027: si
  tiene lontano dai muri e non entra mai del tutto in un'area (rallenta verso questi
  limiti); la linea bianca si può attraversare e i sensori di linea fanno da rete di
  sicurezza vicino ai muri (anche la fuga dalla linea rispetta i limiti: la linea può essere
  quella di un'area). Posizione: un robot o una porta possono solo *accorciare* una lettura,
  quindi per ogni asse la posizione vera sta tra le stime dei due sonar opposti; i limiti
  frenano usando l'estremo dell'intervallo più vicino al limite, il resto della strategia usa
  la stima più vicina a quella del passo prima (dopo uno stop dell'arbitro: metà campo
  propria, dove si batte il calcio d'inizio). Con un compagno in campo l'attaccante non entra
  nemmeno in parte nella propria area (difesa multipla); il difensore sì, per spazzare.
  Misura (6 partite da 2 × 60 s, semi diversi): da 47 robot fuori per 1 minuto (37 nella
  propria area) a 3, nessuna difesa multipla.
  Limiti noti: una palla ferma contro un muro lungo, in un angolo o dentro un'area spesso
  non la recupera (si arriva alla mancanza di progresso).
- Posizione e limiti stanno in `libraries/icaro_common/field.h` (fase 16: `icaro::FieldPosition`,
  `icaro::limitMotion`, misure e margini in `icaro::FieldGeometry`), comuni a tutti gli esempi.
  Proprio davanti alle porte (|y| < 0,25 m, robot girato meno di mezzo cono) i sonar lungo X
  vedono il fondo delle porte (1,149 m dal centro), non i muri corti: lì la posizione viene
  dal fondo. Contro le aree il centro si ferma `insideMargin` **[knob]** (0,10 m) prima di
  essere del tutto dentro, perché a duty 0,5 (1,35 m/s) il robot corre circa 7 cm oltre un
  limite; chi si tiene fuori dalla propria area resta a `areaMargin` (0,05 m) dalla sua linea.
  Vicino a un'area, il moto di lato che il limite trattiene diventa moto per uscirne: un sonar
  che vede un palo allarga l'intervallo oltre il limite e il robot, senza questo, resterebbe
  fermo.
- `sketches/esempio_portiere` (fase 16): sempre rivolto alla porta avversaria, sta sulla linea
  della propria area (centro a −0,82 m: in parte dentro, mai del tutto) e scivola lungo di
  essa, al massimo 0,20 m di lato, per stare tra la palla e il centro della porta. Esce solo
  per una palla vicina e davanti (impulso IR ≥ 470 µs entro 75°; rientra sotto 440 µs o oltre
  x = −0,45 m), la calcia via quando ce l'ha in bocca, poi torna sulla linea. Parametri in
  `icaro::GoalieParams` (`libraries/icaro_common/goalie.h`), condivisi con
  `sketches/esempio_squadra`: stesso sketch sui due robot, `robotNumber()` sceglie il ruolo.
  Il robot 1 attacca come `esempio_attaccante` (senza il ruolo di difensore) e, finché sente
  il portiere via radio (ogni 50 ms), non entra nemmeno in parte nella propria area; il robot 2
  fa il portiere. Prova: mondo `test_goalie` (tre tiri a porta vuota devono entrare, poi ogni
  portiere ne para almeno 2 su 3 e in 30 s non commette falli); `esempio_squadra` come robot 1
  segna dalle 4 partenze di `test_striker`.
  Misura (partite da 2 × 300 s, modo veloce): `esempio_attaccante` contro sé stesso 5 robot
  fuori (3 per un muro, 2 del tutto nella propria area in una mischia davanti alla porta);
  `esempio_squadra` contro `esempio_attaccante` 4 fuori per un muro, 1 difesa multipla.
  Limiti noti: in mischia un robot può finire spinto o lanciato oltre i margini; i margini
  (`insideMargin`, `areaMargin`, `braking`) vanno tarati con molte partite (fase 17).
- Build: ogni file `.d` delle dipendenze si rifà anche quando cambia un header di `libraries/`
  o un file dello sketch (Webots lo rifà solo col sorgente), così un header nuovo incluso da un
  altro header fa ricompilare il controller quando cambia.

Implementazione (fase 3-4): `icaro_hal.h` ha vita (`halBegin`, `halStep`), tempo
(`halMicros`, `halMillis`, `halDelayMs`), motori (`motorCount`, `motorAngleDeg`, `setMotor`,
`encoderCount`), anello IR (`irCount`, `irAngleDeg`, `irPulseUs`), linea (`lineCount`,
`lineAngleDeg`, `lineRadius`, `lineRead`), IMU (`headingDeg`, `resetHeading`, `gyroZ`),
ultrasuoni (`ultrasonicCount`, `ultrasonicAngleDeg`, `ultrasonicCm`), `ballInMouth`,
kicker e dribbler (`kick`, `kickerReady`, `setDribbler`, fase 6), partita (`startSignal`,
`teamSend`, `teamReceive`, fase 7; `robotNumber`, fase 16), camera opzionale (`cameraWidth`, `cameraHeight`,
`cameraPixel`, fase 8), LED (`ledCount`, `setLed`) e `batteryVolts`. `hal_webots.h` (solo simulatore) dà accesso al
`webots::Robot` per i controller di test. Librerie pure: `libraries/sim_models/` (modelli
fisici del simulatore) e `libraries/icaro_common/` (codice comune agli sketch, compila
anche sul microcontrollore).

Implementazione (fase 12): pin e core Teensy. Progetto in `docs/TEENSY_VIRTUALE.md` §3,
scelte in §6.
- **Scheda.** La sceglie lo sketch, come Arduino CLI: `sketches/<nome>/sketch.yaml` con
  `default_fqbn: teensy:avr:teensy41` (o `teensy40`); si cambia anche dalla scheda Sketch
  dell'app. Senza `sketch.yaml` la scheda è la generica e tutto va come nella fase 5 (un
  `loop()` per passo, nessun costo, niente pin). `scripts/sketches.py` scrive `BOARD =` nel
  Makefile del controller e lo ricompila se la scheda cambia; `sketch.mk` passa
  `-DARDUINO_SIM_BOARD_<BOARD>`.
- **Tabella della scheda** (`libraries/arduino_sim/boards.h`, letta anche da
  `scripts/boards.py`): Teensy 4.1 con 55 pin, 18 analogici (`A0` = 14), EEPROM di 4284 byte;
  Teensy 4.0 con 40 pin, 14 analogici, 1080 byte. `analogRead` a 10 bit con riferimento
  3,3 V, `analogWrite` a 8 bit (duty = valore / 2^bit: 255 non è il 100 %, come sul vero),
  pin PWM e seriali del vero. Macro del core vero: `ARDUINO`, `TEENSYDUINO`,
  `ARDUINO_TEENSY41`/`ARDUINO_TEENSY40`, `__IMXRT1062__`, `F_CPU` (600 MHz),
  `ARM_DWT_CYCCNT` dal tempo simulato.
- **Tempo della CPU.** Con una scheda vera `loop()` gira di continuo e ogni chiamata al core
  costa il suo tempo (`imxrt1062::*Ns`, **[knob]**, misurati da `sketches/misura_tempi`,
  `TARATURA.md`); il tempo si accumula in nanosecondi e fa avanzare la simulazione a ogni
  passo intero. Il calcolo tra una chiamata e l'altra non costa tempo.
- **Collegamenti.** Campo `wiring` di `IcaroRobot` (`MFString`, una riga per dispositivo,
  sintassi in `libraries/sim_models/pin_wiring.h`), gemello Python `boards.check_wiring`
  per l'app: pin che esistono sulla scheda, PWM e analogici dove servono, nessun pin usato
  due volte, dispositivi che il robot ha. Il cablaggio è del robot, la scheda del programma.
  Collegamenti predefiniti (d'esempio, finché non arriva il robot vero):

  | Dispositivo | Pin |
  |---|---|
  | IR 0-15 | 24-39, un TSSP per pin |
  | Linea 0-15 | multiplexer, selezione 20 21 22 23, segnale `A0` |
  | Motori 0-3 | PWM 2 3 4 5, direzione 6 7 8 9 |
  | Encoder 0-3 | A/B 45/46, 47/48, 49/50, 51/52 |
  | Ultrasuoni 0-3 | 10, 11, 40, 41 (un pin per trigger ed eco) |
  | Kicker, dribbler | 17; PWM 12 |
  | Palla in bocca, batteria | `A2`; `A1` con partitore 0,2 |
  | LED, buzzer, pulsante | 13 e 42; 43; 44 (`switch`) |
  | IMU (BNO055) | I2C `Wire`: SDA 18, SCL 19, indirizzo 0x28 (`imu = bno055 i2c=0x28`) |
- **Segnali** (`libraries/arduino_sim/wired_robot.cpp`, dagli stessi modelli dell'HAL):
  - TSSP: LOW per `irPulseUs` all'inizio di ogni periodo della palla (833,3 µs), HIGH se non
    la vede; `pulseIn` misura lo stesso valore al µs;
  - linea: il canale scelto dai pin di selezione arriva su `sig` (`analogRead` =
    `lineRead`);
  - ultrasuoni (HC-SR04): eco 450 µs **[knob]** dopo la fine del trigger, lungo
    58,3 µs/cm;
  - batteria: `analogRead` della tensione dopo il partitore (`ratio`);
  - palla in bocca: digitale (`active=high` o `low`), o analogica con `present`/`absent`
    (valori di `analogRead`);
  - motori: PWM + DIR, IN1/IN2 o PWM + IN1/IN2, con `invert`;
  - encoder: fronti in quadratura con interrupt, i conteggi di un passo distribuiti nel passo
    dopo (4 ms di ritardo);
  - kicker: un fronte di salita è un tiro a piena potenza (`kick(1)`), con la ricarica
    dell'HAL; dribbler: PWM (anche ESC con `Servo`);
  - LED, buzzer (`tone`);
  - pulsante: `switch` (predefinito) segue l'arbitro come il Communication Module del
    regolamento 2027, LOW mentre si gioca; `start` è premuto 0,2 s **[knob]** a ogni via;
  - IMU: una BNO055 (`libraries/sim_models/bno055.h`) che risponde sul bus I2C dei suoi pin
    con i registri del datasheet BST-BNO055-DS000: id, modi e tempi di cambio (19 ms verso
    CONFIG, 7 ms dagli altri), avvio in 400 ms e reset in 650 ms (prima non dà ACK), unità
    (`UNIT_SEL`), rimappatura degli assi (`mount=p0`...`p7`), uscite alla frequenza del modo
    (tabella 3-14: fusione ogni 10 ms in IMU e NDOF), ognuna con il moto del passo in cui
    cade. Heading orario come sul chip vero, dal suo +Y (avanti nel montaggio P1): nei modi
    relativi (IMU, M4G) 0 all'avvio della fusione, con la deriva e il rumore di
    `headingDeg()` (chip heading + `headingDeg()` resta costante; `resetHeading()` riazzera
    la deriva solo di `headingDeg()`, come farebbe con un chip vero); nei modi assoluti
    (COMPASS, NDOF) dal nord magnetico `bno055::northDeg` **[knob]**, con il campo della
    Terra `magHorizontalUt`, `magDownUt` **[knob]** (WMM2025 a Napoli). Fusione ideale e
    calibrazione completa appena il modo usa un sensore.
  - sensori I2C descritti dai registri (`sensor = <componente> i2c=`, `sim_models/i2c_table.h`):
    ogni registro è un valore fisso o una grandezza del robot (direzione dal nord, beccheggio,
    rollio, rotazione, accelerazione, campo magnetico, batteria, corrente, palla, tempo,
    ultrasuoni, IR, linea, encoder) con `misura × scala + zero`, tenuta nel formato come fa un chip
    al fondo scala. Assi del robot (x avanti, y sinistra); rumore e deriva sono quelli della IMU;
  - display SSD1306 (128×64 o 128×32), strisce WS2812/SK6812 (30 µs per LED, 40 con il bianco, 300 µs di
    silenzio), interruttori e pulsanti (verso massa o verso l'alimentazione, senza rimbalzi), potenziometri
    (0..1 del riferimento dell'ADC).
- **Core.** Interrupt (`attachInterrupt` su ogni pin, `noInterrupts`), `IntervalTimer` (4),
  `elapsedMillis`/`elapsedMicros`, `EEPROM.h` (un file per robot, `logs/eeprom_<robot>.bin`,
  resta tra un avvio e l'altro), `Servo.h`, `String` completa, `Print`/`Stream`, `Serial` con
  input. `Wire`, `Wire1`, `Wire2` con l'interfaccia del Teensy (`WireIMXRT`: buffer di 136
  byte, 100 kHz all'avvio, `setClock` a 100 k, 400 k o 1 MHz, `endTransmission` 0/2/4) sui
  pin I2C della scheda; ogni transazione costa il suo tempo sul bus (start, 9 bit per byte,
  stop): leggere 6 registri (indirizzo e registro, repeated start, indirizzo e 6 byte) costa
  840 µs a 100 kHz. Un indirizzo senza dispositivo dà NACK. `SPI.h` minima (impostazioni, `transfer` che legge 0 e costa il suo tempo).
- **Librerie Arduino.** Nella cartella `librerie/` (e in quelle di `ICARO_LIBRERIE`), una
  cartella per libreria come nell'Arduino IDE (formato 1.5 con `src/` o 1.0 con `utility/`):
  `scripts/sketches.py` le trova dagli `#include` dello sketch e delle librerie stesse e
  `sketch.mk` le compila. Gli header del core e dello sketch vincono (una copia di `Wire` in
  `librerie/` non si usa). Le macro che il build vero dà a ogni file (`ARDUINO`,
  `TEENSYDUINO`, `CORE_TEENSY`, `F_CPU`, `USB_SERIAL`, `LAYOUT_US_ENGLISH`,
  `__IMXRT1062__`, `ARDUINO_TEENSY41`) arrivano a ogni sorgente prima del suo primo
  `#include` (`arduino_sim/core_macros.h`).
- **HAL nel simulatore.** `icaro_hal.h` mette le sue funzioni nel namespace `icarohal` (con
  `using namespace`), così uno sketch solo con pin può chiamare `setMotor` o `kick` le sue
  funzioni; sul microcontrollore restano globali.
- **Flash e porta USB (fase 14).** Un robot con controller `<extern>` (campo di prova,
  `worlds/campo_prova.wbt`, o una squadra in partita con i programmi caricati) riceve il
  programma dall'app mentre Webots gira e riparte da `setup()`; `millis()` e `micros()`
  contano da `halBegin()`, come dopo il reset. Il `Serial` del programma è la porta USB:
  un server TCP dell'app su `127.0.0.1`, porta `USB_PORT_BASE` **[knob]** (8650) + n
  (`giallo1` 1 … `blu2` 4, `scripts/flash.py`), per il Serial Monitor degli editor. Senza
  l'app (controller normale) `Serial` resta la console di Webots. `while (!Serial)` aspetta
  che un monitor apra la porta; la velocità di `Serial.begin` non conta. Progetto in
  `docs/TEENSY_VIRTUALE.md` §4.
- **Arduino IDE (fase 15).** Piattaforma `icaro:sim` nella sketchbook
  (`hardware/icaro/sim/`), schede `icaro:sim:teensy41` e `icaro:sim:teensy40` (da `boards.h`).
  Porte della *pluggable discovery* (protocollo 1): una per robot, indirizzo `giallo1` …
  `blu2`, protocollo `icaro`, etichetta "ICARO Sim · giallo 1"; ci sono finché l'indirizzo
  dell'app nel file di contatto risponde, controllato ogni `POLL_S` **[knob]** (1 s,
  `tools/arduino/icaro_discovery.py`). Upload: `icaro_upload.py --robot <indirizzo>`, nome nell'app
  quello dello sketch. *Pluggable monitor*: la porta USB del robot (`USB_PORT_BASE` + n),
  byte copiati nei due versi; velocità tra quelle dell'IDE (default 115200), senza effetto.
  Dimensione dopo la compilazione: quella del programma per il computer, niente flash o RAM
  del Teensy. Progetto in `docs/TEENSY_VIRTUALE.md` §5.
- **Prove.** `tests/unit/test_pins.cpp` (core, parser, segnali con un robot finto); mondo
  `test_pins` con `sketches/prova_pin` (ogni dispositivo letto dai pin uguale alla funzione
  HAL, motori, stop e via dell'arbitro sul pulsante, EEPROM tra due avvii);
  `sketches/esempio_teensy` (attaccante solo con pin) in `test_striker`;
  `tests/unit/test_wire.cpp` e `test_bno055.cpp`; mondo `test_devices` con
  `sketches/prova_dispositivi` (chip descritti dai file, display, LED, comandi); mondo `test_bno055` con
  `sketches/prova_bno055` (la BNO055 letta dai registri: tempi, id, bus, modi, heading e
  giroscopio uguali a `headingDeg()` e `gyroZ()` del passo di ogni uscita, heading assoluto,
  reset) e, nella CI, `tests/adafruit/esempio_bno055` con le librerie Adafruit vere;
  `tests/unit/test_arduino_ide.py` (sketchbook sui tre sistemi, file della piattaforma,
  protocolli di discovery e monitor) e, nella CI, `tests/arduino/check_arduino.py` con Arduino
  CLI vero su Ubuntu e Windows (porte, `compile --upload`, `monitor`, libreria del Library
  Manager).

## 6. Arbitro automatico (supervisor Python, solo stdlib)

Regole da `docs/regolamento/rules.adoc`. Riferimento di implementazione: referee di
`robocup-junior/rcj-soccersim` (Apache-2.0): se si copia codice, tenere l'intestazione di
licenza e aggiungere `NOTICE`.

- Partita 2 v 2, 2 tempi da 10 min **[knob]**, cambio campo all'intervallo.
- Calcio d'inizio: palla al centro, tutti fermi nella propria metà, la squadra che non
  batte fuori dal cerchio centrale (30 cm). Kick-off neutro: tutti fuori dal cerchio.
- Gol: palla tocca la parete di fondo; riparte chi ha subito.
- Out of bounds: robot tocca un muro **o** entra completamente nell'area di rigore → fuori
  almeno 1 min, rientra alla prima interruzione del gioco dopo il minuto, in un angolo della
  propria metà, senza toccare le linee bianche e rivolto verso la propria porta. Rientro
  anticipato a un kick-off. Tutti i robot fuori → kick-off neutro.
- Multiple defense: due robot della stessa squadra almeno in parte nella **propria** area → il
  più lontano dalla palla va al punto neutro libero più lontano. Pushing: contatto tra
  avversari, diretto o attraverso la palla, con il difensore che arriva alla linea della
  spinta → palla al punto neutro libero più lontano. Se insieme: prima pushing, poi multiple
  defense.
- Lack of progress: nessun progresso per un tempo **[knob]** → prima rientrano i robot che
  hanno finito il minuto; se non basta, palla al punto neutro libero più vicino.
- Gol segnato da un robot fuori campo: non vale; il suo autogol vale per gli avversari.
- Palla fuori dal campo (oltre i muri o sopra) → robot danneggiato.
- Segnale start/stop ai robot come il Communication Module ufficiale.
- Log eventi (JSON lines) e punteggio a schermo (`Supervisor.setLabel`).

Implementazione (fase 7):
- `controllers/referee/rcj_rules.py`: tutte le regole in Python puro (test in
  `tests/unit/test_referee_rules.py`, una o più prove per regola);
  `controllers/referee/referee.py` è solo il collegamento con Webots. Opzioni in
  `controllerArgs`: `--yellow Y1,Y2 --blue B1,B2 --ball BALL --half 600 --lop-time 10
  --penalty 60 --log PATH --quit-at-end`.
- Lati: nel primo tempo la squadra gialla difende la porta gialla (−X). All'intervallo si
  cambia lato, il calcio d'inizio passa all'altra squadra e i controller dei robot
  ripartono (come un robot riacceso: `setup()` di nuovo, heading 0 verso la nuova porta).
- Calcio d'inizio: l'arbitro manda "stop", mette palla e robot in formazione nella propria
  metà, rivolti alla porta avversaria (chi non batte fuori dal cerchio), e dopo 1 s manda
  "start". I robot fuori gioco rientrano (i danneggiati solo se già "riparati", fase 18). Il
  primo calcio d'inizio è sorteggiato dal seme della partita (`--seed`), senza seme lo batte il
  giallo.
- Fuori (muro toccato o tutti i 12 vertici del corpo dentro un'area): 1 minuto fuori dal
  campo, poi rientra come sotto ("Regolamento 2027"). Se il robot tocca un avversario in quel momento è "pushed out": niente penalità, viene
  spostato di 12 cm verso il campo, o nel posto libero più vicino (`_clear_place`): mai sopra un
  altro robot o la palla, perché due corpi compenetrati rallentano Webots di circa 100 volte.
- Mancanza di progresso: la palla resta in un cerchio di 15 cm per `lop_time` (10 s) **[knob]**
  → rientrano i robot che aspettano, altrimenti punto neutro libero più vicino (un altro se la palla era già lì). Un punto è occupato se
  un robot è a meno di 25 cm (per mettere un robot conta anche la palla).
- Gol: la palla tocca il fondo della porta (2 cm di tolleranza: a 6 m/s fa 2,4 cm a passo).
  Palla fuori dai muri o sopra: l'ultimo robot che l'ha toccata è danneggiato (1 minuto).
  Punteggio finale con al massimo 10 gol di differenza.
- Segnale start/stop: stringhe "start"/"stop" via radio sul canale `refereeChannel` dei
  robot (99), ripetute a ogni passo. HAL: `startSignal()` (vero se non c'è arbitro). Dalla
  fase 18 dopo la prima riga c'è una riga per ogni robot fuori gioco, con il suo `name` di
  Webots: quel robot vede "stop" anche se gli altri giocano (`libraries/sim_models/referee_signal.h`),
  come il Communication Module ufficiale che spegne solo i motori del robot tolto.
- Radio di squadra: `teamSend` / `teamReceive`, al massimo 32 byte per messaggio, sul canale
  `teamChannel` (1 gialli, 2 blu nei mondi). Un robot non riceve i propri messaggi.
- Numero del robot nella squadra (fase 16): `robotNumber()` dà 1 o 2, dal campo `robotNumber`
  di `IcaroRobot` (default 1). Nei mondi della partita e nel campo di prova vale 2 per giallo 2
  e blu 2. Non è un parametro del robot: l'app non lo mostra tra i campi configurabili. Così
  uno stesso sketch può fare due ruoli; sul robot vero il numero viene da un interruttore o
  da un ponticello letto dall'HAL della squadra.
- Log: una riga JSON per evento con `t` e `half`, in `logs/match_<data>/events.jsonl` per le
  partite lanciate dall'app o da `match.py`, in `logs/match_<data>.jsonl` se il mondo si apre a mano.
  Due partite avviate nello stesso secondo hanno cartelle diverse (`match_<data>_2`, fase 17).
- Pose (fase 17): con `--poses percorso.csv` (sempre da `match.py` e dall'app, nella cartella
  della partita: `poses.csv`) l'arbitro scrive ogni 0,1 s di simulazione (`POSES_PERIOD`) una
  riga con `t`, `half`, `phase` (`start`, `kickoff`, `play`), `ball_x`, `ball_y` e per ogni
  robot `<nome>_x`, `<nome>_y`, `<nome>_yaw` (rad) e `<nome>_state` (`in` in campo, `out`
  fuori gioco). Le legge `scripts/stats.py`.
- Vista dal vivo (fase 19): con `--live percorso.json` (sempre da `match.py` e dall'app, nella
  cartella della partita: `live.json`) l'arbitro riscrive il file al massimo ogni
  `LIVE_PERIOD` (0,1 s di tempo reale, a qualunque velocità della simulazione) e un'ultima
  volta a fine partita, sempre intero (file temporaneo e rinomina): `t`, `half`, `phase`,
  `clock` (secondi che restano del tempo), `score`, `ball` `[x, y]`, `robots` (per ognuno
  `name`, `team`, `x`, `y`, `yaw` in rad, `radius`, `out` fuori gioco, `damaged`), `signal`
  (`start`/`stop`) e `banner` (l'ultimo evento, per 3 s).
- Vista 3D (fase 22): in alto a sinistra punteggio (`GIALLI 1 - 0 BLU`), tempo e orologio, e
  per 3 s l'ultimo evento, con i testi italiani di `rcj_rules.describe()` (gli stessi di
  `banner`). Ogni scritta ha sotto una copia scura un po' spostata (`SHADOW` in `referee.py`)
  per leggerla sul pavimento chiaro della sala. Se la vista segue la palla (`follow` del
  `Viewpoint` uguale al nome della palla, `match.py --view palla`) e l'arbitro rimette la palla
  al centro, sposta la vista dello stesso tratto: Webots la muove con la palla solo quando
  rotola. Lo controlla `test_match_short`.

Regolamento 2027 (fase 51), prove in `tests/unit/test_referee_rules.py` e nel mondo
`test_referee_2027`. Dove il testo lascia scelta, la scelta di modello è questa:
- **Rientro dopo il fuori campo**: finito il minuto il robot aspetta un'interruzione
  (`INTERRUPTIONS`: spinta, difesa multipla, mancanza di progresso, gol annullato, palla fuori)
  o la ripresa dopo una pausa dell'arbitro. Va nell'angolo della sua metà più lontano dalla
  palla (`corner_spot`: a `CORNER_GAP`, 3 cm, dalle linee bianche); se è occupato nell'altro, poi
  più avanti lungo i lati. Un robot **danneggiato** rientra invece da solo dopo il minuto, sul
  punto neutro libero più lontano dalla palla, come dice il regolamento per i robot riparati.
- **Spinta**: "arriva alla linea" vuol dire che il corpo del difensore supera la linea nera
  (`on_push_line`); la palla non deve per forza essere a contatto. Due robot che restano attaccati
  lontano dalla palla contano una volta sola, finché non si staccano per `pushing_again` (1 s).
- **Gol di un robot fuori campo**: "segnato dal robot penalizzato" vuol dire che il robot è uscito
  mentre toccava la palla e nessuno l'ha più toccata. Un tiro partito prima di uscire vale, e
  vale il gol di un compagno.
- **Tutti fuori**: appena nessun robot è in campo, kick-off neutro (`all_out_kickoff`).
- **Mancanza di progresso**: evento con `returned` (chi rientra) se la palla non si sposta, con
  `spot` se si sposta.
- **Non simulati**: ritardo a inizio partita, palla intrappolata (resta il pulsante "danneggiato"
  dell'arbitro umano nell'app), perdita del bollino dell'ispezione.

Robot danneggiati e altre regole (fase 18), soglie in `DEFAULTS` di `rcj_rules.py` **[knob]** (elenco in
`docs/KNOBS.md`), stesse prove:
- **Robot danneggiato** (evento `damaged` con `reason`): ribaltato, cioè inclinato oltre
  `flip_angle` (45°) per `flip_time` (1 s) (`flipped`); fermo, cioè spostato meno di
  `still_distance` (2 cm) e girato meno di `still_turn` (10°) per `still_time` (20 s) senza
  toccare un altro robot (`still`); partito prima del via (`early_start`, sotto); fuori campo o
  in difesa multipla `repeat_count` (3) volte in `repeat_window` (60 s) (`repeated_out_of_bounds`,
  `repeated_multiple_defense`); ultimo a toccare la palla uscita (`ball_out`); deciso
  dall'arbitro umano (`referee`). Esce come un fuori campo per `penalty_time`, ma rientra a un
  kick-off solo dopo `repair_time` (60 s) dal danno. Scelta di modello: il regolamento chiede
  che sia riparato e la simulazione non ripara, quindi conta un minuto fisso. All'intervallo
  tutti i robot rientrano riparati e i conteggi dei falli ripetuti ripartono da zero.
- **Stop al solo robot tolto**: il segnale porta i nomi dei robot fuori gioco (sopra).
- **Partenza anticipata**: tra il posizionamento del kick-off e lo "start" un robot che si
  sposta più di `early_start_distance` (5 cm) o gira più di `early_start_turn` (30°) è
  danneggiato.
- **Gol solo sotto il tetto**: la palla deve toccare il fondo con il centro sotto `GOAL_H`
  (10 cm, l'altezza interna delle porte); una palla sul tetto non è gol.
- **Squadra tutta danneggiata**: se a un kick-off nessun robot di una squadra può rientrare, il
  gioco aspetta (fase `waiting`) e l'altra squadra segna un gol ogni `team_damaged_goal`
  (30 s), finché un robot torna riparato (evento `team_damaged`, gol con `reason`
  `team_damaged`).
- **Robot incastrati**: due robot a contatto, fermi (entro `still_distance`) per `unstick_time`
  (5 s) e con la palla a più di `unstick_ball` (30 cm) da entrambi, vengono allontanati quanto
  basta per lasciare `unstick_gap` (2 cm) tra loro (evento `unstuck`). Nessuna penalità.
- **Sorteggio**: `match_start` ha `first_kickoff`, scelto con `random.Random(seed)` dal seme
  della partita (`--seed` dell'arbitro, che `match.py --seed N` passa); senza seme il giallo.
- **Arbitro umano**: `--control percorso.json` (da `match.py` e dall'app: `control.json` nella
  cartella della partita). L'arbitro lo rilegge ogni `CONTROL_PERIOD` (0,2 s di simulazione)
  se è cambiato ed esegue una volta sola ogni comando nuovo (`id`):
  `{"commands": [{"id": 1, "do": "pause"}, {"id": 2, "do": "damaged", "robot": "Y1"}]}`.
  Comandi: `pause` (tutti "stop", orologio e penalità fermi: evento `paused`), `resume`
  (riprende da dove si era fermato: `resumed`), `neutral_kickoff` (kick-off neutro, anche
  per uscire da una pausa), `damaged` (il robot indicato è danneggiato). Un file rimasto da
  una partita precedente viene cancellato all'avvio.
- **Più preciso ed equo** (fase 32): gol anche se la palla rimbalza sul fondo tra due passi
  (nella porta al passo prima, diretta al fondo abbastanza veloce da toccarlo e ora di ritorno);
  gol **annullato** (`goal_disallowed`, `reason` `pushing` o `out_of_bounds`) se nello stesso
  passo c'è una spinta in area, o se lo segna un robot uscito dal campo: palla al punto
  neutro libero più lontano (spinta) o più vicino (fuori), si continua senza calcio d'inizio
  (scelta di modello: il regolamento dice solo che il gol non vale). **Spinto fuori** solo se
  l'avversario tocca il robot dal lato del campo (direzione entro circa 72° da quella verso il
  muro o dentro l'area, `PUSH_COS`); il robot viene spostato di `pushed_out_nudge` lontano dal
  muro o dall'area. **Ribaltato da un avversario** (contatto entro `flip_contact_time` prima di
  ribaltarsi): l'arbitro lo rimette in piedi dov'è (`righted`), non è danneggiato
  (regolamento: "turns over on its own accord"). **Palla fuori** solo oltre i muri di
  `ball_out_margin` o sopra un muro: una palla alta dentro il campo è in gioco.
- **Arbitro personalizzabile** (fase 32): ogni chiave di `DEFAULTS` è descritta in `SETTINGS`
  (gruppo, testo, tipo, unità, limiti) e si cambia con un file JSON `{"preset": ..., chiave:
  valore}` (`--rules` dell'arbitro, `rcj_rules.resolve`: prima `DEFAULTS`, poi il preset, poi
  le chiavi; valori fuori dai limiti rifiutati). Interruttori: `out_of_bounds`, `pushed_out`,
  `pushing`, `multiple_defense` (con `multiple_defense_area` `own`/`any`), `all_out_kickoff`, `lack_of_progress`,
  `unstick`, `damage_flipped` (con `flipped_by_opponent` `right`/`damage`), `damage_still`,
  `damage_early_start`, `damage_ball_out`, `damage_repeated`, `team_damaged_goals`,
  `disallow_goals`; `max_goal_difference` 0 = nessun taglio. Preset (`PRESETS`): `ufficiale`
  (il regolamento), `allenamento` (penalità e riparazione 15 s, niente danni per robot fermo o
  falli ripetuti, nessun taglio), `solo_gol` (solo gol, mancanza di progresso e robot
  incastrati). `--half`, `--lop-time`, `--penalty` vincono sul file.
- **Zona di cattura** (regolamento: al massimo 1,5 cm): `test_rules_robot` la misura su ogni
  configurazione come profondità della rientranza davanti, cioè la distanza tra l'involucro
  convesso del robot visto dall'alto e il fronte della piastra del kicker sull'asse x. Il
  robot standard misura 1,4 cm (`mouthDepth`). Lo stesso test avvisa (`WARN`, non fallisce)
  se un LED è rosso o arancione: il regolamento chiede di coprire le luci che una camera
  avversaria può scambiare per la palla. L'app mostra entrambi nella scheda Robot.

## 6ter. Palestra di situazioni (fase 40)

Lo stesso momento di gioco provato tante volte, in un solo avvio di Webots. `referee.py --drill`
mette `drill.Drill` (`controllers/referee/drill.py`) al posto della partita.

- **File** `situazioni/<nome>.json`, metri, gradi e m/s, assi del campo (§1): `descrizione`,
  `obiettivo`, `tempo` (0,5-60 s), `palla` `{x, y, vx, vy}` (al massimo 5 m/s per asse), `robot`
  `{"Y1": {x, y, direzione, fermo}}`, `variazione` `{posizione, direzione, velocita}` (di serie 3 cm,
  10°, 10%). Direzione 0° = verso la porta blu, positiva a sinistra. I robot non elencati restano
  fuori; `fermo` = ostacolo, il suo programma vede lo stop. Si allenano i **gialli** (attaccano a +X).
- **Una prova**: i programmi si riaccendono con i robot rivolti alla porta blu, i blu alla gialla
  (zero della bussola, come al calcio d'inizio); dopo 0,6 s i robot vanno al loro posto, dopo altri
  0,3 s la palla parte e arriva il via.
- **Obiettivi**: `gol`; `difendi` (nessun gol subito fino alla fine); `allontana` (palla oltre la
  metà campo); `tocca`; `non_uscire`. La prova finisce al primo esito: gol, gol subito, obiettivo
  raggiunto, un giallo fuori (tocca il muro o è tutto in un'area: fallita), palla fuori (riuscita solo
  per `difendi`, `allontana` e `non_uscire`), tempo scaduto. Niente penalità né palla al punto neutro.
- **Variazioni**: dipendono solo da seme e numero della prova, non dallo sketch: due versioni
  affrontano gli stessi casi. Stesso seme, stessi esiti.
- **Riuscita**: quota con intervallo di Wilson al 95%. **Confronto**: test esatto dei segni sulle
  prove riuscite a una sola delle due versioni; sotto il 5% la differenza non è attribuita al caso.
- **Risultati** in `logs/match_*/`: `drill.json` (richiesta), `events.jsonl` con `drill_start`,
  `try_start`, `try_end` `{try, ok, why, time}`, `poses.csv` (replay), `info.json` → `drill`.


## 6quater. Autotuning (fase 42)

- Candidati: lo sketch com'è e N versioni (16) sparse a caso tra minimo e massimo in modo che ogni tratto
  dell'intervallo venga provato (ipercubo latino), dal seme: stessa ricerca, stesso risultato.
- Giri: tutti fanno le stesse prove (6 per situazione); passa un terzo, con il doppio di prove **nuove**,
  finché ne restano 2. Lo sketch di partenza gioca sempre. Punteggio: media sulle situazioni della quota
  di prove riuscite; a parità, il tempo medio di quelle riuscite.
- Verifica finale: la migliore contro quella di partenza su prove **mai usate** nella ricerca (40 per
  situazione), test dei segni esatto sulle coppie come in §6ter (soglia 5%):
  - **migliore** o **peggiore**: la differenza di prove riuscite non è un caso;
  - **più veloce**: ne riesce almeno altrettante e ci mette meno (test dei segni sui tempi);
  - **nessun miglioramento sicuro**: tutto il resto.
- Se al primo giro ogni versione fa le stesse identiche cose la ricerca si ferma: in quelle situazioni i
  parametri non contano.
- Al massimo 8 parametri insieme. Il codice della squadra non viene mai scritto.

## 6bis. Strumenti (fase 8)

- **Telemetria**: `IcaroRobot { telemetry TRUE }` → la HAL scrive
  `logs/telemetry_<nome robot>.csv`, una riga per passo: tempo, start/stop, batteria, heading,
  gyro, palla in bocca, kicker pronto, per ogni motore duty/velocità/coppia/encoder, dribbler,
  impulsi IR, sensori di linea, ultrasuoni (`libraries/sim_models/csv.h`). Serve per i grafici
  e per il confronto col robot vero (fase 9). A fine partita l'app e `match.py` lo spostano in
  `logs/match_<data>/`. Se il controller riparte a tempo > 0 (l'arbitro lo riavvia all'intervallo)
  il file continua invece di ripartire da zero.
- **Overlay**: punteggio, tempo del tempo di gioco (con STOP durante i posizionamenti) e
  l'ultimo evento per 3 s (`rcj_rules.describe`).
- **Lanciatore**: `python3 scripts/match.py --yellow <sketch> --blue <sketch> [--half 600]
  [--fast] [--record] [--telemetry] [--yellow-robot <conf>] [--blue-robot <conf>]`: copia
  `worlds/match_2v2.wbt` con gli sketch e le configurazioni del robot (`robots/*.json`) scelti,
  avvia Webots (`--fast` senza grafica) e alla fine stampa eventi e punteggio dal log. La
  scheda Partita dell'app fa lo stesso. Il robot 2 di una squadra (fase 16) gioca come il
  robot 1, salvo `--yellow2`/`--blue2` (sketch), `--yellow2-robot`/`--blue2-robot`
  (configurazione) e `--yellow2-camera`/`--blue2-camera` (script, `none` = senza camera);
  nell'app "uguale al robot 1" tolto. `info.json` ha per squadra la riga riassuntiva
  (`"a / b"` se i due robot differiscono) e `robots` con sketch, robot e camera di ciascuno.
- **Replay**: arbitro con `--record percorso.html` (o `match.py --record`): animazione HTML di
  Webots di tutta la partita; si apre dall'app con un clic, oppure da un server web locale
  (`python3 -m http.server` nella cartella, poi il browser).
- **Camera** opzionale: `IcaroRobot { camera TRUE }` (+ `cameraWidth`, `cameraHeight`,
  `cameraFov`, `cameraTilt`), davanti in alto, inclinata verso il basso; HAL `cameraWidth()`,
  `cameraHeight()`, `cameraPixel(x, y)`. Nei mondi senza luce l'immagine è nera.
- **LED**: `IcaroRobot { ledColors [...] }` (default rosso e verde, al massimo 8), piccole
  cupole sul retro del piano superiore che si accendono nel loro colore; HAL `ledCount()`,
  `setLed(i, on)`. Lo sketch di esempio accende il rosso con la palla in bocca e il verde
  quando l'arbitro dà il via. Nel robot vero `hal_<scheda>.cpp` li collega ai suoi pin.

- **Webots dentro l'app (fase 19)**:
  - *Vista 2D dal vivo*: la scheda Partita disegna il campo in SVG (texture vera, porte,
    robot con il muso, palla, fuori gioco e danneggiati) da `live.json`, 4 volte al secondo,
    anche in "Veloce".
  - *Replay 2D*: per una partita dello storico, da `poses.csv`: barra del tempo con i segni
    degli eventi (un clic su un evento salta lì), play a 1×, 4× o 16×, scie degli ultimi 3 s
    (solo nella stessa fase di gioco), mappa di calore della palla o di un robot nel tempo
    scelto, e un cursore condiviso con il grafico della Telemetria (scegli il file del robot).
  - *Guarda in 3D*: Webots parte con `--batch` (nessuna finestra di benvenuto o di
    aggiornamento) e `--mode=realtime`; "solo campo" aggiunge `--fullscreen` (solo la vista
    3D, Esc per uscire). Prima di aprirlo `scripts/webots_prefs.py` mette nelle preferenze di
    Webots R2027a `General/checkWebotsUpdateOnStartup` e `Internal/firstLaunch` a falso, e
    tema e telemetria solo se mancano (Linux: `~/.config/Cyberbotics/Webots-R2027a.conf`;
    macOS: `defaults` del dominio `com.cyberbotics.Webots-R2027a`; Windows: registro
    `HKCU\Software\Cyberbotics\Webots-R2027a`). `ICARO_NO_WEBOTS_PREFS=1` lo salta;
    `python3 scripts/webots_prefs.py --show` dice cosa cambierebbe.
  - *Sensori e pin dal vivo*: se la variabile d'ambiente `ICARO_LIVE` (`flash.LIVE_ENV`) nomina
    un file, la HAL lo riscrive al massimo ogni 0,25 s di tempo reale (`kLivePeriod` in
    `hal_webots.cpp`) con `robot`, `t`, `playing`, `battery`, `heading`, `gyro`, `mouth`,
    `kicker_ready`, `motors` (`duty`, `speed` in rad/s, `encoder`), `dribbler`, `buzzer`, `ir`,
    `line`, `us`, `leds` e `pins`: con il Teensy virtuale i pin in uso (`pin`, `use` dal
    cablaggio, `mode`; un'uscita ha `out` 0..1 e se serve `servo_us` o `tone_hz`, un ingresso
    `in` e `analog` come frazione del riferimento, oppure `free` se niente lo pilota), `null`
    per uno sketch scritto con l'HAL. Con i collegamenti c'è anche `panel`: `controls` (`kind`, `n`,
    `pin`, `value`), `displays` (`rows`: i pixel in esadecimale, riga per riga), `strips` (`colors`
    RRGGBB) e `i2c` (indirizzi usati, `name` vuoto se nessuno risponde). Il Campo di prova dà a ogni robot
    `logs/campo/dal_vivo/live_<robot>.json` e lo mostra nel riquadro "Sensori e pin dal vivo".

## 7. Prestazioni e test

- Partita 2 v 2 in tempo reale (≥ 1×) su MacBook Apple Silicon; test in `--mode=fast`.
- Ogni test di mondo: `worlds/test_<nome>.wbt` + controller supervisor `test_<nome>` che
  stampa `PASS test_<nome>` ed esce con `simulationQuit(0)`, o `1` se fallisce.
- `make test` (`scripts/run_worlds.py`) fallisce anche se Webots stampa un warning o un
  errore, e apre ogni mondo che non è un test (es. `field.wbt`) con un piccolo supervisor
  aggiunto (`controllers/world_open_check`) per verificare che si carichi pulito.
- Logica pura (modelli sensori, cinematica, arbitro) con test senza Webots:
  C++ con `assert` compilato da `make unit`, Python con `python3 -m unittest`.
- Simulazione deterministica a parità di seed (rumore sensori con seed **[knob]**).
  `match.py --seed N` (fase 17) dà ai robot i semi 10 N + 1 … 10 N + 4 (giallo 1, giallo 2,
  blu 1, blu 2); senza, restano quelli del mondo (1 … 4, come `--seed 0`).
  Controllato da `make test`: `test_match_short` stampa un'impronta (`DIGEST`, hash di
  tutte le posizioni di palla e robot a ogni passo, `libraries/sim_test/digest.h`) e
  `scripts/run_worlds.py` lo lancia due volte: le impronte devono essere uguali.
- Programmi rotti (fase 48): Webots aspetta tutti i controller a ogni passo, quindi uno sketch in un
  ciclo senza fine fermerebbe la partita per tutti. Dopo 10 s veri passati nel solo sketch l'HAL
  chiude quel programma (`kStuckSeconds`, stato 3) e gli altri giocano; con un debugger si spegne
  con `ICARO_WATCHDOG=0`. `match.play` mette in `info.json` i programmi finiti da soli
  (`problems`: `[controller, perché]`), la partita e la serie li mostrano; se a morire è l'arbitro la
  partita si chiude. Mondo `test_stuck`.
- Velocità: `scripts/match.py` stampa alla fine quante volte il tempo reale ha girato la
  partita. Misurato nel cloud (Xeon 2,1 GHz, senza grafica): 2 × 60 s in circa 67 s.
  Con il robot della fase 21 (meno figli con forma per i raggi dei sensori di linea, §4), sulla
  stessa macchina: partita 2 × 20 s con arbitro in circa 23 s invece di 28 (avvio di Webots
  compreso), 40 s simulati senza arbitro in 15,3 s invece di 19,6 s (circa il 20% in meno).
  Con l'arbitro della fase 23, sulla stessa macchina: la stessa partita 2 × 20 s in circa 19 s
  invece di 23; 2 × 45 s `esempio_squadra` contro `esempio_attaccante` (`--seed 7`) in 46 s
  invece di 54 (da 1,66× a 1,97× il tempo reale), con `poses.csv` ed `events.jsonl` uguali byte
  per byte. Webots aspetta a ogni passo tutti i controller, quindi un arbitro lento rallenta
  tutta la partita: l'arbitro legge robot e palla dalle pose tracciate
  (`enablePoseTracking`, arrivano con il passo; prima ogni `getPose` era una richiesta a
  Webots) e le regole non ricalcolano gli spigoli dei robot (`Robot` in `rcj_rules.py`; un
  robot col centro più lontano del suo raggio da un'area o da un muro si risolve senza
  spigoli). `tests/unit/test_referee_rules.py` controlla che le risposte non cambino.
- Dove va il resto del tempo (profilo con gdb, fase 23): la fisica e i sensori di linea. In
  Webots R2027a ogni raggio infrarosso (`DistanceSensor` `"infra-red"`) attraversa le sfere
  d'ingombro di tutto il mondo per trovare il colore sotto di sé (`findIntersectingShape`):
  senza i 64 sensori di linea la partita dura circa il 25% in meno. Dividere i muri in pezzi
  più corti la rallenta (più sfere da attraversare): resta così.
- **Serie e statistiche** (fase 17): una partita sola dice poco (pochi gol, molto caso).
  `scripts/series.py --a <sketch> --b <sketch> --matches N [--half 60] [--parallel K]` gioca N
  partite veloci A contro B, partita i con il seme `--first-seed` + i − 1, A gialla nelle
  dispari e blu nelle pari (il seme sorteggia chi batte il primo calcio d'inizio, fase 18),
  K insieme (una per core). Tutto in `logs/series_<data>/`: `series.json` (impostazioni,
  partite, riassunto) e `match_01/` … come le scrive `match.py`. `scripts/stats.py` (puro,
  `tests/unit/test_stats.py`): per partita gol, falli (fuori campo e difese multiple) e
  possesso (a ogni posa in gioco la palla è della squadra del robot in campo più vicino, se
  entro `POSSESSION_RADIUS` **[knob]** 0,25 m); sulla serie, dal punto di vista di A, vinte,
  pari e perse, la differenza reti media con l'intervallo al 95% (t di Student), la quota di
  partite decise vinte con l'intervallo di Wilson al 95%, falli, possesso e un verdetto: "A è
  meglio" se tutto l'intervallo della differenza reti sta sopra 0, "B è meglio" se sotto,
  "pari" se sta dentro ±`EQUIVALENT_GOALS` **[knob]** (0,5 gol a partita), altrimenti "gioca più
  partite". Nell'app: scheda Partita, riquadro "Serie di partite" (A = impostazioni dei Gialli,
  B = dei Blu), con avanzamento, numeri, grafico e tabella. Tempo che manca (fase 24,
  `series.eta`): le partite ancora da finire, K alla volta, per la media del tempo reale di
  quelle finite (`wall_s`); l'app toglie il tempo passato dall'ultima scrittura di
  `series.json`. Prima della prima partita finita non c'è.
