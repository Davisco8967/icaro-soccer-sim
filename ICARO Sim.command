#!/bin/sh
# macOS: double click in Finder to open the I.C.A.RO Sim app in the browser (app/icaro_app.py).
# The first time macOS may refuse it: right click > Open, then Open again (on macOS 15:
# System Settings > Privacy & Security > Open Anyway).
# Leave the Terminal window open while using the app; close it to quit.
cd "$(dirname "$0")" || exit 1
# The single package (scripts/package.py) has Webots inside: it comes first. A zip from the
# browser marks every file as downloaded (quarantine): Webots and the controllers built in
# the package would be stopped by macOS, so the mark goes, once.
if [ -d webots/Webots.app ]; then
  if xattr -p com.apple.quarantine webots/Webots.app >/dev/null 2>&1; then
    echo "Prima apertura del pacchetto: tolgo la quarantena dei file scaricati..."
    xattr -r -d com.apple.quarantine . 2>/dev/null
  fi
  WEBOTS_HOME="$PWD/webots/Webots.app"
  export WEBOTS_HOME
fi
# Python, make and the compiler are those of the Command Line Tools of Apple (not shippable
# in the package): without them, the window to install them opens.
if ! xcode-select -p >/dev/null 2>&1; then
  echo "Mancano i Command Line Tools di Apple (Python, make, compilatore): si apre la finestra"
  echo "per installarli. Finita l'installazione, riapri ICARO Sim. Premi Invio per chiudere."
  xcode-select --install >/dev/null 2>&1
  read -r _
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "Serve Python 3: installa i Command Line Tools (nel Terminale: xcode-select --install)."
  read -r _
  exit 1
fi
python3 app/icaro_app.py "$@"
status=$?
if [ "$status" -ne 0 ]; then
  echo
  echo "ICARO Sim si è chiuso con un errore (codice $status). Premi Invio per chiudere."
  read -r _
fi
exit "$status"
