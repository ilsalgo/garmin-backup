"""Prova il programma appena creato: controllo interno, poi avvio vero in modalità demo."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "dist"
EXE = (DIST / "GarminBackup.exe" if os.name == "nt" else
       DIST / "Garmin Backup.app/Contents/MacOS/Garmin Backup" if sys.platform == "darwin" else DIST / "GarminBackup")
WANT = ["pagina", "archivio", "excel", "rete", "finestra"]


def main():
    skip = sys.argv[1:]  # es. "finestra" dove non c'è uno schermo
    with tempfile.TemporaryDirectory() as t:
        report = Path(t) / "esito.txt"
        code = subprocess.run([str(EXE), "--self-test", str(report)], timeout=240).returncode
        text = report.read_text("utf-8") if report.is_file() else "nessun esito"
        print(text)
        missing = [w for w in WANT if f"ok {w}" not in text and w not in skip]
        if missing or (code and not skip):
            sys.exit(f"Controllo interno fallito: {missing} (codice {code})")
    p = subprocess.Popen([str(EXE), "--demo", "--no-browser", "--port", "8790"])
    try:
        for _ in range(60):
            time.sleep(1)
            try:
                with urllib.request.urlopen("http://127.0.0.1:8790/api/state", timeout=3) as r:
                    assert json.load(r)["connected"] is False
                break
            except OSError:
                assert p.poll() is None, f"il programma si è chiuso da solo: {p.returncode}"
        else:
            sys.exit("Il programma non risponde")
        time.sleep(2)
        assert p.poll() is None, "il programma si è chiuso da solo"
        # una seconda copia deve accorgersi della prima e uscire
        assert subprocess.run([str(EXE), "--demo", "--no-browser", "--port", "8790"], timeout=60).returncode == 0
        print("ok avvio e doppio avvio")
    finally:
        if os.name == "nt":  # con --onefile il programma vero è un processo figlio
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        else:
            p.terminate()
        p.wait(20)


if __name__ == "__main__":
    main()
