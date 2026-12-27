"""Garmin finto per provare l'app e per i test: nessun contatto con la rete."""
import io
import time
import zipfile
from datetime import datetime, timedelta

from garminconnect import (Garmin, GarminConnectAuthenticationError, GarminConnectNotFoundError,
                           GarminConnectTooManyRequestsError)

KINDS = [("running", "Corsa mattutina", 10200), ("cycling", "Giro in bici", 42300),
         ("strength_training", "Forza", 0), ("lap_swimming", "Nuoto", 1500),
         ("hiking", "Escursione", 12800), ("treadmill_running", "Tapis roulant", 6000)]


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
        body = b"\x0e\x10\x00\x00\x00\x00\x00\x00.FIT" + aid.encode()
        if fmt is not Garmin.ActivityDownloadFormat.ORIGINAL:
            return b"<xml/>" + aid.encode()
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
