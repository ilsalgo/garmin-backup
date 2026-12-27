"""Differenze fra Linux, Chromebook, Windows e macOS."""
import os
import subprocess
import sys

WINDOWS, MAC = os.name == "nt", sys.platform == "darwin"
FROZEN = getattr(sys, "frozen", False)  # programma pronto all'uso, senza Python installato


def open_external(target):
    """Apre una cartella o un indirizzo con il programma predefinito."""
    target = str(target)
    if WINDOWS:
        os.startfile(target)
        return
    env = dict(os.environ)
    if FROZEN:  # le librerie incluse nel programma non devono finire agli altri programmi
        old = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if old:
            env["LD_LIBRARY_PATH"] = old
    subprocess.Popen(["open" if MAC else "xdg-open", target], env=env,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_browser(url):
    try:
        open_external(url)
    except OSError:
        import webbrowser
        webbrowser.open(url)
