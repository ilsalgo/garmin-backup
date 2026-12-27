"""Crea il programma pronto all'uso per il sistema su cui gira, in dist/uscita/.

Va lanciato in un ambiente con pacchetto/requirements.txt, SENZA garmin-fit-sdk: la licenza
di Garmin non permette di ridistribuirlo.
"""
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
import tarfile
from importlib.metadata import distributions
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import __version__  # noqa: E402

BUILD, DIST = ROOT / "build", ROOT / "dist"
OUT = DIST / "uscita"
WINDOWS, MAC = os.name == "nt", sys.platform == "darwin"
CHIP = {"amd64": "x64", "x86_64": "intel" if MAC else "x64", "arm64": "apple-silicon" if MAC else "arm64",
        "aarch64": "arm64"}[platform.machine().lower()]


def icon():
    img = Image.new("RGBA", (1024, 1024))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((64, 64, 960, 960), 200, fill="#1B2F63")
    d.rectangle((452, 220, 572, 520), fill="white")
    d.polygon([(312, 480), (712, 480), (512, 690)], fill="white")
    d.rounded_rectangle((272, 750, 752, 820), 35, fill="#FFC03D")
    img.save(BUILD / "icona.png")
    return BUILD / "icona.png"


def licences():
    """Testi delle licenze dei componenti inclusi."""
    out = ["Garmin Backup include Python e i componenti elencati qui sotto, con le loro licenze.\n"]
    for d in sorted(distributions(), key=lambda d: d.metadata["Name"].lower()):
        name = d.metadata["Name"]
        if name.lower() in ("pip", "setuptools", "wheel", "pillow"):
            continue
        out.append(f"\n{'=' * 78}\n{name} {d.version} - "
                   f"{d.metadata.get('License-Expression') or d.metadata.get('License') or 'vedi sotto'}\n{'=' * 78}")
        for f in d.files or []:
            if any(w in f.name.lower() for w in ("licen", "copying", "notice")) and f.suffix in ("", ".txt", ".md", ".rst"):
                p = Path(f.locate())
                if p.is_file():
                    out.append(p.read_text("utf-8", "replace"))
    for p in (Path(sys.base_prefix) / "LICENSE.txt", Path(os.__file__).parent / "LICENSE.txt"):
        if p.is_file():
            out.append(f"\n{'=' * 78}\nPython\n{'=' * 78}\n" + p.read_text("utf-8", "replace"))
            break
    out.append(f"\n{'=' * 78}\nCarattere Archivo\n{'=' * 78}\n" + (ROOT / "app/web/OFL-archivo.txt").read_text("utf-8"))
    (BUILD / "LICENZE.txt").write_text("\n".join(out), encoding="utf-8")
    return BUILD / "LICENZE.txt"


def main():
    if importlib.util.find_spec("garmin_fit_sdk"):
        sys.exit("Disinstalla garmin-fit-sdk prima di creare il pacchetto: non si può ridistribuire.")
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    BUILD.mkdir(exist_ok=True)
    lic = licences()
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
           "--name", "Garmin Backup" if MAC else "GarminBackup",
           "--onedir" if MAC else "--onefile", "--windowed", "--icon", str(icon()),
           "--add-data", f"{ROOT / 'app/web'}{os.pathsep}app/web", "--add-data", f"{lic}{os.pathsep}.",
           "--collect-all", "curl_cffi", "--collect-all", "ua_generator", "--collect-submodules", "app",
           "--exclude-module", "garmin_fit_sdk", "--exclude-module", "PIL",
           "--workpath", str(BUILD), "--specpath", str(BUILD), "--distpath", str(DIST)]
    if MAC:
        cmd += ["--osx-bundle-identifier", "io.github.ilsalgo.garmin-backup"]
    subprocess.run([*cmd, str(ROOT / "avvio.py")], check=True, cwd=ROOT)
    name = f"GarminBackup-{__version__}-{'windows' if WINDOWS else 'macos' if MAC else 'linux'}-{CHIP}"
    if WINDOWS:
        shutil.copy2(DIST / "GarminBackup.exe", OUT / f"{name}.exe")
    elif MAC:
        subprocess.run(["ditto", "-c", "-k", "--keepParent", str(DIST / "Garmin Backup.app"),
                        str(OUT / f"{name}.zip")], check=True)
    else:
        with tarfile.open(OUT / f"{name}.tar.gz", "w:gz") as t:
            t.add(DIST / "GarminBackup", "GarminBackup")
    shutil.copy2(lic, OUT / "LICENZE.txt")
    print(*(f"{p.name}: {p.stat().st_size / 1e6:.1f} MB" for p in OUT.iterdir()), sep="\n")


if __name__ == "__main__":
    main()
