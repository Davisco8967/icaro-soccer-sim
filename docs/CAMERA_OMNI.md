# Camera omnidirezionale — come è stata fatta

> La fase 11 della ROADMAP è finita. La specifica è in `docs/SPEC.md` §4.4 (seriali), §4.5
> (camera) e §4.6 (sala); la taratura in `docs/TARATURA.md`, sezione "Camera
> omnidirezionale". Questo file resta come storia del lavoro: cosa ha chiesto il team, come
> funziona dentro, fatti misurati e insidie da ricordare quando si mette mano alla camera.

## 1. Cosa ha chiesto il team

Il robot vero ha una **camera rivolta in alto verso uno specchio** (conico, iperbolico o
altro) tenuto da un tubo o cono di plastica trasparente. Il team vuole provare in simulazione:

- **la parte fisica**: posizione, forma, pulizia, finitura, riflettanza e colore dello
  specchio; il supporto; la camera e l'obiettivo;
- **la parte software**: gli script della camera, che è una **OpenMV** (MicroPython).
  Ottimizzato per la loro, ma con la possibilità di provare algoritmi diversi;
- **realismo**: riflessi, errori, sporco.

Risposte del team alle domande:
- modello OpenMV non noto → default **H7** (OV7725), tutti i modelli scegliibili;
- collegamento non ricordato → **UART** (il più comune). Per controllare: in `main.py` del
  robot vero cercare `UART(`, `I2C(` o `rpc.`. I2C/SPI si possono aggiungere dopo;
- cosa riconoscere: porte gialla e blu, palla arancione, linee bianche e posizione, robot e
  ostacoli;
- specchio attuale **tornito**; in futuro proveranno altri tipi.

## 2. Stato dei 14 passi del piano

| # | Passo | Stato |
|---|---|---|
| 1 | Palla arancione (regolamento) | ✅ `eedc9c4` |
| 2 | Campi `SFString{...}` a scelta in `robots.py` e nell'app | ✅ `8f1046f` |
| 3 | `Serial1..8` e modello UART (`sim_models/uart.h`) | ✅ `9c75f98`, `7030ddf` |
| 4 | Processo figlio POSIX e Windows (`icaro_hal/child_process.*`) | ✅ `cfe2e0e` |
| 5-6 | Ottica (specchi, supporto, tabella dei raggi) e sensore (esposizione, rumore, rolling shutter, sfarfallio, sporco, RGB565) | ✅ `72ce3d6`, `0fec0ba` |
| 7 | PROTO, cubo di camere intorno allo specchio, `test_omni_env` | ✅ `e73571f` |
| 8-9 | Libreria immagine OpenMV, moduli, runner in lockstep, modo offline | ✅ `528146c`, `3f150aa` |
| 10 | Collegamento nell'HAL, telemetria, anteprima, `test_omni_openmv` | ✅ `b75521a`, `3ac17a3`, `f90e19a` |
| 11 | Esempi `openmv/`, sketch `esempio_camera`, `omni_link.h`, `test_omni_striker` | ✅ `0db91ab`, `11c3ab1`, `d96b772`, `9892a53`, `e1a589d` |
| 13 | Ambiente: luci, sfarfallio 50 Hz, pubblico | ✅ `afbd6de` (PROTO e test), `007489c` (flag di `match.py`) |
| 12 | **App**: anteprima nella scheda Robot, scheda Camera, script camera nella Partita | ✅ `00afe26`, `5d68782`, `f7c9dcc`, `dd6e859`, `1151b26`, `d379981` |
| 14 | **Documenti**: SPEC, TARATURA, SVILUPPO, README, ROADMAP fase 11, CLAUDE.md | ✅ (§5) |

## 3. Come funziona (quello che c'è)

### 3.1 Catena completa

