import io
import json
import tempfile
import threading
import unittest
from unittest import mock
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from garminconnect import (GarminConnectAuthenticationError, GarminConnectNotFoundError,
                           GarminConnectTooManyRequestsError)

from app.archive import Archive, base_name, unpack_original
from app.demo import DemoAuth, DemoGarmin, fit
from openpyxl import load_workbook
from openpyxl.chart import BarChart

from app import browse, fitprofile
from app.excel import ExcelJob
from app.importer import ImportJob, match, scan_fit
from app.job import Job
from app.server import App, make_server
from app.system import MAC, WINDOWS


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.arc = Archive(self.dir / "arc")

    def go(self, g, mode="new", formats=("fit",), **k):
        j = Job(g, self.arc, formats, mode, delay=0, **k)
        j.run()
        return j


class Engine(Base):
    def test_full_then_incremental(self):
        g = DemoGarmin(250)
        j = self.go(g)
        self.assertEqual((j.status, j.saved_now, g.list_calls), ("done", 250, 3))
        f = self.arc.folder / "2026/2026-12-20_0815_corsa_10.2km.fit"
        self.assertEqual(f.read_bytes()[8:12], b".FIT")
        self.assertTrue((self.arc.folder / "indice.csv").is_file())
        g.list_calls = 0
        g.acts.insert(0, dict(g.acts[0], activityId=9001, startTimeLocal="2026-12-21 08:00:00"))
        j = self.go(g)
        self.assertEqual((j.saved_now, g.list_calls), (1, 2))

    def test_manual_is_json_without_download(self):
        g = DemoGarmin(10)
        self.go(g)
        self.assertNotIn(8993, [a for a, _ in g.downloads])
        self.assertEqual(len(list(self.arc.folder.rglob("*.json"))), 1)

    def test_not_found_saves_json(self):
        g = DemoGarmin(3)
        g.fail[8999] = GarminConnectNotFoundError("404")
        j = self.go(g)
        self.assertEqual((j.saved_now, j.errors), (3, []))

    def test_interrupted_run_leaves_no_gap(self):
        g = DemoGarmin(250)
        g.fail[8850] = GarminConnectTooManyRequestsError("429")
        hits = []
        j = self.go(g, on_rate_limit=lambda: hits.append(1))
        self.assertEqual((j.status, j.saved_now, hits), ("error", 150, [1]))
        self.assertEqual(g.downloads[-1][0], 8850)  # nessuna richiesta dopo il 429
        g.fail.clear()
        self.go(g)
        self.assertEqual(len(self.arc.saved()), 250)

    def test_failed_item_is_retried(self):
        g = DemoGarmin(250)
        g.fail[8800] = RuntimeError("boh")
        self.assertEqual(len(self.go(g).errors), 1)
        g.fail.clear()
        self.assertEqual(self.go(g).saved_now, 1)

    def test_filtered_run_does_not_hide_gap(self):
        g = DemoGarmin(400)
        full, g.acts = g.acts, g.acts[250:]
        self.go(g)
        g.acts = full
        self.go(g, "filter", date_from=full[120]["startTimeLocal"][:10])
        self.go(g)
        self.assertEqual(len(self.arc.saved()), 400)

    def test_filters(self):
        j = self.go(DemoGarmin(60), "filter", date_from="2026-12-01", date_to="2026-12-20",
                    groups=["corsa"])
        self.assertEqual(j.saved_now, 7)  # corsa e tapis roulant in 20 giorni
        self.assertTrue(all("corsa" in r["sport"] or "tapis" in r["sport"] for r in self.arc.rows()))

    def test_auth_error_stops(self):
        g = DemoGarmin(10)
        g.fail[8998] = GarminConnectAuthenticationError("401")
        hits = []
        j = self.go(g, on_auth_error=lambda: hits.append(1))
        self.assertEqual((j.status, j.saved_now, hits), ("error", 2, [1]))

    def test_gives_up_after_errors_in_a_row(self):
        g = DemoGarmin(50)
        g.fail = {a["activityId"]: RuntimeError("x") for a in g.acts}
        self.assertEqual((self.go(g).status, len(g.downloads)), ("error", 5))

    def test_deleted_file_recovered_and_formats(self):
        g = DemoGarmin(150)
        self.go(g)
        next(self.arc.folder.rglob("2026-12-20*.fit")).unlink()
        self.assertEqual(self.go(g, "all").saved_now, 1)
        self.assertEqual(self.go(g, formats=("fit", "gpx")).saved_now, 150)

    def test_stop_while_paused(self):
        j = Job(DemoGarmin(50), self.arc, ["fit"], delay=0)
        j.run_flag.clear()
        j.thread.start()
        j.stop()
        j.thread.join(5)
        self.assertEqual(j.status, "stopped")


