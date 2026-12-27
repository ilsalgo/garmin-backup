"""Esecuzione di un backup: elenco, download lento, pausa, arresto prudente."""
import shutil
import threading

from garminconnect import (Garmin, GarminConnectAuthenticationError, GarminConnectNotFoundError,
                           GarminConnectTooManyRequestsError)

from .archive import manual_json, sport_group, unpack_original

PAGE = 100
MIN_FREE = 200 * 1024 * 1024
MAX_ERRORS_IN_A_ROW = 5
FORMATS = {
    "fit": Garmin.ActivityDownloadFormat.ORIGINAL,
    "gpx": Garmin.ActivityDownloadFormat.GPX,
    "tcx": Garmin.ActivityDownloadFormat.TCX,
}


class Stopped(Exception):
    pass


class Job:
    """mode: 'new' | 'all' | 'filter'. Le attività già salvate non si riscaricano mai."""

    kind = "backup"

    def __init__(self, api, archive, formats, mode="new", date_from="", date_to="",
                 groups=(), delay=2.0, on_rate_limit=lambda: None, on_auth_error=lambda: None,
                 others=()):
        self.api, self.archive = api, archive
        self.formats, self.mode, self.delay = list(formats), mode, delay
        self.date_from, self.date_to, self.groups = date_from, date_to, set(groups)
        self.on_rate_limit, self.on_auth_error = on_rate_limit, on_auth_error
        self.others = others  # archivi in altre cartelle, da cui copiare senza riscaricare
        self.run_flag, self.stop_flag = threading.Event(), threading.Event()
        self.run_flag.set()
        self.status, self.message = "listing", ""
        self.found = self.total = self.done = self.saved_now = 0
        self.current, self.errors = "", []
        self.thread = threading.Thread(target=self.run, daemon=True)

    @property
    def active(self):
        return self.status in ("listing", "downloading")

    def snapshot(self):
        return {"kind": self.kind, "status": self.status, "paused": self.active and not self.run_flag.is_set(),
                "message": self.message, "found": self.found, "total": self.total,
                "done": self.done, "saved": self.saved_now, "current": self.current,
                "errors": self.errors[-200:], "errorCount": len(self.errors)}

    def stop(self):
        self.stop_flag.set()
        self.run_flag.set()

    def _checkpoint(self):
        self.run_flag.wait()
        if self.stop_flag.is_set():
            raise Stopped

    def _breathe(self):
        self.stop_flag.wait(self.delay)

    @property
    def _flag(self):
        return "completo:" + "+".join(sorted(self.formats))

    def run(self):
        complete = False
        try:
            todo = self._list()
            self.total, self.status = len(todo), "downloading"
            self._download(todo)
            complete = not self.errors
            self.status = "done"
            self.message = ("Nessuna attività nuova: l'archivio è già aggiornato." if not todo
                            else f"Salvati {self.saved_now} file.")
        except Stopped:
            self.status, self.message = "stopped", "Interrotto. Riprenderà da dove è arrivato."
        except GarminConnectTooManyRequestsError:
            self.on_rate_limit()
            self.status = "error"
            self.message = ("Garmin chiede di rallentare: mi sono fermato. "
                            "I file già salvati sono al sicuro.")
        except GarminConnectAuthenticationError:
            self.on_auth_error()
            self.status, self.message = "error", "L'accesso a Garmin è scaduto: accedi di nuovo."
        except Exception as e:
            self.status, self.message = "error", f"Backup interrotto: {e}"
        finally:
            self.current = ""
            self._finish(complete)

    def _finish(self, complete):
        # Il segno "completo" permette a 'new' di fermarsi presto senza lasciare buchi.
        try:
            if self.mode != "filter":
                self.archive.set_meta(self._flag, "1" if complete else None)
            elif self.saved_now:
                self.archive.set_meta(self._flag, None)
            if self.saved_now:
                self.archive.write_csv()
        except Exception as e:
            self.message += f" (indice non aggiornato: {e})"

    def _wanted(self, act):
        if self.mode != "filter":
            return True
        day = (act.get("startTimeLocal") or "")[:10]
        return ((not self.date_from or day >= self.date_from)
                and (not self.date_to or day <= self.date_to)
                and (not self.groups or sport_group(act) in self.groups))

    def _list(self):
        saved = self.archive.saved()
        may_stop_early = self.mode == "new" and self.archive.get_meta(self._flag)
        todo, seen, start = [], set(), 0
        while True:
            self._checkpoint()
            page = self.api.get_activities(start, PAGE)
            if not isinstance(page, list):
                raise ValueError("elenco attività non valido")
            fresh = False
            for act in page:
                aid = int(act["activityId"])
                if aid in seen:
                    continue
                seen.add(aid)
                missing = [f for f in self.formats if (aid, f) not in saved]
                fresh = fresh or bool(missing)
                if self._wanted(act):
                    self.found += 1
                    todo += [(act, f) for f in missing]
            oldest = (page[-1].get("startTimeLocal") or "")[:10] if page else ""
            if (len(page) < PAGE or (may_stop_early and not fresh)
                    or (self.mode == "filter" and self.date_from and oldest
                        and oldest < self.date_from)):
                return todo
            start += PAGE
            self._breathe()

    def _download(self, todo):
        in_a_row = 0
        for act, fmt in todo:
            self._checkpoint()
            if shutil.disk_usage(self.archive.folder).free < MIN_FREE:
                raise OSError("spazio su disco quasi esaurito (meno di 200 MB liberi)")
            self.current = f"{(act.get('startTimeLocal') or '')[:10]} · {act.get('activityName') or 'Attività'}"
            asked = True
            try:
                copy = next(filter(None, (o.read(int(act["activityId"]), fmt) for o in self.others)), None)
                if copy:
                    parts, asked = copy, False
                elif act.get("manualActivity"):
                    parts, asked = manual_json(act), False
                else:
                    try:
                        data = self.api.download_activity(str(act["activityId"]), FORMATS[fmt])
                        if not data:
                            raise ValueError("file vuoto")
                        parts = unpack_original(data) if fmt == "fit" else [(fmt, data)]
                    except GarminConnectNotFoundError:
                        parts = manual_json(act)  # nessun file su Garmin: salva i dati
                self.archive.store(act, fmt, parts)
                self.saved_now += 1
                in_a_row = 0
            except (GarminConnectTooManyRequestsError, GarminConnectAuthenticationError, OSError):
                raise
            except Exception as e:
                self.errors.append({"activity": self.current, "format": fmt, "error": str(e)[:300]})
                in_a_row += 1
                if in_a_row >= MAX_ERRORS_IN_A_ROW:
                    raise RuntimeError("troppi errori di fila, meglio riprovare più tardi") from e
            self.done += 1
            if asked:
                self._breathe()
