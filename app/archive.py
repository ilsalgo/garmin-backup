"""Archivio locale: nomi dei file, scrittura sicura e indice delle attività."""
import contextlib
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import threading
import unicodedata
import zipfile
from contextlib import closing
from pathlib import Path

from .browse import is_drive

DB_NAME = ".garmin-backup.db"

SPORTS = {
    "running": "corsa", "trail_running": "trail", "treadmill_running": "tapis-roulant",
    "track_running": "corsa-pista", "indoor_running": "corsa-indoor",
    "cycling": "bici", "road_biking": "bici-strada", "mountain_biking": "mtb",
    "gravel_cycling": "gravel", "indoor_cycling": "bici-indoor", "virtual_ride": "bici-virtuale",
    "e_bike_fitness": "e-bike", "e_bike_mountain": "e-mtb",
    "walking": "camminata", "hiking": "escursione",
    "lap_swimming": "nuoto-piscina", "open_water_swimming": "nuoto-acque-libere",
    "strength_training": "forza", "indoor_cardio": "cardio", "yoga": "yoga",
    "multi_sport": "multisport", "virtual_run": "corsa-virtuale", "street_running": "corsa-strada",
    "elliptical": "ellittica", "fitness_equipment": "attrezzi", "breathwork": "respirazione",
    "tennis_v2": "tennis", "other": "altro",
}
GROUPS = ("corsa", "bici", "nuoto", "camminata", "palestra", "altro")


def type_key(act):
    return (act.get("activityType") or {}).get("typeKey") or "altro"


def sport_label(act):
    return SPORTS.get(type_key(act), type_key(act).replace("_", "-"))


def sport_group(act):
    k = type_key(act)
    if "running" in k or k == "virtual_run":
        return "corsa"
    if "cycling" in k or "biking" in k or "bike" in k or k in ("virtual_ride", "bmx"):
        return "bici"
    if "swimming" in k:
        return "nuoto"
    if "walking" in k or "hiking" in k or k == "mountaineering":
        return "camminata"
    if k in ("strength_training", "indoor_cardio", "yoga", "pilates", "hiit", "elliptical",
             "stair_climbing", "indoor_rowing", "fitness_equipment"):
        return "palestra"
    return "altro"


def label_group(label):
    """Gruppo a partire dall'etichetta salvata nell'indice."""
    key = next((k for k, v in SPORTS.items() if v == label), label.replace("-", "_"))
    return sport_group({"activityType": {"typeKey": key}})


def slug(text):
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()[:40] or "altro"


def base_name(act):
    """2026/2026-12-20_0815_corsa_10.2km"""
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)[ T](\d\d):(\d\d)", act.get("startTimeLocal") or "")
    if m:
        y, mo, d, h, mi = m.groups()
        folder, stamp = y, f"{y}-{mo}-{d}_{h}{mi}"
    else:
        folder, stamp = "senza-data", str(int(act["activityId"]))
    name = f"{stamp}_{slug(sport_label(act))}"
    km = (act.get("distance") or 0) / 1000
    if km >= 0.1:
        name += f"_{km:.1f}km"
    return f"{folder}/{name}"


def unpack_original(data):
    """L'originale arrivato da Garmin è uno zip: restituisce [(estensione, bytes)].

    I nomi interni allo zip non vengono mai usati come percorsi.
    """
    if not zipfile.is_zipfile(io.BytesIO(data)):
        if data[8:12] == b".FIT":
            return [("fit", data)]
        raise ValueError("Garmin ha restituito un file non riconosciuto")
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            ext = Path(info.filename).suffix.lower().lstrip(".")
            out.append((ext if ext in ("fit", "gpx", "tcx") else "bin", z.read(info)))
    out = [(e, b) for e, b in out if b]
    if not out:
        raise ValueError("Lo zip ricevuto è vuoto")
    return out


def atomic_write(target, data):
    tmp = target.with_name(f".{target.name}.part")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            with contextlib.suppress(OSError):  # non tutte le cartelle condivise lo supportano
                os.fsync(f.fileno())
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def db_path(folder):
    """L'indice sta con i file, tranne su Google Drive: la sincronizzazione può rovinarlo."""
    if not is_drive(folder):
        return Path(folder) / DB_NAME
    name = hashlib.sha256(str(folder).encode()).hexdigest()[:16]
    return Path.home() / ".local/share/garmin-backup" / f"{name}.db"


