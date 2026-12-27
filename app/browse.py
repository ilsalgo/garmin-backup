"""Navigazione delle cartelle del computer per le finestre di scelta."""
import os
import stat
from pathlib import Path

from .system import MAC, WINDOWS

SHARED = [Path("/mnt/shared"), Path("/mnt/chromeos")]
DRIVE_NAMES = ("My Drive", "Il mio Drive")
DRIVE_HELP = ("Google Drive non è visibile: installa «Google Drive per computer», accedi e riprova. "
              "Se c'è già, cerca la sua cartella qui sotto.")


def _chromebook():
    return next((s for s in SHARED if s.is_dir()), None)


def share_help(name):
    what = "«Il mio Drive» (o su una sua cartella)" if name == "Google Drive" else f"«{name}»"
    return (f"{name} non è ancora visibile: apri l'app File del Chromebook, fai clic destro su {what}, "
            "scegli «Condividi con Linux» e riprova.")


def _letters():
    return [Path(f"{c}:\\") for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.isdir(f"{c}:\\")]


def _label(root):
    import ctypes
    buf = ctypes.create_unicode_buffer(261)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(str(root), buf, 261, None, None, None, None, 0)
    return buf.value if ok else ""


def _is_drive_letter(root):
    return _label(root) == "Google Drive" or any((root / n).is_dir() for n in DRIVE_NAMES)


def is_drive(path):
    p = Path(path)
    if WINDOWS:
        home = Path.home()
        return (any(p.is_relative_to(home / n) for n in DRIVE_NAMES)
                or bool(p.drive) and _is_drive_letter(Path(p.anchor)))
    if MAC:
        cloud = Path.home() / "Library/CloudStorage"
        return (p.is_relative_to(cloud) and p != cloud
                or any(p.is_relative_to(Path.home() / n) for n in DRIVE_NAMES))
    return any(p.is_relative_to(s / "GoogleDrive") for s in SHARED)


def _find_drive():
    """Cartella di Google Drive per computer (Windows e macOS), se c'è."""
    roots = [Path.home()]
    if WINDOWS:
        roots += [r for r in _letters() if _is_drive_letter(r)]
    else:
        roots += sorted((Path.home() / "Library/CloudStorage").glob("GoogleDrive-*"))
    for r in roots:
        for n in DRIVE_NAMES:
            if (r / n).is_dir():
                return r / n
    return roots[-1] if len(roots) > 1 else None


def places():
    def place(name, path, text=""):
        return {"name": name, "path": str(path) if path else None, "help": text}

    home, root = Path.home(), _chromebook()
    if root:
        out = [place("File Linux", home)]
        down, drive = root / "MyFiles/Downloads", root / "GoogleDrive"
        out.append(place("Download", down if down.is_dir() else None, share_help("Download")))
        if drive.is_dir() and (drive / "MyDrive").is_dir():
            drive = drive / "MyDrive"
        out.append(place("Google Drive", drive if drive.is_dir() else None, share_help("Google Drive")))
        for folder, name in (("removable", "Dischi esterni"), ("MyFiles", "I miei file")):
            if (root / folder).is_dir():
                out.append(place(name, root / folder))
        return out
    out = [place("Cartella personale", home)]
    down = next((home / n for n in ("Downloads", "Scaricati") if (home / n).is_dir()), None)
    if down:
        out.append(place("Download", down))
    if WINDOWS or MAC:
        out.append(place("Google Drive", _find_drive(), DRIVE_HELP))
    if WINDOWS:
        out += [place(f"Disco {r.drive}", r) for r in _letters()]
    elif MAC:
        out.append(place("Dischi", Path("/Volumes")))
    else:
        media = [Path(b) / home.name for b in ("/run/media", "/media")]
        out += [place("Dischi esterni", m) for m in media if m.is_dir()][:1]
    return out


def _hidden(entry):
    if entry.name.startswith("."):
        return True
    return WINDOWS and bool(entry.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN)


def listing(path, ext=""):
    """Contenuto di una cartella; se non esiste parte dalla più vicina esistente."""
    p = Path(path or "~").expanduser()
    if not p.is_absolute():
        p = Path.home()
    p = Path(os.path.normpath(p))
    while not p.is_dir():
        p = p.parent if p != p.parent else Path.home()  # il disco può non esserci più
    dirs, files, error = [], [], ""
    try:
        for e in os.scandir(p):
            try:
                if _hidden(e):
                    continue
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
