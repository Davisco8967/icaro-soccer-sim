# Librerie Arduino

Qui vanno le librerie Arduino che usano gli sketch (per esempio Adafruit BNO055), una cartella
per libreria, come nella cartella `libraries` dell'Arduino IDE: copiala da lì, scaricala con
`git clone` o scompatta lo zip. Basta l'`#include` nello sketch: la compilazione trova la
libreria e i suoi file (`scripts/sketches.py`).

Funzionano le librerie che usano le funzioni di Arduino (`Wire`, `SPI`, `Serial`...); quelle
che scrivono nei registri del chip non compilano. Sul bus I2C risponde solo la BNO055 dei
collegamenti del robot. Dettagli in `docs/SVILUPPO.md` ("Librerie Arduino").