class Archive:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.db = db_path(self.folder)
        self.db.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self._db() as c:
            c.execute("CREATE TABLE IF NOT EXISTS activities(id INTEGER PRIMARY KEY, start TEXT,"
                      " sport TEXT, name TEXT, km REAL, seconds REAL)")
            c.execute("CREATE TABLE IF NOT EXISTS files(activity INTEGER, format TEXT, path TEXT,"
                      " PRIMARY KEY(activity, format, path))")
            c.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")

    def _db(self):
        return _Tx(self.db, self.lock)

    def saved(self):
        """Insieme di (id, formato) i cui file sono tutti ancora presenti su disco."""
        with self._db() as c:
            rows = c.execute("SELECT activity, format, path FROM files").fetchall()
        ok, missing = set(), set()
        for aid, fmt, path in rows:
            (ok if (self.folder / path).is_file() else missing).add((aid, fmt))
        return ok - missing

    def get_meta(self, key):
        with self._db() as c:
            row = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row and row[0]

    def set_meta(self, key, value):
        with self._db() as c:
            if value is None:
                c.execute("DELETE FROM meta WHERE key=?", (key,))
            else:
                c.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, value))

    def store(self, act, fmt, parts):
        """Salva i file di un'attività; l'indice si aggiorna solo a scrittura riuscita."""
        aid = int(act["activityId"])
        with self.lock:
            paths = []
            for i, (ext, data) in enumerate(parts):
                stem = base_name(act) + (f"_{i + 1}" if i else "")
                rel = f"{stem}.{ext}"
                if rel in paths or not self._free(rel, aid, data):
                    rel = f"{stem}_{aid}.{ext}"
                self._write(rel, data)
                paths.append(rel)
            with self._db() as c:
                c.execute("INSERT OR REPLACE INTO activities VALUES(?,?,?,?,?,?)",
                          (aid, act.get("startTimeLocal") or "", sport_label(act),
                           act.get("activityName") or "", (act.get("distance") or 0) / 1000,
                           act.get("duration") or 0))
                c.execute("DELETE FROM files WHERE activity=? AND format=?", (aid, fmt))
                c.executemany("INSERT INTO files VALUES(?,?,?)", [(aid, fmt, p) for p in paths])
        return paths

    def _free(self, rel, aid, data):
        """Vero se il nome si può usare senza sovrascrivere un file altrui."""
        target = self.folder / rel
        with self._db() as c:
            owners = {r[0] for r in c.execute("SELECT activity FROM files WHERE path=?", (rel,))}
        if owners - {aid}:
            return False
        return not target.exists() or aid in owners or target.read_bytes() == data

    def _write(self, rel, data):
        target = self.folder / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(target, data)

    def read(self, aid, fmt):
        """[(estensione, bytes)] già in archivio, None se manca qualcosa."""
        with self._db() as c:
            paths = [r[0] for r in c.execute("SELECT path FROM files WHERE activity=? AND format=?"
                                             " ORDER BY rowid", (aid, fmt))]
        try:
            return [(p.rsplit(".", 1)[-1], (self.folder / p).read_bytes()) for p in paths] or None
        except OSError:
            return None

    def rows(self):
        with self._db() as c:
            acts = c.execute("SELECT id,start,sport,name,km,seconds FROM activities"
                             " ORDER BY start DESC").fetchall()
            files = {}
            for aid, path in c.execute("SELECT activity,path FROM files ORDER BY path"):
                files.setdefault(aid, []).append(path)
        return [dict(zip(("id", "start", "sport", "name", "km", "seconds"), a),
                     files=files.get(a[0], []), group=label_group(a[2])) for a in acts]

    def write_csv(self):
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["id", "data", "sport", "nome", "km", "minuti", "file"])
        for r in self.rows():
            name = r["name"]
            if name[:1] in ("=", "+", "-", "@"):  # evita formule nei fogli di calcolo
                name = "'" + name
            w.writerow([r["id"], r["start"], r["sport"], name, f"{r['km']:.2f}".replace(".", ","),
                        round(r["seconds"] / 60), " | ".join(r["files"])])
        self._write("indice.csv", buf.getvalue().encode("utf-8-sig"))


class _Tx:
    def __init__(self, path, lock):
        self.path, self.lock = path, lock

    def __enter__(self):
        self.lock.acquire()
        try:
            self.c = sqlite3.connect(self.path)
        except BaseException:
            self.lock.release()
            raise
        return self.c

    def __exit__(self, exc_type, *_):
        try:
            with closing(self.c):
                self.c.rollback() if exc_type else self.c.commit()
        finally:
            self.lock.release()


def manual_json(act):
    return [("json", json.dumps(act, ensure_ascii=False, indent=2).encode())]
