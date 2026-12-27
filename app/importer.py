"""Importa le attività dallo zip dell'esportazione ufficiale Garmin, senza usare la rete.

I file nello zip non riportano l'ID dell'attività: si abbinano per orario d'inizio,
usando durata e distanza per scegliere fra candidati vicini.
"""
import io
import json
import re
import shutil
import struct
import time
import zipfile
from datetime import datetime
from pathlib import Path

from .job import MIN_FREE, Job, Stopped

FIT_EPOCH = 631065600
ACTIVITY = 4
INT = {1: "B", 2: "H", 4: "I"}


def scan_fit(b):
    """{'start','created','dur','dist'} di un FIT di attività, None per gli altri tipi."""
    if b[8:12] != b".FIT":
        return None
    p, end = b[0], min(len(b), b[0] + struct.unpack("<I", b[4:8])[0])
    defs, file_id, sessions, seen = {}, None, [], 0
    while p < end:
        h = b[p]
        p += 1
        if h & 0x80:
            d = defs[(h >> 5) & 3]
        elif h & 0x40:
            e = ">" if b[p + 1] else "<"
            num, n = struct.unpack(e + "HB", b[p + 2:p + 5])
            p += 5
            fields = [(b[p + 3 * i], b[p + 3 * i + 1]) for i in range(n)]
            p += 3 * n
            size = sum(s for _, s in fields)
            if h & 0x20:
                n = b[p]
                p += 1
                size += sum(b[p + 3 * i + 1] for i in range(n))
                p += 3 * n
            defs[h & 15] = (e, num, fields, size)
            continue
        else:
            d = defs[h & 15]
        if d[1] in (0, 18):
            q, o = p, {}
            for f, s in d[2]:
                if s in INT:
                    o[f] = struct.unpack(d[0] + INT[s], b[q:q + s])[0]
                q += s
            if d[1] == 18:
                sessions.append(o)
            elif file_id is None:
                file_id = o
                if o.get(0) != ACTIVITY:
                    return None
        seen += 1
        if file_id is None and seen > 10:
            return None
        p += d[3]
    if file_id is None:
        return None
    created = file_id.get(4, 0) + FIT_EPOCH
    ok = 0xFFFFFFFF
    return {"created": created,
            "start": sessions[0].get(2, 0) + FIT_EPOCH if sessions else created,
            "dur": sum(s[7] for s in sessions if s.get(7, ok) != ok) / 1000,
            "dist": sum(s[9] for s in sessions if s.get(9, ok) != ok) / 100}


def scan_gpx(b):
    """Usa l'orario del primo punto traccia (quello nei metadati può essere altro)."""
    m = re.search(rb"<trkpt\b.*?<time>\s*([^<]+?)\s*</time>", b, re.S)
    if not m:
        return None
    t = datetime.fromisoformat(m[1].decode().replace("Z", "+00:00"))
    return {"created": t.timestamp(), "start": t.timestamp(), "dur": None, "dist": None}


def to_activity(a):
    """Riepilogo dell'esportazione (ms e cm) nel formato usato dal resto dell'app."""
    out = {"activityId": int(a["activityId"]), "activityName": a.get("name") or "",
           "activityType": {"typeKey": a.get("activityType") or "other"},
           "duration": (a.get("duration") or 0) / 1000, "distance": (a.get("distance") or 0) / 100,
           "gmt": a["startTimeGmt"] / 1000}
    out["startTimeLocal"] = time.strftime(
        "%Y-%m-%d %H:%M:%S", time.gmtime((a.get("startTimeLocal") or a["startTimeGmt"]) / 1000))
    return out


def match(acts, files):
    """Abbinamento uno a uno {indice attività: indice file}, dal più al meno somigliante."""
    pairs = []
    for i, a in enumerate(acts):
        for j, f in enumerate(files):
            dt = min(abs(a["gmt"] - f["start"]), abs(a["gmt"] - f["created"]))
            if dt > 600:
                continue
            dd = ds = 0
            if f["dur"] is not None:
                dd = min(abs(a["duration"] - f["dur"]) / max(a["duration"], 1), 1)
                ds = min(abs(a["distance"] - f["dist"]) / max(a["distance"], 100), 1)
            if dt <= 120 or (f["dur"] is not None and dd < .1 and ds < .1):
                pairs.append((dt + 300 * (dd + ds), i, j))
    out, used = {}, set()
    for _, i, j in sorted(pairs):
        if i not in out and j not in used:
            out[i] = j
            used.add(j)
    return out


