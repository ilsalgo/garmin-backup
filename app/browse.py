"""Navigazione delle cartelle del computer per le finestre di scelta."""
import os
from pathlib import Path

SHARED = [Path("/mnt/shared"), Path("/mnt/chromeos")]


def is_drive(path):
    return any(Path(path).is_relative_to(s / "GoogleDrive") for s in SHARED)


def places():
    out = [{"name": "File Linux", "path": str(Path.home())}]
    root = next((s for s in SHARED if (s / "MyFiles").is_dir() or (s / "GoogleDrive").is_dir()), None)
    down = root and root / "MyFiles/Downloads"
    out.append({"name": "Download", "path": str(down) if down and down.is_dir() else None})
    drive = root and root / "GoogleDrive"
    if drive and drive.is_dir():
        mine = drive / "MyDrive"
        out.append({"name": "Google Drive", "path": str(mine if mine.is_dir() else drive)})
    else:
        out.append({"name": "Google Drive", "path": None})
    for name in ("removable", "MyFiles"):
        if root and (root / name).is_dir():
            out.append({"name": {"removable": "Dischi esterni", "MyFiles": "I miei file"}[name],
                        "path": str(root / name)})
    return out


def listing(path, ext=""):
    """Contenuto di una cartella; se non esiste parte dalla più vicina esistente."""
    p = Path(path or "~").expanduser()
    if not p.is_absolute():
        p = Path.home()
    p = Path(os.path.normpath(p))
    while not p.is_dir():
        p = p.parent
    dirs, files, error = [], [], ""
    try:
        for e in os.scandir(p):
            if e.name.startswith("."):
                continue
            try:
                if e.is_dir():
                    dirs.append(e.name)
                elif ext and e.name.lower().endswith(ext):
                    files.append({"name": e.name, "size": e.stat().st_size})
            except OSError:
                pass
    except OSError:
        error = "Non ho il permesso di aprire questa cartella."
    return {"path": str(p), "parent": None if p == p.parent else str(p.parent),
            "dirs": sorted(dirs, key=str.lower), "files": sorted(files, key=lambda f: f["name"].lower()),
            "writable": os.access(p, os.W_OK), "error": error, "places": places()}