class Files(Base):
    def test_same_minute_no_overwrite(self):
        a = DemoGarmin(1).acts[0]
        p1 = self.arc.store(a, "fit", [("fit", b"A")])
        p2 = self.arc.store(dict(a, activityId=5), "fit", [("fit", b"B")])
        self.assertNotEqual(p1, p2)
        self.assertEqual((self.arc.folder / p1[0]).read_bytes(), b"A")

    def test_foreign_file_untouched(self):
        a = DemoGarmin(1).acts[0]
        f = self.arc.folder / (base_name(a) + ".fit")
        f.parent.mkdir()
        f.write_bytes(b"mio")
        self.arc.store(a, "fit", [("fit", b"A")])
        self.assertEqual(f.read_bytes(), b"mio")

    def test_hostile_type_stays_inside(self):
        a = dict(DemoGarmin(1).acts[0], activityType={"typeKey": "../../x"})
        self.assertNotIn("..", base_name(a))

    def test_garbage_rejected(self):
        with self.assertRaises(ValueError):
            unpack_original(b"<html>errore</html>")


class Http(Base):
    def setUp(self):
        super().setUp()
        self.app = App(DemoAuth(), self.dir / "s.json", self.dir / "out", {"prudente": 0, "normale": 0})
        s = make_server(self.app, 0)
        self.url = f"http://127.0.0.1:{s.server_port}"
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)

    def call(self, path, body=None, key=None, **headers):
        if body is not None:
            headers["X-App-Key"] = self.app.key if key is None else key
        r = urllib.request.Request(self.url + path, None if body is None else json.dumps(body).encode(), headers)
        try:
            with urllib.request.urlopen(r, timeout=10) as x:
                return x.status, x.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_protection(self):
        self.assertEqual(self.call("/api/stop", {}, key="x")[0], 403)
        self.assertEqual(self.call("/api/state", Host="evil.example")[0], 403)
        self.assertEqual(self.call("/../server.py")[0], 404)
        self.assertIn(self.app.key.encode(), self.call("/")[1])

    def test_mfa_and_backup(self):
        code, r = self.call("/api/login", {"email": "a@b.c", "password": "mfa"})
        self.assertEqual((code, json.loads(r)), (200, {"mfa": True}))
        self.assertEqual(self.call("/api/mfa", {"code": "123456"})[0], 200)
        self.app.api.latency = 0
        self.assertEqual(self.call("/api/folder", {"path": "rel"})[0], 400)
        self.assertEqual(self.call("/api/start", {"mode": "new", "formats": ["fit"]})[0], 200)
        self.app.job.thread.join(30)
        self.assertEqual(self.app.job.status, "done")
        self.assertEqual(len(json.loads(self.call("/api/archive")[1])["rows"]), 250)

    def test_rate_limit_blocks_and_persists(self):
        self.assertEqual(self.call("/api/login", {"email": "a", "password": "limite"})[0], 400)
        code, r = self.call("/api/login", {"email": "a", "password": "ok"})
        self.assertEqual(code, 400)
        self.assertIn("minuti", json.loads(r)["error"])
        self.assertGreater(App(DemoAuth(), self.dir / "s.json", "/x").settings["blockedUntil"], 0)

    def test_password_never_written(self):
        self.call("/api/login", {"email": "a@b.c", "password": "segretissima"})
        self.call("/api/start", {"mode": "new", "formats": ["fit"]})
        self.app.job.stop()
        self.app.job.thread.join(10)
        for f in self.dir.rglob("*"):
            if f.is_file():
                self.assertNotIn(b"segretissima", f.read_bytes())


