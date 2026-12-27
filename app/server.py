"""Server locale (solo 127.0.0.1) e stato dell'applicazione."""
import argparse
import json
import logging
import os
import secrets
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from garminconnect import (Garmin, GarminConnectAuthenticationError,
                           GarminConnectTooManyRequestsError)

from . import __version__, browse, fitprofile
from .archive import GROUPS, Archive, db_path
from .excel import ExcelJob
from .importer import ImportJob
from .job import FORMATS, Job
from .system import FROZEN, MAC, WINDOWS, open_browser, open_external

WEB = Path(__file__).parent / "web"
TYPES = {"index.html": "text/html", "app.js": "text/javascript", "style.css": "text/css",
         "archivo.woff2": "font/woff2"}
DELAYS = {"prudente": 4.0, "normale": 2.0}
COOLDOWN = 3600


class UserError(Exception):
    """Errore da mostrare così com'è."""


class GarminAuth:
    """Accesso reale. La password resta in memoria solo per la durata del login."""

    def __init__(self, store="~/.garminconnect"):
        self.store = str(Path(store).expanduser())
        self.pending = None

    def has_saved(self):
        return (Path(self.store) / "garmin_tokens.json").is_file()

    def _keep(self, g):
        g.password = None
        g.client.dump(self.store)
        g.client.load(self.store)  # d'ora in poi il token rinnovato si salva da solo
        self.pending = None
        return g

    def login(self, email, password):
        self.pending = None
        g = Garmin(email, password, return_on_mfa=True)
        status, state = g.login()
        if status == "needs_mfa":
            self.pending = (g, state)
            return None
        return self._keep(g)

    def resume(self, code):
        if not self.pending:
            raise UserError("La richiesta del codice è scaduta: ripeti l'accesso.")
        g, state = self.pending
        g.resume_login(state, code)
        return self._keep(g)

    def saved(self):
        g = Garmin()
        g.login(self.store)
        return g


