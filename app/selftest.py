"""Controllo del programma pronto all'uso (--self-test FILE): tutto ciò che può mancare nel pacchetto."""
import tempfile
import threading
import traceback
import urllib.request
from pathlib import Path


def _check():
    import ua_generator
    from curl_cffi import requests as curl
    from openpyxl import load_workbook

    from . import window
    from .archive import Archive
    from .demo import DemoAuth, DemoGarmin
    from .excel import ExcelJob
    from .job import Job
    from .server import App, GarminAuth, make_server

    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        app = App(DemoAuth(), t / "s.json", t / "arc")
        server = make_server(app, 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}/"
        for name in ("", "app.js", "style.css", "archivo.woff2", "api/state"):
            with urllib.request.urlopen(base + name, timeout=10) as r:
                assert r.read(), name
        server.shutdown()
        server.server_close()
        yield "pagina"
        arc = Archive(t / "arc")
        job = Job(DemoGarmin(60), arc, ["fit"], delay=0)
        job.run()
        assert job.saved_now == 60, job.message
        yield "archivio"
        x = ExcelJob(arc, t / "a.xlsx")  # più di 40 attività: usa anche i processi paralleli
        x.run()
        assert x.status == "done" and x.saved_now == 60 and len(x.errors) <= 1, (x.message, x.errors[:3])
        book = load_workbook(t / "a.xlsx")
        assert "session.total_distance [m]" in [c.value for c in book["Attività"][1]]
        yield "excel"
    GarminAuth()
    ua_generator.generate()
    assert curl.get("https://pypi.org/simple/pip/", impersonate="chrome", timeout=30).status_code == 200
    yield "rete"
    root = window.build("http://127.0.0.1/", lambda: False)
    root.update()
    root.destroy()
    yield "finestra"


def run(report):
    lines, code = [], 0
    try:
        for step in _check():
            lines.append(f"ok {step}")
    except BaseException:
        lines.append(traceback.format_exc())
        code = 1
    Path(report).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return code
