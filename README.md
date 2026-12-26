# I.C.A.RO Soccer Sim

Simulatore [Webots](https://cyberbotics.com) per RoboCupJunior **Soccer Infrared** (regolamento
2026) del team IKARO (laboratorio I.C.A.RO): **lo stesso sketch Arduino del robot vero** gioca in un campo 3D
regolamentare, con sensori e fisica realistici e partite 2 v 2 con arbitro automatico.

## Si comincia così

**Con l'installer** (Webots e, su Windows, Python sono dentro: non si installa altro):

- Windows: dalla pagina **Releases** scarica `ICARO-Sim-<versione>-windows-setup.exe` e
  aprilo. Non chiede la password di amministratore: installa in
  `%LOCALAPPDATA%\Programs\ICARO-Sim` e mette **ICARO Sim** nel menu Start (e, se vuoi, sul
  desktop). Windows la prima volta può chiedere conferma (Ulteriori informazioni → Esegui
  comunque). Una versione nuova si installa sopra la vecchia: robot, log e sketch restano.
- Mac: scarica `ICARO-Sim-<versione>-mac.dmg`, aprilo e trascina **ICARO Sim** in
  Applicazioni. La prima volta macOS può rifiutarlo: Impostazioni di Sistema → Privacy e
  sicurezza → Apri comunque. Al primo avvio (e a ogni versione nuova) ICARO Sim prepara la sua
  cartella di lavoro `~/Library/ICARO-Sim` (qualche decina di secondi), poi si apre il
  Terminale e la pagina nel browser. Servono i Command Line Tools di Apple, come sotto.

Poi scegli gli sketch delle due squadre e premi **▶ Gioca**. La prima volta il riquadro **Primi
passi** in cima alla pagina dice cosa fare, un passo alla volta (compilare, una partita di prova,
il tuo codice).

**Con il pacchetto unico** (lo stesso, in uno zip da estrarre):

1. Dalla pagina **Releases** del repository scarica `ICARO-Sim-<versione>-mac.zip` o
   `ICARO-Sim-<versione>-windows.zip` ed estrailo.
   - Windows: se dice che un percorso è troppo lungo, estrai in una cartella corta, ad esempio
     `C:\ICARO`.
2. Nella cartella `ICARO-Sim` doppio clic su **ICARO Sim** (`ICARO Sim.command` su Mac,
   `ICARO Sim.cmd` su Windows). L'app si apre in una finestra sua, come un programma (senza
   schede né barra degli indirizzi), con Microsoft Edge su Windows e con Chrome, Edge, Brave o
   Chromium su Mac se c'è; altrimenti si apre una pagina nel browser.
   - Mac: la prima volta può rifiutarlo. Tasto destro → Apri, poi Apri (su macOS 15:
     Impostazioni di Sistema → Privacy e sicurezza → Apri comunque). Al primo avvio ICARO Sim
     toglie il segno "scaricato da internet" da Webots e dai controller (qualche secondo).
   - Mac: servono i Command Line Tools di Apple (Python, make e compilatore), che non si possono
     mettere nel pacchetto. Se mancano, ICARO Sim apre la finestra per installarli; finita
     l'installazione, riaprilo.
   - Windows: la prima volta può chiedere conferma (Ulteriori informazioni → Esegui comunque).
3. Scegli gli sketch delle due squadre e premi **▶ Gioca**.

**Senza pacchetto** (chi lavora sul simulatore):

