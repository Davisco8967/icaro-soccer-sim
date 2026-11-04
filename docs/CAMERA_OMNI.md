# Camera omnidirezionale — stato del lavoro e passaggio di consegne

> **Per chi riprende il lavoro (persona o Claude):** questo file spiega cosa è fatto, cosa
> manca e come finirlo. Leggi prima `CLAUDE.md`, poi questo file. Branch:
> `claude/hopeful-hamilton-h9bm12`. Ultimo commit al passaggio di consegne: `afbd6de`
> (feat(world): hall lights...). La CI era verde fino a `e1a589d` (job `unit` e `webots`;
> `windows` ancora in corso quando il lavoro si è fermato: controllala per prima).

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
| 13 | Ambiente: luci, sfarfallio 50 Hz, pubblico | 🟡 PROTO e test fatti (`afbd6de`); mancano i flag di `match.py` e le opzioni nell'app (§5.3) |
| 12 | **App**: anteprima nella scheda Robot, scheda Camera, script camera nella Partita | ❌ da fare (§5.1, §5.2) |
| 14 | **Documenti**: SPEC, TARATURA, SVILUPPO, README, ROADMAP fase 11, CLAUDE.md | ❌ da fare (§5.4); `KNOBS.md` è già aggiornato |

Alla fine: CI verde, screenshot con Playwright, relazione con "Verifica a vista su macOS",
PR **solo se l'utente la chiede** (descrizione in italiano).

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
- Tempi: `test_omni_striker` ~190 s di tempo reale (il più lento); `make test` completo
  ~15-20 minuti in cloud.
- **Webots R2025a va in crash** se un controller supervisor tiene nodi interni di un PROTO
  e poi il PROTO viene rigenerato (cambiando un suo campo). Vedi il commento in
  `controllers/test_hall/test_hall.cpp`.
- Il controller sim_test `place()` sposta un nodo e azzera le velocità.

## 5. Cosa manca, nel dettaglio

### 5.1 App: server (passo 12)

Il server è `app/icaro_app.py` (classe `App`, dizionario `App.ROUTES`, lavori uno alla volta
in `Jobs`, la pagina interroga `/api/job`; il corpo delle richieste è JSON tranne
`/api/upload`; `/logs/<percorso>` serve i file di `logs/`, BMP compresi: il browser li
mostra). Suggerimento: metti le funzioni della camera in un modulo nuovo (per esempio
`app/omni_app.py` con una classe mixin che `App` eredita, e le sue route aggiunte a
`ROUTES`), perché `icaro_app.py` ha già ~1070 righe. Route da aggiungere:

| Route | Cosa fa |
|---|---|
| `GET /api/omni/scripts` | cartelle di `openmv/` con `main.py`: nome, percorso, prima riga di commento |
| `POST /api/omni/script/new` `{name, template}` | copia `openmv/<template>/main.py` in `openmv/<name>/` (nome come gli sketch: minuscole, cifre, `_`) |
| `POST /api/omni/script/folder` `{name}` | apre la cartella (`open_folder`) |
| `POST /api/omni/preview` `{config o robot, pose, ball, light, flicker, audience, framesize?}` | **lavoro**: compila `omni_preview`, scrive un mondo temporaneo da `worlds/omni_preview.wbt` con `robots.set_fields(world, config, fields, "PREVIEW")` (forzando `omniCamera TRUE`), `controllerArgs` = `logs/omni_preview/<stamp>` + posa, e i campi di `RCJHall`/`RCJAudience`; lancia Webots **veloce** (`match.webots_command(webots, path, fast=True)`, come il controllo regolamento); risultato: percorsi di `.bmp` e `.json` |
| `POST /api/omni/offline` `{script, photos, frames}` | lancia `runner.py --offline` (con `sys.executable`, `PYTHONHASHSEED=0`, timeout ~120 s) e restituisce print, uart (decodificato se è un pacchetto `icaro_base`), errori, fps, ultimo fotogramma. Meglio **non** come lavoro, così funziona anche durante una partita |
| `GET /api/omni/photos` | foto in `logs/omni_photos/` + `logs/omni_*_raw.bmp` + anteprime in `logs/omni_preview/` |
| `POST /api/upload?kind=photo&name=...` | oggi `upload_name()` forza `.csv`: aggiungi un ramo per le foto (`.bmp`, in `logs/omni_photos/`). Il browser decodifica JPG/PNG/BMP con un `<canvas>` e manda un BMP a 24 bit |
| `GET /api/omni/lab?photo=...` | piani L, A, B della foto calcolati **dalla libreria** (`libraries/openmv_sim/image.py`, stessa conversione di OpenMV), in base64: la pagina li soglia in diretta coi cursori |
| `POST /api/omni/blobs` `{photo, thresholds, pixels_threshold, roi}` | `find_blobs` della libreria: rettangoli, centri, pixel |
| `POST /api/omni/live` `{sketch, robot, script, light, flicker, audience}` | **lavoro**: come `try_sketch` (mondo `striker_demo` con la finestra di Webots) ma con `omniCamera TRUE` e `omniScript`; finisce quando si chiude Webots. Default sketch `esempio_camera` |
| `POST /api/omni/snap` `{robot}` | crea `logs/omni_<robot>.snap`, aspetta (max ~3 s) che `omni_<robot>_raw.bmp` sia nuovo, lo copia in `logs/omni_photos/<data>.bmp` |