```
IcaroRobot { omniCamera TRUE ... }          (protos/IcaroRobot.proto, gruppo "omni*")
  └─ customData "omni_*=..."                (il template del PROTO scrive tutti i parametri)
hal_webots.cpp → icarohal::omniBegin()      (libraries/icaro_hal/omni_camera.cpp)
  ├─ OmniPipeline: 6 Camera + 6 RangeFinder intorno allo specchio ("omni env/depth 0..5"),
  │   tabella dei raggi (sim_models/omni_optics.h), sensore (sim_models/omni_sensor.h)
  ├─ lancia: python runner.py --script openmv/<nome>/main.py --model ... --framebuffer logs/omni_<robot>.bmp
  │   (libraries/openmv_sim/runner.py, processo figlio con pipe, lockstep: protocol.py)
  └─ i byte che lo script scrive su UART(3) arrivano allo sketch su Serial1 (omniUartPort)
      con i tempi veri del baud (sim_models/uart.h); lo sketch li legge con
      icaro::OmniLink (libraries/icaro_common/omni_link.h, portabile sul robot vero)
```

- **Lockstep** (`protocol.py`): messaggio = tag (4 lettere) | u32 lunghezza controllo | u32
  lunghezza dati | controllo (`k=v;...`) | dati. Record nei dati: `<BdI` (tipo, tempo,
  lunghezza) + payload. Tipi: `UART_TX=1` (4 byte di baud big endian + dati), `PRINT=2`
  (una riga senza "\n"), `ERROR=3`, `UART_RX=4`, `LED=5`. Tag: `HELO`, `STEP`, `FRAM`,
  `WAIT`, `SNAP`, `DONE`, `QUIT`.
- Il **tempo dello script è virtuale e deterministico**: costo per funzione immagine + costo
  per riga di Python (`sys.settrace`), costanti in `libraries/openmv_sim/models.py` (unico
  posto, documentato in KNOBS). Stesso seme e stessa scena → stessi byte.
- **Script**: `omniScript` vuoto = `icaro_base`; un nome = `openmv/<nome>/main.py`; un
  percorso che finisce in `.py` = relativo alla radice del progetto. Nelle configurazioni
  `robots/*.json` `omniScript` non si salva (lo sceglie la partita o la prova).
- **File in `logs/`** (nome del robot passato da `fileSafe`, cioè caratteri non alfanumerici → `_`):
  - `omni_<robot>.bmp`: framebuffer con i disegni dello script (il runner lo riscrive ogni
    0,2 s di tempo reale);
  - `omni_<robot>.snap`: se l'app crea questo file, la camera salva `omni_<robot>_raw.bmp`
    (ultimo fotogramma **senza** disegni) entro 32 passi e cancella il `.snap`;
  - `omni_<robot>.json` (nuovo in `afbd6de`): 4 volte per secondo simulato
    `{t, running, fps, latency_ms, frames, uart_rx, uart_dropped, printed, baud, model,
    flicker, tail}`; `tail` = esadecimale degli ultimi 96 byte mandati allo sketch. Serve
    alla vista "In campo" dell'app (§5.2).