class ImportJob(Job):
    kind = "import"

    def __init__(self, path, archive):
        super().__init__(None, archive, ["fit"], "filter", delay=0)
        self.path = Path(path)

    def run(self):
        try:
            with zipfile.ZipFile(self.path) as z:
                self._import(z)
            self.status = "done"
        except Stopped:
            self.status, self.message = "stopped", "Interrotto. Puoi rilanciarlo: riprende da dove è arrivato."
        except (zipfile.BadZipFile, KeyError, struct.error) as e:
            self.status, self.message = "error", f"Lo zip è incompleto o non è un'esportazione Garmin ({e})."
        except Exception as e:
            self.status, self.message = "error", f"Importazione interrotta: {e}"
        finally:
            self.current = ""
            self._finish(False)

    def _import(self, z):
        names = z.namelist()
        acts = {}
        for n in names:
            if n.endswith("_summarizedActivities.json"):
                self._checkpoint()
                for block in json.loads(z.read(n)):
                    for a in block.get("summarizedActivitiesExport", []):
                        acts[int(a["activityId"])] = to_activity(a)
        packs = [n for n in names if "DI-Connect-Uploaded-Files/" in n and n.endswith(".zip")]
        if not acts or not packs:
            raise ValueError("in questo zip non ci sono attività Garmin")
        acts, files, bad = list(acts.values()), [], 0
        for k, pack in enumerate(packs):
            self.current = f"Pacchetto {k + 1} di {len(packs)}"
            with zipfile.ZipFile(io.BytesIO(z.read(pack))) as inner:
                for info in inner.infolist():
                    self._checkpoint()
                    ext = info.filename.rsplit(".", 1)[-1].lower()
                    if ext not in ("fit", "gpx") or info.is_dir():
                        continue
                    try:
                        data = inner.read(info)
                        meta = scan_fit(data) if ext == "fit" else scan_gpx(data)
                    except (KeyError, IndexError, ValueError, struct.error, zipfile.BadZipFile):
                        bad += 1
                        continue
                    if meta:
                        files.append(dict(meta, ext=ext, pack=pack, name=info, size=info.file_size))
                        self.found = len(files)
        self.current = ""
        found, saved = match(acts, files), self.archive.saved()
        todo = sorted((files[j]["pack"], i, j) for i, j in found.items()
                      if (acts[i]["activityId"], "fit") not in saved)
        need = sum(files[j]["size"] for _, _, j in todo)
        if shutil.disk_usage(self.archive.folder).free < need + MIN_FREE:
            raise OSError(f"servono circa {need // 2**20 + 200} MB liberi nella cartella scelta")
        self.total, self.status = len(todo), "downloading"
        inner = opened = None
        for pack, i, j in todo:
            self._checkpoint()
            if pack != opened:
                inner, opened = zipfile.ZipFile(io.BytesIO(z.read(pack))), pack
            a, f = acts[i], files[j]
            self.current = f"{a['startTimeLocal'][:10]} · {a['activityName'] or 'Attività'}"
            self.archive.store(a, "fit", [(f["ext"], inner.read(f["name"]))])
            self.saved_now += 1
            self.done += 1
        for i, a in enumerate(acts):
            if i not in found and (a["activityId"], "fit") not in saved:
                self.errors.append({"activity": f"{a['startTimeLocal'][:10]} · {a['activityName'] or 'Attività'}",
                                    "format": "fit", "error": "nessun file nello zip"})
        self.message = f"Importati {self.saved_now} file; lo zip contiene {len(acts)} attività."
        left = len(files) - len(found)
        if left:
            self.message += f" {left} file non corrispondono ad alcuna attività."
        if bad:
            self.message += f" {bad} file illeggibili."