class Import(Base):
    T = 1700000000

    def zip(self, acts, files):
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as z:
            for i, (ext, data) in enumerate(files):
                z.writestr(f"../me_{i}.{ext}", data)
        out = self.dir / "g.zip"
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("DI_CONNECT/DI-Connect-Uploaded-Files/U_Part1.zip", inner.getvalue())
            z.writestr("DI_CONNECT/DI-Connect-Fitness/me_1_summarizedActivities.json", json.dumps(
                [{"summarizedActivitiesExport": [
                    {"activityId": i, "name": "x", "activityType": "running", "startTimeGmt": t * 1e3,
                     "startTimeLocal": (t + 3600) * 1e3, "duration": d * 1e3, "distance": m * 1e2}
                    for i, t, d, m in acts]}]))
        return out

    def run_import(self, *a):
        j = ImportJob(self.zip(*a), self.arc)
        j.run()
        return j

    def test_import_and_rerun(self):
        T = self.T
        gpx = b"<gpx><metadata><time>2000-01-01T00:00:00Z</time></metadata><trkpt><time>2023-11-15T22:13:20Z</time>"
        args = ([(1, T, 600, 2000), (2, T + 86400, 10, 5), (3, T + 9e5, 60, 100)],
                [("fit", fit(T, 600, 2000)), ("fit", fit(T, 1, 1, kind=32)), ("gpx", gpx), ("fit", b"rotto")])
        j = self.run_import(*args)
        self.assertEqual((j.status, j.saved_now, len(j.errors)), ("done", 2, 1), j.message)
        self.assertEqual(self.arc.saved(), {(1, "fit"), (2, "fit")})
        self.assertTrue((self.arc.folder / "2023/2023-11-14_2313_corsa_2.0km.fit").is_file())
        self.assertEqual(self.run_import(*args).saved_now, 0)

    def test_overlapping_recordings(self):
        T = self.T
        acts = [{"gmt": T, "duration": 600, "distance": 2000}, {"gmt": T + 2, "duration": 3000, "distance": 9000}]
        files = [scan_fit(fit(T + 1, 3000, 9000)), scan_fit(fit(T + 1, 600, 2000))]
        self.assertEqual(match(acts, files), {0: 1, 1: 0})

    def test_far_file_not_matched(self):
        a = [{"gmt": self.T, "duration": 600, "distance": 2000}]
        self.assertEqual(match(a, [scan_fit(fit(self.T + 300, 60, 100))]), {})

    def test_not_an_export(self):
        f = self.dir / "x.zip"
        f.write_bytes(b"ciao")
        j = ImportJob(f, self.arc)
        j.run()
        self.assertEqual(j.status, "error")


class Excel(Base):
    T = 1700000000

    def add(self, i, name="Corsa", data=None):
        act = {"activityId": i, "activityName": name, "distance": 2000.0, "duration": 600.0,
               "startTimeLocal": f"2023-11-{i:02d} 08:00:00", "activityType": {"typeKey": "running"}}
        self.arc.store(act, "fit", [("fit", data or fit(self.T, 600, 2000))])

    def export(self):
        j = ExcelJob(self.arc, self.dir / "x" / "a.xlsx")
        j.run()
        return j

    def sheet(self):
        return load_workbook(self.dir / "x" / "a.xlsx")["Attività"]

    def test_create_append_and_keep_edits(self):
        self.add(1, "=1+1")
        self.add(2)
        self.assertEqual((self.export().saved_now, self.export().saved_now), (2, 0))
        b = load_workbook(self.dir / "x" / "a.xlsx")
        ws = b["Attività"]
        head = [c.value for c in ws[1]]
        row = dict(zip(head, ws[2]))
        self.assertEqual((row["Nome"].value, row["Nome"].data_type), ("=1+1", "s"))
        self.assertEqual(row["session.total_distance [m]"].value, 2000)
        self.assertEqual(row["Passo medio (min/km)"].value.total_seconds()
                         if hasattr(row["Passo medio (min/km)"].value, "total_seconds")
                         else row["Passo medio (min/km)"].value.minute * 60, 300)
        ws.cell(1, len(head) + 1, "Note")
        ws.cell(2, len(head) + 1, "bella")
        ws.cell(3, head.index("Nome") + 1, "mio nome")
        b.save(self.dir / "x" / "a.xlsx")
        self.add(3)
        self.assertEqual(self.export().saved_now, 1)
        ws = self.sheet()
        self.assertEqual([r[0] for r in ws.iter_rows(min_row=2, max_col=1, values_only=True)], [1, 2, 3])
        self.assertEqual(ws.cell(2, len(head) + 1).value, "bella")
        self.assertEqual(ws.cell(3, head.index("Nome") + 1).value, "mio nome")
        self.assertEqual(ws.max_column, len(head) + 1)

    def test_broken_fit_keeps_basic_row(self):
        self.add(1, data=b"rotto")
        j = self.export()
        self.assertEqual((j.status, len(j.errors), self.sheet().cell(2, 4).value), ("done", 1, "Corsa"))

    def test_charts_are_not_destroyed(self):
        self.add(1)
        self.export()
        f = self.dir / "x" / "a.xlsx"
        b = load_workbook(f)
        b["Attività"].add_chart(BarChart(), "A9")
        b.save(f)
        before = f.read_bytes()
        self.add(2)
        self.assertEqual(self.export().status, "error")
        self.assertEqual(f.read_bytes(), before)

    def test_foreign_workbook_refused(self):
        from openpyxl import Workbook
        (self.dir / "x").mkdir()
        Workbook().save(self.dir / "x" / "a.xlsx")
        self.add(1)
        self.assertEqual(self.export().status, "error")