- **Console**: ogni `print` dello script esce come `[camera <robot>] testo` sullo stdout del
  controller (quindi nella console dell'app); gli errori su stderr con riga e messaggio, e la
  camera smette di mandare dati come quella vera.
- **Telemetria**: colonne `omni_fps`, `omni_latency_ms`, `uart_rx`, `uart_dropped` già presenti
  (`hal_webots.cpp`) quando il robot ha la camera.

### 3.2 Modo offline (senza Webots)

```
python3 libraries/openmv_sim/runner.py --offline FOTO_O_CARTELLA... --script openmv/icaro_base/main.py --frames 30 [--out CARTELLA]
```

Foto BMP/PPM/PGM (le foto della OpenMV vera vanno convertite: l'app lo farà nel browser).
Stampa una riga JSON per evento: `{"kind": "print"|"uart"|"frame"|"error"|"done", ...}`
(`uart` ha `hex` e `baud`; `frame` ha `file`; `done` ha `fps`). Se la foto ha un'altra
risoluzione viene ridimensionata a quella che lo script chiede con `set_framesize`.

### 3.3 Anteprima (strumento per l'app)

`worlds/omni_preview.wbt` + `controllers/omni_preview`. `controllerArgs`:
`[uscita senza estensione] [secondi] [x y heading_gradi [palla_x palla_y]]`. Scrive
`<uscita>.bmp` e `<uscita>.json` con: `w, h, center, ring [interno, esterno], decenter_px,
max_floor_m, px_per_cm_1m, taps, fps, frames, wall_s, sim_s, iso {"0.25": [[x,y],...],
"0.5", "1", "1.5"}, floor_table [[raggio_px, cm], ...]`. Il robot dell'anteprima si chiama
`"anteprima"` apposta, perché il suo framebuffer (`logs/omni_anteprima.bmp`) non copra
l'uscita. Lo script dell'anteprima è `libraries/openmv_sim/scripts/anteprima.py`.
**Attenzione**: `max_floor_m` vale circa 73 m quando lo specchio vede l'orizzonte; nell'app
mostralo come "fino all'orizzonte" sopra i 10 m.

### 3.4 Esempi in `openmv/` e sketch

- `icaro_base` (default): palla, porte, un ostacolo; pacchetto di 21 byte su UART(3) a
  115200: `A5 5A | seq | flags (bit0 palla, bit1 gialla, bit2 blu, bit3 ostacolo) |
  4 × (i16 angolo in 0,1°, u16 distanza in mm) | checksum (somma dei byte 2..19 & 255)`.
  Tabella raggio→cm (`TABLE`) misurata per la **palla**: per porte e robot le distanze sono
  troppo lunghe (scritto nell'intestazione dello script).
- `polare`: `linpolar` e scansione per colonne; stesso pacchetto, distanze delle porte dal piede
  del muro di fondo.
- `linee_posizione`: posizione x, y e direzione dalle due porte + linea più vicina; testo su
  UART `"P x y heading line_angle line_cm\n"` (999 = sconosciuto).
- `minimo`: una sola soglia, per imparare. `taratura_distanze`: stampa il raggio in pixel
  della palla per costruire la tabella.
- Sketch `sketches/esempio_camera`: palla dalla camera da lontano e dall'IR da vicino, mira alla
  porta avversaria vista dalla camera, rallenta vicino, memoria della propria porta quando
  entra nella zona cieca dello specchio.
  - Correzione della fase 14: con `halMicros()` contato da `halBegin()`, la quarta partenza di
    `test_omni_striker` falliva nella CI. Le misure (sonda con 29 partenze spostate di 2-10 cm):
    - l'IR satura già a circa 50 cm, la camera vede la palla da circa 65 a 33 cm;
    - con l'IR al posto della camera il robot girava intorno alla palla largo, a circa 48 cm,
      e passava a poco più di 1 cm dall'essere tutto dentro la propria area;
    - una palla toccata appena di lato (14°) veniva spinta di traverso fino all'angolo
      accanto alla porta.

    Ora la camera vale finché vede la palla. Con la sua distanza il robot gira intorno alla
    palla al più sulla tangente al cerchio di 28 cm (`ORBIT_CM`). Nella zona cieca una palla
    di lato si aggira (`BLIND_PAST_DEG`). Risultato della sonda: 28 partenze su 29 segnano,
    il robot resta a 7-9 cm dalla propria area e la quarta partenza segna in 3,4 s invece di 7.
    Con la palla 4 cm più vicina alla propria area la palla si ferma nell'area avversaria e
    resta lì: il robot non entra.

### 3.5 Sala (passo 13, `afbd6de`)

- `protos/RCJHall.proto`: **una sola `DirectionalLight`** (Webots accetta le DirectionalLight
  solo alla radice del mondo, non dentro un Group). Campi: `light` ("normale" = la luce di
  prima, identica; "scarsa"; "forte"; "finestra" = luce bassa di lato con ombre), `flicker`
  (0..1) e `mainsHz` (50). Lo sfarfallio Webots non lo disegna: lo vede solo la camera omni,
  che **legge i campi dal file del mondo** (`Robot::getWorldPath`,
  `libraries/sim_models/hall.h`), perché un robot non supervisor non può leggere altri nodi.
  Quindi una modifica fatta nell'albero della scena vale dopo aver salvato il mondo; l'app e
  `match.py` scrivono sempre il mondo che lanciano.
- `protos/RCJAudience.proto`: persone intorno al campo con magliette di 12 colori (giallo,
  blu e arancione compresi: i primi 12 indossano tutti i colori). Solo visivo (Pose e Shape,
  niente fisica). Campo `seed`. Presente nel mondo = pubblico acceso.
- Tutti i mondi che avevano la luce ora hanno `RCJHall {}`.
- Test: `worlds/test_hall.wbt` (preset e pubblico), `tests/unit/test_hall.cpp` (lettura dal
  file), `test_knobs.py` (default di `hall.h` = default del PROTO), `test_omni_openmv`
  (la camera legge `flicker 0.02` a 120 Hz dal suo mondo).

## 4. Fatti tecnici utili (misurati, non inventati)

- **Senza luci la camera vede nero**: ogni mondo con la camera deve avere `Background` e
  `RCJHall`.
- **Geometria immagine** (robot di default, QVGA 320×240): centro (160, 120), anello dello
  specchio da 0,71 a 105,6 px; il corpo del robot copre r < ~58 px (pavimento a ~35 cm):
  sotto i 35 cm palla e porte spariscono (**zona cieca**). Angolo = atan2(x − cx, cy − y),
  antiorario positivo, 0 = davanti al robot.
- **Valori LAB in simulazione** (L, A, B): palla 51–69 / 20–47 / 33–54; linea bianca 75–80 /
  ~0 / 4–6; verde 53 / −35 / 25; robot 24–35 / 0–9 / −6..3; muri L 14–21. I riflessi
  fantasma delle lampade sul tubo sono puntini chiari (gli esempi li scartano).
- **Porte**: muro di fondo a |x| = 1,149 m, bocca a 1,075 m.
- Tempi: la camera va a circa 1/20 del tempo reale con OpenGL software (Webots disegna le 6
  viste: è la parte più pesante, poi il runner Python). `test_omni_striker` (12,8 s simulati):
  267 s su un runner Linux normale, 380 s in cloud, 520 s su Windows, oltre 600 s su un runner
  lento. `make test` completo ~20 minuti in cloud.
- **Webots R2025a va in crash** se un controller supervisor tiene nodi interni di un PROTO
  e poi il PROTO viene rigenerato (cambiando un suo campo). Vedi il commento in
  `controllers/test_hall/test_hall.cpp`.
- Il controller sim_test `place()` sposta un nodo e azzera le velocità.

## 5. Come sono stati finiti i passi 12-14

- **Server** (`app/omni_app.py`, classe `OmniMixin` che `App` eredita, route in `ROUTES`):
  `GET /api/omni/scripts`, `POST /api/omni/script/new` e `/script/folder`, `GET
  /api/omni/photos`, `POST /api/upload?kind=photo` (la pagina converte JPG e PNG in BMP a 24
  bit), `GET /api/omni/lab` (piani L, A, B calcolati dalla libreria immagine), `POST
  /api/omni/blobs` (`find_blobs` della libreria), `POST /api/omni/offline` (non è un lavoro:
  funziona anche durante una partita; `runner.py --last-frame` salva solo l'ultimo
  fotogramma, altrimenti salvarli tutti triplicava il tempo), `POST /api/omni/preview` e
  `/api/omni/live` (lavori), `POST /api/omni/snap` (aspetta fino a 10 s: la camera salva
  entro 32 passi, cioè 0,13 s simulati, che a 1/20 del tempo reale sono già quasi 3 s). Lo script dell'anteprima sceglie da sé la risoluzione: l'opzione
  `framesize` del piano non c'è.
- **Pagina**: scheda Camera (script, foto, script su foto con i pacchetti decodificati, editor
  delle soglie LAB con riquadro trascinato e blob, in campo con statistiche e "Salva foto",
  confronto con la foto vera), card Anteprima camera nella scheda Robot (cerchi del pavimento
  disegnati sopra l'immagine, tabella raggio → distanza), script per squadra e sala nella
  Partita (la riga dello script compare solo se il robot scelto ha la camera).
- **`scripts/match.py`**: `--yellow-camera`, `--blue-camera`, `--light`, `--flicker`,
  `--audience`; `scripts/openmv_scripts.py` elenca, controlla e copia gli script;
  `robots.set_fields` scrive i campi di qualsiasi nodo (serve per `RCJHall`).
- **Selftest**: anteprima del robot standard nella posa della foto di prova, poi `icaro_base`
  sull'immagine: la palla deve risultare entro 3° e 6 cm dal vero (-5,6°, 60,4 cm; misurato
  -5,9°, 60,3 cm).
- **CI**: su un runner lento `test_omni_striker` superava i 600 s; Webots restava acceso con
  la porta 1234 e il suo warning faceva fallire tutti i mondi dopo. Ora `run_worlds.py` chiude
  Webots con tutto quello che ha lanciato e dà 1800 s a `test_omni_striker` (`TIMEOUTS`); il
  job Linux ha 45 minuti, quello Windows 90.
- **Non fatto** (era opzionale): configurazioni pronte in `robots/` (`omni_tornito`,
  `omni_cono_stampato`, `omni_iperbolico`). Si fanno dalla scheda Robot quando ci sono le
  misure degli specchi veri.

## 6. Test della camera

- C++ unitari (`make unit`): `test_omni_optics`, `test_omni_sensor`, `test_omni_setup`,
  `test_omni`, `test_omni_link`, `test_uart`, `test_child_process`, `test_hall`, `test_arduino`.
- Python unitari: `test_openmv_image` (contro forza bruta), `test_openmv_runner`,
  `test_openmv_examples` (gli esempi sulla foto di prova), `test_knobs`, `test_sketches_robots`.
- Mondi (`make test`): `test_omni_env`, `test_omni_openmv`, `test_omni_striker`, `test_hall`.

Comandi:
- in cloud Webots non c'è: `bash scripts/cloud-setup.sh` (circa 250 MB, una volta per sessione);
- `make unit` (circa 1 minuto);
- un solo mondo: `make test WORLDS="worlds/test_hall.wbt"` (compila, lancia, poi il selftest dell'app);
- tutto: `make test`.

## 7. Vincoli da non dimenticare

- Webots **R2025a** esatto; Python **solo libreria standard**; nessuna dipendenza nuova senza chiedere.
- Codice e commenti in inglese; documenti e interfaccia in italiano.
- Windows: niente `M_PI` in C++, `encoding="utf-8"` in ogni `open()` di testo, rami per Windows
  nelle chiamate solo Unix (`tests/unit/test_windows_portability.py` ne controlla due).
- `sketches/` e `icaro_hal.h` senza header Webots.
- Un **[knob]** in un solo posto (`scripts/knobs.py` lo raccoglie in `docs/KNOBS.md`; dopo un
  cambio: `python3 scripts/knobs.py`).
- Ogni funzione nuova lascia un test. Commit piccoli, Conventional Commits in inglese.
- Niente force push. La PR solo se la chiede l'utente.
- Fine lavoro: sezione **"Verifica a vista su macOS"** nella relazione, per esempio:
  scheda Camera → script `icaro_base` → "In campo": Webots mostra il robot col tubo
  trasparente e lo specchio; nella pagina l'immagine della OpenMV si aggiorna con i riquadri
  su porte e palla; spostando la palla col mouse in Webots il riquadro la segue; nella scheda
  Robot, con lo sporco a 0,8, l'anteprima diventa più slavata.
