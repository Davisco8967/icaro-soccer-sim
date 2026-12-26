# Librerie Arduino

Qui vanno le librerie Arduino che usano gli sketch (per esempio Adafruit BNO055), una cartella
per libreria, come nella cartella `libraries` dell'Arduino IDE: copiala da lì, scaricala con
`git clone` o scompatta lo zip. Basta l'`#include` nello sketch: la compilazione trova la
libreria e i suoi file (`scripts/sketches.py`).

Funzionano le librerie che usano le funzioni di Arduino (`Wire`, `SPI`, `Serial`...); quelle
che scrivono nei registri del chip non compilano (per le strisce LED il simulatore ha già la sua
`Adafruit_NeoPixel`). Sul bus I2C rispondono i dispositivi dei collegamenti del robot: la BNO055, un
display SSD1306 e i sensori descritti da un file di `componenti/`. Dettagli in `docs/SVILUPPO.md` ("Librerie Arduino").
