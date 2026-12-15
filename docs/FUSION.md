# Robot e componenti da Fusion

Un robot disegnato in Autodesk Fusion diventa un robot del simulatore: la sua forma si vede in
3D, e ruote, sensori, kicker, camera e componenti elettronici vengono riconosciuti dal nome (o dal
codice) dei componenti di Fusion e messi al loro posto, con le masse vere.

I file `.f3d` sono un formato chiuso: dentro Fusion gira lo script **ICARO Sim Export**
(`tools/fusion/ICARO Sim Export/`), che scrive un file `<nome>.icaro.zip`. L'app (scheda Robot,
"Importa da Fusion") o `python3 scripts/fusion_import.py <file> --nome <robot>` lo trasformano
in `robots/<robot>.json` più le mesh in `robots/<robot>/`. Senza lo script si può importare anche
un `.obj` o `.stl` esportato da Fusion: arriva solo la forma (masse e sensori restano quelli
standard o vanno scelti a mano).

## In Fusion

1. Installa lo script una volta: in Fusion, **Utilità > Componenti aggiuntivi > Script e
   componenti aggiuntivi** (Shift+S), scheda Script, **+** accanto a "Script personali" e scegli
   la cartella `tools/fusion/ICARO Sim Export` (nell'app: pulsante "Cartella dello script per
   Fusion").
2. Dai ai componenti del robot nomi che dicono cosa sono (tabella sotto), oppure metti nel
   **Codice parte** (Proprietà del componente, "Part Number") l'id di un componente di
   `componenti/` (es. `drv8833`).
3. Assegna i materiali veri (Fusion ne calcola le masse) e controlla che il robot appoggi sul
   piano XY (o XZ se il tuo Fusion ha Y in alto: lo script lo scrive, l'app lo riconosce dalle
   ruote).
4. Lancia lo script **ICARO Sim Export**: chiede dove salvare `<nome>.icaro.zip`.

Il davanti del robot è il kicker (se c'è) o l'asse +X di Fusion; nell'app si può ruotare di 90°.

### Nomi riconosciuti

Si guarda il nome del componente (occorrenza) e di quelli che lo contengono, maiuscole e numeri
non contano (`Ruota 1`, `ruota:2`, `Omni wheel` vanno bene). Vince il componente più interno
riconosciuto.

| Ruolo | Parole nel nome | Diventa |
|---|---|---|
| ruota | ruota, wheel, omni | `wheelAngles`, `wheelDistance`, `wheelRadius`, `wheelWidth`, `wheelMass` |
| motore | motore, motor, motoriduttore | parte della scocca; con codice: slot `motori` |
| ir | tssp, ir, infrarossi | `irSensorAngles`, `irRingRadius`, `irRingHeight` |
| linea | linea, line, tcrt, qre | `lineSensorAngles`, `lineSensorRadius`, `lineSensorHeight` |
| ultrasuoni | ultrasuoni, ultrasonic, sonar, srf, hcsr04 | `ultrasonicAngles`, `ultrasonicHeight` |
| kicker | kicker, solenoide, solenoid | davanti del robot; con codice: slot `kicker` |
| dribbler | dribbler, rullo | con codice: slot `dribbler` |
| camera | openmv, camera, specchio, mirror | `omniCamera`, `omniCameraOffsetX/Y`, `omniCameraHeight` |
| imu | bno055, imu | nessun campo (la BNO055 è al centro) |
| elettronica | id, nome o codice di un file di `componenti/` | slot `componenti` del robot |
| scocca | tutto il resto | forma (`bodyMeshes`), `bodyRadius`, `bodyHeight`, `groundClearance` |

Le ruote girano: il simulatore le disegna da sé con le misure prese da Fusion e la loro mesh non
entra nella scocca; lo stesso per camera e specchio (li disegna la camera omnidirezionale). Il
resto (anche kicker e dribbler) si vede com'è in Fusion; il piatto del kicker e il rullo del
dribbler che si muovono sono quelli del simulatore. Massa totale e baricentro (`mass`,
`centerOfMassHeight`, `centerOfMassX`, `centerOfMassY`) vengono dalle proprietà fisiche di
Fusion. Il corpo che urta palla e muri resta il prisma di `bodyRadius` e `bodyHeight`, misurati
sulla forma (circoscritto): così la fisica resta stabile come per il robot standard.

### L'elettronica

I pezzi importati funzionano anche elettricamente:

- **Componente già nella libreria** (`componenti/<id>.json`): il Codice parte, il nome o il codice
  del componente di Fusion uguale all'id, al `nome` o al `codice` del file (es. un componente
  Fusion "DRV8833" o con Codice parte `drv8833`). Il componente va nel suo slot del robot
  (microcontrollore, kicker, motori, driver_motori, dribbler, multiplexer) con i parametri del
  datasheet.
- **Componente nuovo**: nella **Descrizione** del componente di Fusion scrivi una riga
  `icaro tipo=<tipo> <parametro>=<valore> ...`, con i tipi e i parametri di `docs/SVILUPPO.md`
  "Componenti elettronici", per esempio
  `icaro tipo=solenoide forza=95 corsa=0.03 ricarica=2` oppure
  `icaro tipo=motore coppia_stallo=0.3 velocita_vuoto=60 corrente_stallo=3 nome="JGB37 12V"`.
  Le liste si scrivono con le virgole (`pin_pwm=2,3,4`). L'import crea `componenti/<id>.json`
  (id: `id=` della riga, se no il Codice parte o il nome) e lo mette nello slot.
- **Ruolo a mano**: `icaro ruolo=ir` (o `ruota`, `linea`, `ultrasuoni`, `kicker`, `dribbler`,
  `camera`, `imu`, `scocca`, `ignora`) decide il ruolo di un componente dal nome strano.
- Un motore dentro il gruppo del dribbler va nello slot `dribbler`, gli altri in `motori`.
- **Sensori**: ricevitori IR, sensori di linea, ultrasuoni e BNO055 sono i modelli del simulatore,
  messi agli angoli, alla distanza e all'altezza misurate in Fusion. I collegamenti (`wiring`)
  standard si adattano: meno sensori, meno pin; ingressi `in1=`/`in2=` se il driver è un
  DRV8833. Più sensori di quelli che i collegamenti standard prevedono: l'import lo dice e i pin
  dei nuovi si aggiungono nella scheda Robot.

Limiti di questa prima versione: i sensori di un tipo stanno su un anello (stessa distanza dal
centro, stessa altezza: l'import avvisa se in Fusion sono diversi); le ruote sono quelle omni
del simulatore, con angolo, distanza, raggio, larghezza e massa presi da Fusion; lo specchio
della camera omnidirezionale resta quello dei campi `omni*`.

## Il file `.icaro.zip` (formato 1)

```
robot.json
mesh/0.obj, mesh/1.obj, ...   una per corpo, solo righe "v x y z" (metri, coordinate del
                              documento) e "f a b c" (triangoli, indici da 1)
```

`robot.json`:

```json
{
  "formato": 1,
  "generatore": "ICARO Sim Export 1.0",
  "documento": "Robot attaccante v3",
  "alto": "z",
  "massa": 1.43,
  "baricentro": [0.001, -0.002, 0.034],
  "parti": [
    {"corpo": "Body1", "percorso": ["Robot v3:1", "Ruota:1"], "codici": ["", "GM-OMNI-50"],
     "descrizioni": ["", ""], "mesh": "mesh/0.obj", "colore": [0.1, 0.1, 0.1],
     "massa": 0.035, "baricentro": [0.06, 0.06, 0.025],
     "min": [0.05, 0.05, 0.0], "max": [0.07, 0.07, 0.05], "triangoli": 812}
  ]
}
```

- `alto`: `"z"`, `"y"` o `null` (sconosciuto: l'import lo deduce dalle ruote).
- `percorso`: nomi delle occorrenze dalla radice al corpo; `codici` e `descrizioni`: Codice parte
  e Descrizione dei loro componenti, stesso ordine.
- `colore`: colore dell'aspetto del corpo (0..1) o `null`; `massa` in kg o `null`;
  `baricentro`, `min`, `max` in metri.
- Mesh: al massimo 200 000 triangoli in tutto (lo script abbassa la qualità se servono).

## L'import (`scripts/fusion_import.py`)

- `read_export(data: bytes, filename) -> export` (zip, `.obj` o `.stl`; `FusionError` in italiano).
- `analyze(export, options, components_folder) -> result`: `options` = `{"alto": "z"|"y"|null, "rotazione": 0|90|180|270,
  "ruoli": {indice_gruppo: ruolo}}`; `result` = `{"gruppi": [{indice, nome, percorso, ruolo,
  automatico, componente, centro, parti}], "campi": {campo: valore}, "componenti": {slot: id},
  "avvisi": [...], "alto", "rotazione", "anteprima": {...}}`.
- `import_robot(data, filename, name, options, robots_folder, components_folder) -> config`:
  scrive `robots/<name>.json` e `robots/<name>/mesh_<k>.obj` (una mesh per colore).
- App: `POST /api/robot/fusion/analizza` (corpo: il file, `?name=<file>` e le opzioni in query
  `opzioni=<json>`) e `POST /api/robot/fusion/importa` (stesso corpo, più `robot=<nome>`).

Esempio: `tools/fusion/esempio_robot.icaro.zip` (robot di prova, generato dai test) importato
in `robots/esempio_fusion` e provato nel mondo `test_fusion_robot`. Test:
`tests/unit/test_fusion_import.py` (import), `tests/unit/test_fusion_export.py` (script di
Fusion, senza Fusion), `tests/unit/test_app.py` (`test_fusion`).