class App:
    def __init__(self, auth, config, default_folder, delays=DELAYS):
        self.auth, self.config, self.delays = auth, Path(config), delays
        self.key = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.api = self.job = None
        self.fit_missing = fitprofile.missing()
        self.settings = {"folder": str(default_folder), "formats": ["fit"],
                         "pace": "prudente", "blockedUntil": 0, "folders": [], "zip": "",
                         "excelFolder": str(default_folder), "excelName": "Attività Garmin.xlsx",
                         "excelAuto": False}
        try:
            self.settings.update(json.loads(self.config.read_text()))
        except (OSError, ValueError):
            pass
        if not self.config.exists() or "excelFolder" not in self._stored():
            self.settings["excelFolder"] = self.settings["folder"]

    def _stored(self):
        try:
            return json.loads(self.config.read_text())
        except (OSError, ValueError):
            return {}

    def save_settings(self):
        self.config.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.config.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.settings, indent=2))
        os.replace(tmp, self.config)

    def block(self):
        self.settings["blockedUntil"] = int(time.time()) + COOLDOWN
        self.save_settings()

    def drop_api(self):
        self.api = None

    def check_block(self):
        left = self.settings["blockedUntil"] - time.time()
        if left > 0:
            raise UserError(f"Garmin ha chiesto di rallentare: riprova tra {int(left // 60) + 1} minuti.")

    def state(self, _=None):
        return {"connected": self.api is not None, "savedLogin": self.auth.has_saved(),
                "name": getattr(self.api, "full_name", None) or "", "settings": self.settings,
                "fitMissing": self.fit_missing, "now": int(time.time()), "job": self.job.snapshot() if self.job else None}

    def _connect(self, action):
        if not self.lock.acquire(blocking=False):
            raise UserError("C'è già un'operazione in corso.")
        try:
            if self.job and self.job.active:
                raise UserError("Prima ferma il backup in corso.")
            self.check_block()
            try:
                api = action()
            except GarminConnectTooManyRequestsError:
                self.block()
                raise UserError("Garmin sta limitando gli accessi. Non insistere: "
                                "l'app aspetterà un'ora prima di riprovare.")
            except GarminConnectAuthenticationError:
                raise UserError("Accesso rifiutato: controlla i dati inseriti. "
                                "Evita molti tentativi di fila.")
            except UserError:
                raise
            except Exception as e:
                logging.warning("Accesso non riuscito: %s", type(e).__name__)
                raise UserError("Non riesco a collegarmi a Garmin. Controlla la connessione "
                                "e riprova tra qualche minuto.")
            if api is None:
                return {"mfa": True}
            self.api = api
            return {"mfa": False}
        finally:
            self.lock.release()

    def login(self, b):
        email, password = str(b.get("email", "")).strip(), str(b.get("password", ""))
        if not email or not password:
            raise UserError("Inserisci email e password.")
        return self._connect(lambda: self.auth.login(email, password))

    def mfa(self, b):
        code = str(b.get("code", "")).strip()
        if not code:
            raise UserError("Inserisci il codice.")
        return self._connect(lambda: self.auth.resume(code))

    def use_saved(self, _):
        return self._connect(self.auth.saved)

    def start(self, b):
        formats = [f for f in FORMATS if f in (b.get("formats") or [])]
        if not formats:
            raise UserError("Scegli almeno un formato.")
        mode = b.get("mode")
        if mode not in ("new", "all", "filter"):
            raise UserError("Scegli cosa scaricare.")
        d1, d2 = str(b.get("from") or ""), str(b.get("to") or "")
        if d1 and d2 and d1 > d2:
            raise UserError("La data iniziale viene dopo quella finale.")
        pace = b.get("pace") if b.get("pace") in self.delays else "prudente"
        with self.lock:
            self._idle()
            if not self.api:
                raise UserError("Prima accedi a Garmin.")
            self.check_block()
            archive = self._open_archive()
            self.settings.update(formats=formats, pace=pace)
            self.save_settings()
            self.job = Job(self.api, archive, formats, mode, d1, d2,
                           [g for g in GROUPS if g in (b.get("groups") or [])],
                           self.delays[pace], self.block, self.drop_api, self._other_archives())
            self._launch()
        return {}

    def import_zip(self, b):
        path = Path(str(b.get("path") or "").strip()).expanduser()
        if not path.is_file():
            raise UserError(f"Non trovo il file {path}. Sceglilo di nuovo con «Sfoglia…».")
        with self.lock:
            self._idle()
            self.job = ImportJob(path, self._open_archive())
            self.settings["zip"] = str(path)
            self.save_settings()
            self._launch()
        return {}

    def _launch(self):
        self.job.thread = threading.Thread(target=self._run, args=(self.job,), daemon=True)
        self.job.thread.start()

    def _run(self, job):
        job.run()
        self.fit_missing = self.fit_missing and fitprofile.missing()
        if job.kind == "excel" or not job.saved_now or not self.settings["excelAuto"]:
            return
        with self.lock:
            if self.job is not job:
                return
            before = job.message
            if job.errors:
                before += f" {len(job.errors)} attività senza file."
            self.job = follow = ExcelJob(job.archive, self._excel_path(), before)
        follow.run()

    def _excel_path(self):
        return Path(self.settings["excelFolder"]) / self.settings["excelName"]

    def excel_settings(self, b):
        folder = Path(str(b.get("folder") or "").strip()).expanduser()
        name = str(b.get("name") or "").strip()
        if not folder.is_absolute():
            raise UserError("Scegli la cartella del file Excel.")
        if name.lower().endswith((".xls", ".xlsx")):
            name = name.rsplit(".", 1)[0].strip()
        if not name or name.startswith(".") or any(c in name for c in '/\\:*?"<>|'):
            raise UserError("Il nome del file Excel non è valido.")
        self.settings.update(excelFolder=str(folder), excelName=name + ".xlsx", excelAuto=bool(b.get("auto")))
        self.save_settings()
        return {}

    def excel(self, b):
        with self.lock:
            self._idle()
            self.excel_settings(b)
            if not self._has_archive(self.settings["folder"]):
                raise UserError("L'archivio è vuoto: prima fai un backup o importa lo zip.")
            self.job = ExcelJob(self._open_archive(), self._excel_path())
            self._launch()
        return {}

    def set_folder(self, b):
        folder = Path(str(b.get("path") or "").strip()).expanduser()
        if not folder.is_absolute():
            raise UserError("Scegli una cartella.")
        with self.lock:
            self._idle()
            old = self.settings["folder"]
            if str(folder) != old:
                known = [f for f in [old, *self.settings["folders"]] if f != str(folder)]
                self.settings["folders"] = list(dict.fromkeys(known))[:10]
                self.settings["folder"] = str(folder)
                self.save_settings()
        return {}

    @staticmethod
    def _has_archive(folder):
        return Path(folder).is_dir() and db_path(folder).is_file()

    def _other_archives(self):
        return [Archive(f) for f in self.settings["folders"] if self._has_archive(f)]

    def browse(self, b):
        ext = b.get("ext") if b.get("ext") in (".zip", ".xlsx") else ""
        return browse.listing(str(b.get("path") or ""), ext)

    def mkdir(self, b):
        name = str(b.get("name") or "").strip()
        if not name or name.startswith(".") or any(c in name for c in '/\\:*?"<>|'):
            raise UserError("Nome della cartella non valido.")
        path = Path(str(b.get("path") or "")) / name
        try:
            path.mkdir()
        except FileExistsError:
            raise UserError("Esiste già una cartella con questo nome.")
        except OSError:
            raise UserError("Non posso creare una cartella qui.")
        return {"path": str(path)}

    def _idle(self):
        if self.job and self.job.active:
            raise UserError("C'è già un'operazione in corso.")

    def _open_archive(self):
        try:
            return Archive(self.settings["folder"])
        except Exception as e:
            raise UserError(f"Non posso usare la cartella dell'archivio: {e}")

    def _active(self):
        if not self.job or not self.job.active:
            raise UserError("Nessun backup in corso.")
        return self.job

    def pause(self, _):
        self._active().run_flag.clear()
        return {}

    def resume(self, _):
        self._active().run_flag.set()
        return {}

    def stop(self, _):
        self._active().stop()
        return {}

    def archive(self, _=None):
        folder = Path(self.settings["folder"])
        if not self._has_archive(folder):
            return {"rows": []}
        return {"rows": Archive(folder).rows()}

    def open_folder(self, _):
        folder = Path(self.settings["folder"])
        if not folder.is_dir():
            raise UserError("La cartella non esiste ancora: verrà creata al primo backup.")
        try:
            open_external(folder)
        except OSError:
            raise UserError(f"Apri la cartella a mano: {folder}")
        return {}


