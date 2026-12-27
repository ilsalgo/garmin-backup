"""Nomi dei campi FIT, dal componente ufficiale di Garmin.

La licenza di Garmin non permette di includerlo nei programmi pronti all'uso: lì si scarica
una sola volta da PyPI, dove lo pubblica Garmin, e se ne verifica l'impronta prima di usarlo.
"""
import hashlib
import importlib
import io
import zipfile
from pathlib import Path

NAME = "garmin_fit_sdk-21.223.0-py3-none-any.whl"  # stessa versione di requirements.txt
URL = ("https://files.pythonhosted.org/packages/46/32/"
       "e2efd62fe29df476c69116f567cf4dba76f94348d3c09e7af5fd0ac5accc/" + NAME)
SHA256 = "b954fe9fd535aeed13097e0a6e1a719caadd8d897fd4b175e4f84b45869f9c71"


def _file():
    return Path.home() / ".local/share/garmin-backup" / NAME


def _valid(data):
    return hashlib.sha256(data).hexdigest() == SHA256


def _installed():
    try:
        return importlib.import_module("garmin_fit_sdk").Profile
    except ImportError:
        return None


def _saved():
    try:
        data = _file().read_bytes()
    except OSError:
        return None
    return data if _valid(data) else None


def missing():
    return _installed() is None and _saved() is None


def download():
    import requests

    from .archive import atomic_write
    try:
        r = requests.get(URL, timeout=30)
        r.raise_for_status()
    except requests.RequestException:
        raise ValueError("non riesco a scaricare il componente FIT di Garmin: serve la connessione, "
                         "solo la prima volta") from None
    if not _valid(r.content):
        raise ValueError("il componente FIT scaricato non è quello atteso: non lo uso")
    _file().parent.mkdir(parents=True, exist_ok=True)
    atomic_write(_file(), r.content)


def load():
    profile = _installed()
    if profile is None:
        data = _saved()
        if data is None:
            raise ValueError("manca il componente FIT di Garmin")
        scope = {}
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            exec(compile(z.read("garmin_fit_sdk/profile.py"), "profile.py", "exec"), scope)
        profile = scope["Profile"]
    return profile