Partita: `match_job` accetta `yellow_camera`/`blue_camera` (nome di uno script di `openmv/`)
e li passa a `match.play`, che imposta `omniScript` sui robot di quella squadra; e accetta
`light`, `flicker`, `audience` (§5.3).

Test in `tests/unit/test_app.py` (lo schema c'è già: server vero su porta 0 con `Client`):
elenco script, nuovo script, upload foto, offline sulla foto di prova
`tests/unit/data/omni_fixture.bmp.gz` (decompressa in una cartella temporanea), LAB e blob
della palla nella posizione nota (vedi `tests/unit/test_openmv_examples.py` per posa e
oggetti della foto), errori per nomi e percorsi non validi. Il test "ogni chiamata della
pagina esiste nel server" controlla anche le route nuove usate da `app.js`.

**Selftest** (`app/icaro_app.py --selftest`, gira in `make test`): aggiungi un'anteprima della
camera (lavoro `omni/preview`, controlla che `.bmp` e `.json` esistano e che il raggio
dell'anello sia sensato) e una prova su foto (offline sul `.bmp` dell'anteprima con
`icaro_base`, almeno un pacchetto valido).

### 5.2 App: pagina (passo 12)

File: `app/ui/index.html`, `app/ui/app.js` (JavaScript semplice, nessuna libreria, funzione
`el()` per creare i nodi, `api()` per le chiamate, `follow()`/`poll()` per i lavori, `store`
per ricordare le scelte), `app/ui/style.css`. Testi in italiano.

- **Scheda Robot**: card "Anteprima camera", visibile solo con `omniCamera` spuntato (c'è già
  `SHOW_IF` per i campi omni). Pulsante che manda la configurazione **del modulo** (anche non
  salvata) a `/api/omni/preview`; posa del robot e della palla (numeri con default);
  immagine con sopra un `<canvas>` con i cerchi `iso` (25, 50, 100, 150 cm) e i numeri:
  raggio dell'anello, decentramento, px per cm a 1 m, fin dove vede, fps, tabella
  `floor_table`. Con lo sporco a 0,8 l'immagine deve diventare più slavata (verifica a vista).
- **Scheda Camera** (nuova, `data-tab="camera"`):
  - script: elenco, "Nuovo da modello", "Apri cartella";
  - **Su foto**: scegli foto (libreria o caricata), script, numero di fotogrammi → mostra
    l'ultimo framebuffer, print, pacchetti decodificati, errori con riga;
  - **In campo**: avvia il lavoro `omni/live`; ogni ~300 ms ricarica
    `/logs/omni_<robot>.bmp?ts=...` e `/logs/omni_<robot>.json`; mostra fps, ritardo, byte
    ricevuti/persi e l'ultimo pacchetto `icaro_base` decodificato (angoli e distanze);
  - **Editor delle soglie LAB**: 6 cursori (L min/max, A min/max, B min/max), maschera in
    diretta dai piani LAB del server, "prendi dal riquadro" (trascini sull'immagine: soglie dai
    percentili 2-98 % dei pixel del riquadro), "Copia" della tupla `(L_min, L_max, A_min,
    A_max, B_min, B_max)`, blob dal server dopo una pausa dei cursori;
  - **Salva foto** (`/api/omni/snap`);
  - **Confronta con foto vera**: due foto affiancate e sovrapposte con un cursore (CSS `clip-path`).
- **Partita**: per squadra un menu "Script camera", visibile solo se la configurazione del
  robot ha `omniCamera` vero; sezione "Ambiente": luce (normale, scarsa, forte, finestra),
  sfarfallio (0..0,3), pubblico (sì/no). Le stesse opzioni nell'anteprima e nella scheda Camera.

### 5.3 Ambiente nella partita (resto del passo 13)

`scripts/match.py`: aggiungi `--yellow-camera NOME`, `--blue-camera NOME`, `--light
{normale,scarsa,forte,finestra}`, `--flicker 0..1`, `--audience`. Nel testo del mondo:
- campi di `RCJHall { }`: sostituisci il blocco `RCJHall {...}` con i campi scritti
  (`light "scarsa"`, `flicker 0.1`, `mainsHz 50`);
- pubblico: aggiungi `EXTERNPROTO "../protos/RCJAudience.proto"` dopo le altre righe
  EXTERNPROTO e un nodo `RCJAudience { }` dopo `RCJHall`;
- script camera: `omniScript "<nome>"` sui robot della squadra (DEF `Y1`, `Y2` o `B1`, `B2`)
  con `robots.set_fields(world, {"omniScript": nome}, fields, def_name)` (il nome deve
  rispettare `PLAIN_TEXT` di `robots.py`: niente "/").
Test in `tests/unit/test_match_launcher.py` (lavora sul testo del mondo, senza Webots).

### 5.4 Documenti (passo 14)

- `docs/SPEC.md`: nuova **§4.5 Camera omnidirezionale** (catena, campi del PROTO, file in
  `logs/`, protocollo, tempi, limiti: zona cieca, prestazioni, mondi con le luci) e **§4.6
  Sala** (`RCJHall`, `RCJAudience`). `runner.py` e i PROTO citano già questi numeri di
  paragrafo. Aggiorna la riga "Camera (opzionale, dopo)" della tabella dei sensori.
- `docs/TARATURA.md`: sezione **"Camera omnidirezionale"** (`knobs.py` la cita già): foto di
  riferimento dalla OpenMV vera nella stessa posa (confronta nella scheda Camera), misura
  degli fps con `clock.fps()` sulla camera vera contro la simulata (costi in `models.py`),
  tabella delle distanze con `taratura_distanze`, misure dello specchio (profilo r, z col
  calibro o dal CAD in `omniMirrorProfile`).
- `docs/SVILUPPO.md`: architettura della camera (§3 di questo file), come aggiungere un
  modello OpenMV o una funzione della libreria immagine, come si scrivono i test.
- `README.md`: una riga "Camera" (scheda nuova dell'app).
- `docs/ROADMAP.md`: **Fase 11** con le caselle e l'accettazione (i test elencati in §6).
- `CLAUDE.md`: togli la sezione "Lavoro in corso" quando tutto è finito.
- Opzionale (nel piano): configurazioni pronte in `robots/`: `omni_tornito` (default),
  `omni_cono_stampato` (cono stampato e cromato, supporto a 3 colonnine), `omni_iperbolico`
  (specchio commerciale ideale, vetro).

## 6. Test della camera (tutti verdi a `afbd6de`)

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
- Push solo su `claude/hopeful-hamilton-h9bm12`; niente force push. La PR solo se la chiede l'utente.
- Fine lavoro: sezione **"Verifica a vista su macOS"** nella relazione, per esempio:
  scheda Camera → script `icaro_base` → "In campo": Webots mostra il robot col tubo
  trasparente e lo specchio; nella pagina l'immagine della OpenMV si aggiorna con i riquadri
  su porte e palla; spostando la palla col mouse in Webots il riquadro la segue; nella scheda
  Robot, con lo sporco a 0,8, l'anteprima diventa più slavata.