class Server(ThreadingHTTPServer):
    # Su Windows il riuso permetterebbe a due copie dell'app di occupare la stessa porta.
    allow_reuse_address = not WINDOWS


def make_server(app, port):
    gets = {"/api/state": app.state, "/api/archive": app.archive}
    posts = {"/api/login": app.login, "/api/mfa": app.mfa, "/api/saved-login": app.use_saved,
             "/api/start": app.start, "/api/import": app.import_zip,
             "/api/excel": app.excel, "/api/excel-settings": app.excel_settings,
             "/api/folder": app.set_folder, "/api/browse": app.browse, "/api/mkdir": app.mkdir, "/api/pause": app.pause, "/api/resume": app.resume,
             "/api/stop": app.stop, "/api/open-folder": app.open_folder}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _send(self, code, body, ctype="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            for k, v in (("Content-Type", ctype + "; charset=utf-8"),
                         ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                         ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                         ("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _host_ok(self):
            p = self.server.server_port
            return self.headers.get("Host") in (f"127.0.0.1:{p}", f"localhost:{p}")

        def _call(self, fn, arg=None):
            try:
                self._send(200, fn(arg))
            except UserError as e:
                self._send(400, {"error": str(e)})
            except Exception:
                logging.exception("Errore interno")
                self._send(500, {"error": "Errore interno: i dettagli sono nel terminale o in errori.log."})

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"error": "vietato"})
            if self.path in gets:
                return self._call(gets[self.path])
            name = self.path.lstrip("/") or "index.html"
            if name not in TYPES:
                return self._send(404, {"error": "non trovato"})
            body = (WEB / name).read_bytes()
            if name == "index.html":
                body = body.replace(b"__KEY__", app.key.encode())
            self._send(200, body, TYPES[name])

        def do_POST(self):
            # La chiave è nella pagina: altri siti aperti nel browser non possono inviare comandi.
            key = self.headers.get("X-App-Key", "")
            if not self._host_ok() or not secrets.compare_digest(key.encode(), app.key.encode()):
                return self._send(403, {"error": "Pagina non aggiornata: ricaricala."})
            if self.path not in posts:
                return self._send(404, {"error": "non trovato"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 <= size <= 65536:
                    raise ValueError
                body = json.loads(self.rfile.read(size) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._send(400, {"error": "richiesta non valida"})
            self._call(posts[self.path], body)

    return Server(("127.0.0.1", port), Handler)


def main():
    p = argparse.ArgumentParser(description="Backup locale delle attività Garmin")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--demo", action="store_true", help="dati finti, nessun contatto con Garmin")
    p.add_argument("--no-window", action="store_true", help="solo terminale (programma pronto all'uso)")
    p.add_argument("--self-test", metavar="FILE", help=argparse.SUPPRESS)
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args()
    if a.self_test:
        from .selftest import run
        sys.exit(run(a.self_test))
    if FROZEN:  # senza terminale gli errori finirebbero persi
        log = Path.home() / ".local/share/garmin-backup/errori.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(filename=log, encoding="utf-8", format="%(asctime)s %(message)s")
    if a.demo:
        from .demo import DemoAuth
        tmp = Path(tempfile.mkdtemp(prefix="garmin-demo-"))
        app = App(DemoAuth(), tmp / "settings.json", tmp / "Garmin Backup",
                  {"prudente": 0.2, "normale": 0.05})
    else:
        app = App(GarminAuth(), Path.home() / ".config/garmin-backup/settings.json",
                  Path.home() / "Garmin Backup")
    server = None
    for port in range(a.port, a.port + (10 if FROZEN else 1)):
        url = f"http://{'127.0.0.1' if WINDOWS or MAC else 'localhost'}:{port}/"
        try:
            server = make_server(app, port)
            break
        except OSError:
            if _already_open(url):
                print(f"L'app è già aperta: {url}")
                if not a.no_browser:
                    open_browser(url)
                return
    if not server:
        raise SystemExit(f"La porta {a.port} è occupata: prova con --port {a.port + 1}")
    print(f"Garmin Backup{' (DEMO)' if a.demo else ''}: {url}", flush=True)
    if not a.no_browser:
        threading.Timer(0.5, open_browser, [url]).start()
    root = _window(url, app, a.demo) if FROZEN and not a.no_window else None
    try:
        if root:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            root.mainloop()
        else:
            print("Per chiudere: Ctrl+C", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    if app.job and app.job.active:
        app.job.stop()
        app.job.thread.join(10)
    print("\nChiuso.")


def _already_open(url):
    try:
        with urllib.request.urlopen(url + "api/state", timeout=3) as r:
            return "savedLogin" in json.load(r)
    except Exception:
        return False


def _window(url, app, demo):
    try:
        from .window import build
        return build(url, lambda: bool(app.job and app.job.active), demo)
    except Exception as e:  # senza schermo grafico resta l'uso da terminale
        logging.warning("Finestra non disponibile: %s", e)
        return None
