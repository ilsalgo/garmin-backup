"""Garmin finto per provare l'app e per i test: nessun contatto con la rete."""
import io
import struct
import time
import zipfile
from datetime import datetime, timedelta, timezone

from garminconnect import (Garmin, GarminConnectAuthenticationError, GarminConnectNotFoundError,
                           GarminConnectTooManyRequestsError)

from .importer import FIT_EPOCH

KINDS = [("running", "Corsa mattutina", 10200), ("cycling", "Giro in bici", 42300),
         ("strength_training", "Forza", 0), ("lap_swimming", "Nuoto", 1500),
         ("hiking", "Escursione", 12800), ("treadmill_running", "Tapis roulant", 6000)]


def fit(start, dur, dist, kind=4):
    """Un file FIT minimo ma valido."""
    def msg(num, fields):
        d = bytes([0x40, 0, 0]) + struct.pack("<HB", num, len(fields))
        d += b"".join(bytes([f, struct.calcsize(c), {"B": 0, "I": 0x86}[c]]) for f, c, _ in fields)
        return d + b"\0" + b"".join(struct.pack("<" + c, v) for _, c, v in fields)
    t = start - FIT_EPOCH
    body = msg(0, [(0, "B", kind), (4, "I", t)]) + msg(18, [(2, "I", t), (7, "I", dur * 1000), (9, "I", dist * 100)])
    return struct.pack("<BBHI4s", 12, 16, 0, len(body), b".FIT") + body + b"\0\0"


def activities(n=250):
    t0 = datetime(2026, 12, 20, 8, 15)
    out = []
    for i in range(n):
        kind, name, dist = KINDS[i % len(KINDS)]
        out.append({"activityId": 9000 - i, "activityName": name, "distance": float(dist),
                    "startTimeLocal": str(t0 - timedelta(days=i)), "duration": 3600.0,
                    "activityType": {"typeKey": kind}, "manualActivity": i == 7})
    return out


class DemoGarmin:
    full_name = "Utente Demo"

    def __init__(self, n=250, latency=0.0):
        self.acts, self.latency = activities(n), latency
        self.list_calls, self.downloads = 0, []
        self.fail = {}  # id -> eccezione

    def get_activities(self, start, limit):
        time.sleep(self.latency)
        self.list_calls += 1
        return self.acts[start:start + limit]

    def download_activity(self, aid, fmt):
        time.sleep(self.latency)
        self.downloads.append((int(aid), fmt.name))
        if int(aid) in self.fail:
            raise self.fail[int(aid)]
        if fmt is not Garmin.ActivityDownloadFormat.ORIGINAL:
            return b"<xml/>" + aid.encode()
        act = next(a for a in self.acts if a["activityId"] == int(aid))
        start = datetime.fromisoformat(act["startTimeLocal"]).replace(tzinfo=timezone.utc)
        body = fit(int(start.timestamp()), int(act["duration"]), int(act["distance"]))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(f"{aid}_ACTIVITY.fit", body)
        return buf.getvalue()


class DemoAuth:
    """Password 'errata' = rifiutata, 'limite' = 429, 'mfa' = chiede il codice 123456."""

    def __init__(self):
        self.pending = False

    def has_saved(self):
        return False

    def login(self, email, password):
        if password == "errata":
            raise GarminConnectAuthenticationError("no")
        if password == "limite":
            raise GarminConnectTooManyRequestsError("429")
        if password == "mfa":
            self.pending = True
            return None
        return DemoGarmin(latency=0.05)

    def resume(self, code):
        if not self.pending or code != "123456":
            raise GarminConnectAuthenticationError("no")
        self.pending = False
        return DemoGarmin(latency=0.05)

    def saved(self):
        raise GarminConnectNotFoundError("no")
