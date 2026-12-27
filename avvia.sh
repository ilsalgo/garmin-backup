#!/bin/sh
# Avvia Garmin Backup; al primo avvio prepara l'ambiente.
set -e
cd "$(dirname "$0")"
if ! .venv/bin/python -c 'import garminconnect, garmin_fit_sdk, openpyxl' 2>/dev/null; then
  echo "Preparo l'ambiente (solo al primo avvio o dopo un aggiornamento)..."
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
exec .venv/bin/python -m app "$@"
