#!/bin/sh
# macOS: double click in Finder to open the I.C.A.RO Sim app in the browser (app/icaro_app.py).
# The first time macOS may refuse it: right click > Open, then Open again.
# Leave the Terminal window open while using the app; close it to quit.
cd "$(dirname "$0")" || exit 1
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