1. Installa **Webots R2027a** ([download](https://github.com/cyberbotics/webots/releases/tag/R2027a)).
   - Mac: anche i Command Line Tools (nel Terminale: `xcode-select --install`).
   - Windows: anche Python 3 da [python.org](https://www.python.org/downloads/windows/), con la
     casella "Add python.exe to PATH" spuntata.
2. Scarica questo progetto (Code → Download ZIP, oppure `git clone`).
3. Doppio clic su **ICARO Sim**, come sopra.

La finestra del terminale che si apre insieme alla pagina è l'app: lasciala aperta, chiudila
(o premi **Esci** nella pagina) per uscire. Su Linux: `python3 app/icaro_app.py`.

Mac con macOS 15.8, 26.7 o successivi: Webots R2027a aperto a mano (doppio clic su Webots o su
un mondo) si chiude subito con "failed to open TCP server in the port range [1234-1244]". Non
dipende da noi: lo provoca un cambiamento di macOS. Le partite e i mondi aperti da ICARO Sim
partono lo stesso, perché l'app lancia Webots con una piccola correzione
(`tools/macos/connect_fix.c`, dettagli in `docs/SVILUPPO.md`).

## Cosa si fa nella pagina

| Scheda | A cosa serve |
|---|---|
| **Inizio** | Da dove si parte: il vostro progetto, l'ultima partita che si rigioca sul campo, cosa fare adesso e il robot con i suoi numeri (velocità, massa, avvisi) |
| **Partita** | Sketch e robot di ogni squadra, anche diversi tra robot 1 e robot 2 (togli "uguale al robot 1": attaccante + portiere), con lo script della camera se il robot ce l'ha; durata, "Guarda in 3D" (Webots in tempo reale, senza finestre di benvenuto; "solo campo" per la sola vista 3D) o "Veloce" (solo il risultato), luce della sala e pubblico. Campo 2D dal vivo con punteggio e tempo, anche in "Veloce"; per le partite dello storico **replay 2D** con barra del tempo, eventi, scie, mappa di calore e cursore condiviso con la telemetria; replay 3D e telemetria a un clic. Durante la partita fai l'arbitro: **Pausa**, **Riprendi**, **Kick-off neutro**, **Robot danneggiato**. **Serie di partite** per confrontare due versioni: molte partite veloci con semi diversi, vinte/pari/perse, differenza reti con intervallo al 95% e verdetto ("A è meglio", "gioca più partite"...) |
| **Palestra** | Un caso preciso provato tante volte: disegni la situazione sul campo (o la prendi dal replay di una partita), scegli lo sketch e scopri quante volte riesce, e quale di due versioni va meglio sulle stesse prove. "Prova tutte" controlla che la versione nuova non abbia rotto niente. **Regola da solo i numeri**: scegli velocità, soglie e guadagni dello sketch e il computer cerca i valori migliori, li verifica su prove mai viste e ne fa uno sketch nuovo |
| **Codice** | Crea uno sketch nuovo con un clic (un progetto PlatformIO) o **importa il progetto PlatformIO del robot**, aprilo in VS Code, poi **Prova in campo**: gli errori di compilazione e le stampe `Serial` compaiono nella pagina |
| **Costruttore** | Cambia il robot senza toccare i file: massa, ruote (3 o 4), motori, sensori, kicker… Sceglie i **componenti** (scheda, driver, motori, ruote, kicker, sensori, batteria) e ne crea di nuovi dai numeri del datasheet con **+ Nuovo componente**, anche partendo da uno che c'è già. Salva la configurazione e controlla se rispetta il regolamento (misure, massa, zona di cattura, LED rossi da coprire). Con la camera omnidirezionale, l'anteprima di cosa vede |
| **Campo di prova** | Un campo sempre acceso con quattro robot: carica uno sketch su un robot (o fai Upload da PlatformIO con "Collega PlatformIO", o Carica dall'Arduino IDE 2 con "Installa per l'Arduino IDE"), apri il suo Serial come il Serial Monitor, riavvialo, rimetti palla e robot a posto. **Sensori e pin dal vivo**: cosa legge e comanda il programma (motori, IR, linea, ultrasuoni, LED, pin del Teensy virtuale) 4 volte al secondo. **Comandi e display**: muovi interruttori, pulsanti e potenziometri, vedi l'OLED, le strisce LED e chi risponde sul bus I2C. I robot possono essere quelli del Costruttore. I programmi caricati possono poi giocare nella Partita |
| **Camera** | Gli script della OpenMV (in `openmv/`): provali su una foto, anche della camera vera, e guarda i pacchetti che mandano; trova le soglie LAB trascinando un riquadro sulla palla; guarda la camera in campo e salva le sue foto |
| **Telemetria** | Grafici di sensori e comandi di ogni robot, con zoom, dalle partite o da un CSV caricato; il cursore segue il replay 2D della partita |
| **Taratura** | Le prove di `prova_taratura` in simulazione e sul robot vero, poi il confronto: verde ok, rosso da tarare |

Lo sketch che provi è un progetto PlatformIO in `sketches/<nome>/` (`platformio.ini`,
`src/*.cpp`, `include/*.h`, `lib/`): lo stesso codice che da VS Code carichi sul Teensy. Usa i
pin del Teensy 4.1 o 4.0 come sul robot vero (la scheda è `board = ...` di `platformio.ini`, i
pin dei sensori sono in "Collegamenti e pin" del Costruttore), oppure `<icaro_hal.h>` e
`<icaro_common.h>`. Esempio: `esempio_teensy`. Gli sketch `.ino` di prima funzionano ancora.
Dettagli in [`docs/SVILUPPO.md`](docs/SVILUPPO.md), "Progetti PlatformIO".

## Limiti

Il robot simulato esegue il tuo codice sul computer, non su un Teensy. Quasi tutto va come sul
vero; queste cose no:

- **Attese a vuoto.** Il tempo simulato passa solo dentro le chiamate ad Arduino (`delay`,
  `micros`, `digitalRead`...). Un ciclo che non ne chiama nessuna, come `while (!flag) {}`
  in attesa di un interrupt, blocca il robot. Metti `delayMicroseconds(10)` o `micros()`
  nel ciclo. Aspettare la seriale (`while (!Serial1.available()) {}`) invece funziona.
- **Tempo di calcolo.** Ogni chiamata ad Arduino costa il tempo misurato sul Teensy; i calcoli
  tra una chiamata e l'altra no. Uno sketch troppo lento sul vero può sembrare veloce qui.
- **Registri e assembly.** I registri del processore (`GPIO6_DR`, `CORE_PIN13_PORTREG`...)
  e `asm` non compilano: usa `digitalReadFast`/`digitalWriteFast`. `ARM_DWT_CYCCNT` c'è.
- **Memoria.** Il limite di RAM e flash del Teensy non c'è; `DMAMEM`, `EXTMEM` e `FLASHMEM`
  non fanno niente. Controlla la memoria compilando per il Teensy vero.
- **Librerie.** Quelle del progetto in `lib/` e quelle di `lib_deps` già scaricate da
  PlatformIO (`.pio/libdeps/`, dopo il primo build in VS Code); quelle comuni nella cartella
  `librerie/` (pulsante "Apri librerie" nella sezione Codice), una cartella per libreria.
  Compilano se usano le funzioni di Arduino (`Wire`, `SPI`, `Serial`...), non se parlano con i
  registri del chip. Sul bus I2C risponde solo la BNO055 dei collegamenti: un altro
  dispositivo dà NACK, come se non fosse collegato.
- **BNO055.** È calibrata da subito e la fusione è ideale (stessa deriva e rumore di
  `headingDeg()`); niente pin INT, modi di risparmio, rumore su rollio, beccheggio e assi x/y,
  disturbi magnetici del robot.
- **Upload e Serial Monitor.** Dall'app, da PlatformIO (ambiente `env:sim`, pulsante
  "Collega PlatformIO" nella scheda Campo di prova) e dall'Arduino IDE 2 (scheda "ICARO Sim ·
  Teensy 4.1 (virtuale)", pulsante "Installa per l'Arduino IDE"). Il programma va sul robot
  simulato solo con l'app aperta; le porte sono "ICARO Sim · giallo 1"… nell'Arduino IDE e
  `socket://localhost:8651`…`8654` in PlatformIO, non porte COM. Dopo la compilazione l'IDE
  non mostra flash e RAM del Teensy: il programma è per il computer.

## Per saperne di più

- [`docs/SVILUPPO.md`](docs/SVILUPPO.md): comandi da terminale, test, struttura del progetto.
- [`docs/TARATURA.md`](docs/TARATURA.md) e [`docs/KNOBS.md`](docs/KNOBS.md): come rendere la
  simulazione uguale al robot vero.
- [`docs/SPEC.md`](docs/SPEC.md): misure e modelli. [`docs/ROADMAP.md`](docs/ROADMAP.md): le fasi del lavoro.
