# I.C.A.RO Soccer Sim

Simulatore [Webots](https://cyberbotics.com) per RoboCupJunior **Soccer Infrared** (regolamento
2026) del team I.C.A.RO: **lo stesso sketch Arduino del robot vero** gioca in un campo 3D
regolamentare, con sensori e fisica realistici e partite 2 v 2 con arbitro automatico.

## Si comincia così

1. Installa **Webots R2025a** ([download](https://github.com/cyberbotics/webots/releases/tag/R2025a)).
   - Mac: anche i Command Line Tools (nel Terminale: `xcode-select --install`).
   - Windows: anche Python 3 da [python.org](https://www.python.org/downloads/windows/), con la
     casella "Add python.exe to PATH" spuntata.
2. Scarica questo progetto (Code → Download ZIP, oppure `git clone`).
3. Doppio clic su **ICARO Sim** (`ICARO Sim.command` su Mac, `ICARO Sim.cmd` su Windows).
   Si apre una pagina nel browser. La prima volta il Mac può rifiutarlo: tasto destro → Apri.
4. Scegli gli sketch delle due squadre e premi **▶ Gioca**.

La finestra del terminale che si apre insieme alla pagina è l'app: lasciala aperta, chiudila
(o premi **Esci** nella pagina) per uscire. Su Linux: `python3 app/icaro_app.py`.

## Cosa si fa nella pagina

| Scheda | A cosa serve |
|---|---|
| **Partita** | Sketch e robot di ogni squadra (con lo script della camera, se il robot ce l'ha), durata, "Guarda in 3D" (Webots in tempo reale) o "Veloce" (solo il risultato), luce della sala e pubblico. Punteggio in diretta, replay e telemetria a un clic, storico delle partite |
| **Sketch** | Crea uno sketch nuovo con un clic, aprilo con il tuo editor (Arduino IDE, VS Code), poi **Prova in campo**: gli errori di compilazione e le stampe `Serial` compaiono nella pagina |
| **Robot** | Cambia il robot senza toccare i file: massa, ruote (3 o 4), motori, sensori, kicker… Salva la configurazione e controlla se rispetta il regolamento. Con la camera omnidirezionale, l'anteprima di cosa vede |
| **Camera** | Gli script della OpenMV (in `openmv/`): provali su una foto, anche della camera vera, e guarda i pacchetti che mandano; trova le soglie LAB trascinando un riquadro sulla palla; guarda la camera in campo e salva le sue foto |
| **Telemetria** | Grafici di sensori e comandi di ogni robot, con zoom, dalle partite o da un CSV caricato |
| **Taratura** | Le prove di `prova_taratura` in simulazione e sul robot vero, poi il confronto: verde ok, rosso da tarare |

Lo sketch che provi è il file `.ino` in `sketches/<nome>/`: è lo stesso che carichi sul robot.
Usa solo `Arduino.h`, `<icaro_hal.h>` e `<icaro_common.h>`.

## Per saperne di più

- [`docs/SVILUPPO.md`](docs/SVILUPPO.md): comandi da terminale, test, struttura del progetto.
- [`docs/TARATURA.md`](docs/TARATURA.md) e [`docs/KNOBS.md`](docs/KNOBS.md): come rendere la
  simulazione uguale al robot vero.
- [`docs/SPEC.md`](docs/SPEC.md): misure e modelli. [`docs/ROADMAP.md`](docs/ROADMAP.md): le fasi del lavoro.