class Folders(Base):
    def test_new_folder_copies_instead_of_downloading(self):
        g = DemoGarmin(20)
        self.go(g)
        g.downloads.clear()
        new = Archive(self.dir / "nuova")
        j = Job(g, new, ["fit"], delay=0, others=[self.arc])
        j.run()
        self.assertEqual((j.saved_now, g.downloads, len(new.saved())), (20, [], 20))

    @unittest.skipIf(WINDOWS or MAC, "percorsi del Chromebook")
    def test_drive_index_is_local(self):
        from app.archive import db_path
        self.assertFalse(browse.is_drive(db_path("/mnt/shared/GoogleDrive/MyDrive/x")))
        self.assertEqual(db_path("/a/b").parent, Path("/a/b"))

    def test_listing(self):
        (self.dir / "b").mkdir()
        (self.dir / ".nascosta").mkdir()
        (self.dir / "a.zip").write_bytes(b"x")
        (self.dir / "a.txt").write_bytes(b"x")
        r = browse.listing(str(self.dir / "manca" / "qui"), ".zip")
        self.assertEqual((r["path"], r["dirs"], [f["name"] for f in r["files"]]),
                         (str(self.dir), ["arc", "b"], ["a.zip"]))

    def test_auto_excel_after_backup(self):
        app = App(DemoAuth(), self.dir / "s.json", self.dir / "out", {"prudente": 0})
        app.api = DemoGarmin(5)
        app.excel_settings({"folder": str(self.dir), "name": "mio.xls", "auto": True})
        app.start({"mode": "new", "formats": ["fit"]})
        app.job.thread.join(30)
        self.assertTrue((self.dir / "mio.xlsx").is_file())
        self.assertIn("Salvati 5 file. Creato mio.xlsx: 5", app.job.message)

    def test_places_and_missing_disk(self):
        for p in browse.places():
            self.assertTrue(p["path"] or p["help"], p)
        if WINDOWS:
            self.assertEqual(browse.listing("Q:\\manca")["path"], str(Path.home()))

    @unittest.skipIf(WINDOWS or MAC, "cartelle simulate con percorsi Linux")
    def test_drive_on_mac(self):
        drive = self.dir / "Library/CloudStorage/GoogleDrive-x@example.com/Il mio Drive"
        drive.mkdir(parents=True)
        with mock.patch.object(browse, "MAC", True), mock.patch.object(browse, "SHARED", []), \
                mock.patch.object(Path, "home", return_value=self.dir):
            found = {p["name"]: p["path"] for p in browse.places()}
            self.assertEqual(found["Google Drive"], str(drive))
            self.assertTrue(browse.is_drive(drive / "a"))
            self.assertFalse(browse.is_drive(self.dir / "a"))


class FitProfile(Base):
    """Il programma pronto all'uso non contiene il componente di Garmin: lo scarica."""

    def test_download_is_verified(self):
        reply = mock.Mock(content=b"altro")
        with mock.patch.object(Path, "home", return_value=self.dir), \
                mock.patch.object(fitprofile, "_installed", return_value=None), \
                mock.patch("requests.get", return_value=reply):
            self.assertTrue(fitprofile.missing())
            self.arc.store({"activityId": 1, "startTimeLocal": "2023-11-01 08:00:00"}, "fit", [("fit", fit(1700000000, 60, 10))])
            j = ExcelJob(self.arc, self.dir / "a.xlsx")
            j.run()
            self.assertEqual(j.status, "error")
            self.assertIn("non è quello atteso", j.message)
            self.assertTrue(fitprofile.missing())


if __name__ == "__main__":
    unittest.main()
