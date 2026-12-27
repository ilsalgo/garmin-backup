"""Crea o aggiorna il foglio Excel: una riga per attività, le nuove si aggiungono in fondo."""
import io
import multiprocessing
import os
import zipfile
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import fitprofile
from .archive import atomic_write
from .fitdata import MAIN, worker
from .job import Job, Stopped

SHEET, ID = "Attività", MAIN[0]
WIDTH = {"Data": 17, "Sport": 17, "Nome": 34, "File": 44, "Dispositivo": 20, ID: 14}
FORMAT = {"Distanza (km)": "0.00", "Passo medio (min/km)": "[m]:ss", "Velocità media (km/h)": "0.0",
          ID: "0"}


def _header(ws, col, text):
    c = ws.cell(1, col, text)
    c.font = Font(bold=True, color="FFFFFF")
    c.fill = PatternFill("solid", fgColor="1B2F63" if text in MAIN else "5B6B8C")
    c.alignment = Alignment(wrap_text=True, vertical="center")
    ws.column_dimensions[get_column_letter(col)].width = WIDTH.get(text, 14)


def _put(ws, row, col, header, v):
    c = ws.cell(row, col)
    if isinstance(v, str):
        c.value = ILLEGAL_CHARACTERS_RE.sub("", v)[:32000]
        c.data_type = "s"  # un nome che inizia con "=" resta testo, non diventa una formula
        return
    c.value = v
    if header in FORMAT:
        c.number_format = FORMAT[header]
    elif isinstance(v, datetime):
        c.number_format = "dd/mm/yyyy hh:mm"
    elif isinstance(v, timedelta):
        c.number_format = "[h]:mm:ss"


class Sheet:
    def __init__(self, path):
        self.path = Path(path)
        self.new = not self.path.exists()
        if self.new:
            self.book = Workbook()
            self.ws = self.book.active
            self.ws.title = SHEET
            for i, h in enumerate(MAIN, 1):
                _header(self.ws, i, h)
            self.ws.freeze_panes = "E2"
            self.ws.row_dimensions[1].height = 48
        else:
            data = self.path.read_bytes()
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    lost = [n for n in z.namelist() if n.startswith(("xl/charts/", "xl/media/"))]
                self.book = None if lost else load_workbook(io.BytesIO(data))
            except Exception:
                raise ValueError("il file Excel esistente non è leggibile: scegli un altro nome")
            if lost:
                raise ValueError("il file Excel contiene grafici o immagini che andrebbero persi: "
                                 "spostali in un altro file oppure scegli un altro nome")
            if SHEET not in self.book.sheetnames:
                raise ValueError(f"il file esiste già ma non ha il foglio «{SHEET}»: scegli un altro nome")
            self.ws = self.book[SHEET]
        self.cols = {}
        for c in self.ws[1]:
            if c.value is not None:
                self.cols.setdefault(str(c.value), c.column)
        if ID not in self.cols:
            raise ValueError(f"nel foglio manca la colonna «{ID}», che serve a non creare doppioni")
        self.ids, self.last = set(), 1
        for (v,) in self.ws.iter_rows(min_row=2, min_col=self.cols[ID], max_col=self.cols[ID], values_only=True):
            self.last += 1
            if v is not None:
                self.ids.add(int(v))
        while self.last > 1 and all(c.value is None for c in self.ws[self.last]):
            self.last -= 1

    def append(self, results):
        order = {}
        for _, tech, _ in results:
            for h, (o, _) in tech.items():
                order.setdefault(h, o)
        for h in MAIN + sorted(order, key=lambda h: (order[h], h)):
            if h not in self.cols:
                self.cols[h] = max(self.cols.values()) + 1
                _header(self.ws, self.cols[h], h)
        for main, tech, _ in results:
            self.last += 1
            for h, v in [*main.items(), *((h, v) for h, (_, v) in tech.items())]:
                if v is not None:
                    _put(self.ws, self.last, self.cols[h], h, v)

    def save(self):
        self.ws.auto_filter.ref = f"A1:{get_column_letter(max(self.cols.values()))}{self.last}"
        buf = io.BytesIO()
        self.book.save(buf)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            atomic_write(self.path, buf.getvalue())
        except PermissionError:
            raise ValueError("non posso scriverlo. Se è aperto in Excel chiudilo e riprova") from None


class ExcelJob(Job):
    kind = "excel"

    def __init__(self, archive, path, before=""):
        super().__init__(None, archive, ["fit"], "filter", delay=0)
        self.path, self.before = Path(path), before

    def run(self):
        try:
            text = self._export()
            self.status = "done"
        except Stopped:
            self.status, text = "stopped", "Interrotto: il file Excel non è stato modificato."
        except Exception as e:
            self.status, text = "error", f"File Excel non aggiornato: {e}"
        self.current = ""
        self.message = f"{self.before} {text}".strip()

    def _export(self):
        self.current = "Apro il file Excel"
        sheet = Sheet(self.path)
        jobs = []
        for act in reversed(self.archive.rows()):  # dalla più vecchia alla più recente
            if act["id"] in sheet.ids or not act["files"]:
                continue
            rel = next((f for f in act["files"] if f.endswith(".fit")), act["files"][0])
            jobs.append((act, rel, str(self.archive.folder / rel)))
        if not jobs:
            return "Il file Excel è già aggiornato."
        if any(rel.endswith(".fit") for _, rel, _ in jobs) and fitprofile.missing():
            self.current = "Scarico il componente FIT di Garmin (solo la prima volta)"
            fitprofile.download()
        self.total, self.status = len(jobs), "downloading"
        results = []
        if len(jobs) < 40:
            for j in jobs:
                self._collect(results, [worker(j)])
        else:
            n = min(3, os.cpu_count() or 1)
            with ProcessPoolExecutor(n, multiprocessing.get_context("spawn")) as pool:
                for i in range(0, len(jobs), 30):
                    self._collect(results, list(pool.map(worker, jobs[i:i + 30], chunksize=5)))
        self.current = f"Scrivo {self.path.name}"
        sheet.append(results)
        self._checkpoint()
        sheet.save()
        self.saved_now = len(results)
        return f"{'Creato' if sheet.new else 'Aggiornato'} {self.path.name}: {len(results)} attività aggiunte."

    def _collect(self, results, batch):
        self._checkpoint()
        for r in batch:
            results.append(r)
            if r[2]:
                self.errors.append({"activity": f"{r[0]['Data']} · {r[0]['Nome']}", "format": "fit", "error": r[2]})
        self.done = len(results)
        self.current = str(batch[-1][0]["Data"])[:10]
