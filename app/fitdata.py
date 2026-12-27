"""Estrae da un FIT tutti i dati riassuntivi, pronti per una riga di foglio di calcolo."""
import math
import struct
from datetime import datetime, timedelta, timezone

from . import fitprofile

MESSAGES, TYPES = {}, {}  # riempiti al primo uso
EPOCH = datetime(1989, 12, 31)
SESSION, LAP, RECORD, FIELD_DESC, ZONES = 18, 19, 20, 206, 216
# Ordine delle colonne tecniche nel foglio
ORDER = [SESSION, ZONES, 12, 26, 34, 0, 49, 7, 3]
# codice base -> (formato struct, valore "non presente")
BASE = {0: ("B", 0xFF), 1: ("b", 0x7F), 2: ("B", 0xFF), 3: ("h", 0x7FFF), 4: ("H", 0xFFFF),
        5: ("i", 0x7FFFFFFF), 6: ("I", 0xFFFFFFFF), 8: ("f", None), 9: ("d", None), 10: ("B", 0),
        11: ("H", 0), 12: ("I", 0), 13: ("B", 0xFF), 14: ("q", 2**63 - 1), 15: ("Q", 2**64 - 1),
        16: ("Q", 0)}


def load_profile():
    if not MESSAGES:
        profile = fitprofile.load()
        TYPES.update(profile["types"])
        MESSAGES.update(profile["messages"])


def _raw(data, base, endian):
    """Valore, lista di valori, testo, oppure None se il campo è vuoto."""
    if base & 31 == 7:
        return data.split(b"\0")[0].decode("utf-8", "replace").strip() or None
    if base & 31 not in BASE:
        return None
    c, invalid = BASE[base & 31]
    n = len(data) // struct.calcsize(c)
    vals = struct.unpack(endian + c * n, data[:n * struct.calcsize(c)])
    vals = [None if v == invalid or (isinstance(v, float) and not math.isfinite(v)) else v for v in vals]
    if all(v is None for v in vals):
        return None
    return vals[0] if n == 1 else vals


def parse(b):
    """{numero messaggio: [{campo: valore grezzo}]}, conteggi, descrizione dei campi Connect IQ."""
    if b[8:12] != b".FIT":
        raise ValueError("non è un file FIT")
    p, end = b[0], min(len(b), b[0] + struct.unpack("<I", b[4:8])[0])
    defs, msgs, counts, custom = {}, {}, {}, {}
    want = set(ORDER) | {FIELD_DESC}
    while p < end:
        h = b[p]
        p += 1
        if h & 0x80:
            d = defs[(h >> 5) & 3]
        elif h & 0x40:
            e = ">" if b[p + 1] else "<"
            num, n = struct.unpack(e + "HB", b[p + 2:p + 5])
            p += 5
            fields = [tuple(b[p + 3 * i:p + 3 * i + 3]) for i in range(n)]
            p += 3 * n
            dev = []
            if h & 0x20:
                n = b[p]
                p += 1
                dev = [tuple(b[p + 3 * i:p + 3 * i + 3]) for i in range(n)]
                p += 3 * n
            defs[h & 15] = (e, num, fields, dev, sum(f[1] for f in fields + dev))
            continue
        else:
            d = defs[h & 15]
        e, num, fields, dev, size = d
        counts[num] = counts.get(num, 0) + 1
        if num in want:
            q, m = p, {}
            for f, s, base in fields:
                v = _raw(b[q:q + s], base, e)
                if v is not None:
                    m[f] = v
                q += s
            for f, s, idx in dev:
                if (idx, f) in custom:
                    v = _raw(b[q:q + s], custom[idx, f][1], e)
                    if v is not None:
                        m[idx, f] = v
                q += s
            if num == FIELD_DESC and 2 in m:
                custom[m.get(0, 0), m.get(1, 0)] = (m.get(3) or f"campo {m.get(1)}", m[2], m.get(8) or "")
            msgs.setdefault(num, []).append(m)
        p += size
    return msgs, counts, custom


def _convert(field, v):
    if isinstance(v, list):
        return [None if x is None else _convert(field, x) for x in v]
    if isinstance(v, str):
        return v
    t = field["type"]
    if t in ("date_time", "local_date_time"):
        return EPOCH + timedelta(seconds=v)
    if t == "bool":
        return "sì" if v else "no"
    if t in TYPES and t not in ("message_index", "left_right_balance", "left_right_balance_100"):
        return TYPES[t].get(v, TYPES[t].get(str(v), v))
    if field["units"] == "semicircles":
        return round(v * 180 / 2**31, 7)
    scale, offset = field["scale"][0] if field["scale"] else 1, field["offset"][0] if field["offset"] else 0
    return v if scale == 1 and not offset else round(v / scale - offset, 6)


def _merge(sessions):
    """Più sessioni (multisport): somma i totali, estremi per max/min, media pesata sul tempo."""
    if len(sessions) == 1:
        return sessions[0]
    out = {}
    for s in sessions:
        for k in s:
            out.setdefault(k, s[k])
    for k in out:
        name = MESSAGES[SESSION]["fields"][k]["name"] if k in MESSAGES[SESSION]["fields"] else ""
        have = [(s[k], s.get(7) or 1) for s in sessions if isinstance(s.get(k), (int, float))]
        if not have:
            continue
        vals = [v for v, _ in have]
        if name.startswith("total_") or name == "num_laps":
            out[k] = sum(vals)
        elif "max_" in name:
            out[k] = max(vals)
        elif "min_" in name:
            out[k] = min(vals)
        elif "avg_" in name:
            out[k] = sum(v * w for v, w in have) / sum(w for _, w in have)
    return out


def _unit(u):
    u = u[0] if isinstance(u, list) and u else u
    return f" [{'gradi' if u == 'semicircles' else u}]" if u else ""


def technical(msgs, custom):
    """{intestazione: (ordine, valore)} con i nomi ufficiali dei campi FIT."""
    out = {}

    def put(header, order, v):
        if isinstance(v, list):
            if len(v) > 12 or any(isinstance(x, str) for x in v):
                out[header] = (order, ", ".join("" if x is None else str(x) for x in v))
            else:
                for i, x in enumerate(v):
                    if x is not None:
                        out[header.replace(" [", f" {i + 1} [", 1) if " [" in header
                            else f"{header} {i + 1}"] = (order + (i,), x)
        else:
            out[header] = (order, v)

    for pos, num in enumerate(ORDER):
        found = msgs.get(num)
        if num == ZONES and found:
            found = [m for m in found if m.get(0) == SESSION]
        if not found:
            continue
        spec, m = MESSAGES[num], _merge(found) if num == SESSION else found[0]
        for k, v in m.items():
            if isinstance(k, tuple):
                name, _, unit = custom[k]
                put(f"ciq.{name}{_unit(unit)}", (len(ORDER), *k), v)
            elif k in spec["fields"]:
                f = spec["fields"][k]
                put(f"{spec['name']}.{f['name']}{'' if f['type'] == 'date_time' else _unit(f['units'])}", (pos, k), _convert(f, v))
    return out


def _time(seconds):
    return timedelta(seconds=round(seconds)) if seconds else None


# Colonne principali, in italiano, sempre presenti e in quest'ordine
MAIN = ["ID attività", "Data", "Sport", "Nome", "Distanza (km)", "Durata",
        "Passo medio (min/km)", "Velocità media (km/h)", "FC media", "FC max", "Calorie",
        "Dislivello + (m)", "Dislivello - (m)", "Cadenza media", "Potenza media (W)",
        "Potenza normalizzata (W)", "Effetto aerobico", "Effetto anaerobico", "Carico allenamento",
        "Temperatura media (°C)", "Giri", "Punti registrati", "Dispositivo", "File"]


def basic_row(act, file):
    """Riga dai soli dati dell'archivio, per attività senza FIT."""
    try:
        start = datetime.fromisoformat(act["start"])
    except ValueError:
        start = act["start"] or None
    return {"ID attività": act["id"], "Data": start, "Sport": act["sport"], "Nome": act["name"],
            "Distanza (km)": round(act["km"], 3), "Durata": _time(act["seconds"]), "File": file}


def fit_row(act, file, data):
    """(principali, tecniche) di un'attività."""
    load_profile()
    msgs, counts, custom = parse(data)
    tech = technical(msgs, custom)
    main = basic_row(act, file)

    def g(name, num=SESSION):
        f = next(f for f in MESSAGES[num]["fields"].values() if f["name"] == name)
        return tech.get(f"{MESSAGES[num]['name']}.{name}{_unit(f['units'])}", (0, None))[1]

    timer = g("total_timer_time") or g("total_elapsed_time")
    speed = g("enhanced_avg_speed") or g("avg_speed")
    if not speed and timer and act["km"]:
        speed = act["km"] * 1000 / timer
    cadence = g("avg_cadence")
    on_foot = act["group"] in ("corsa", "camminata")
    if cadence is not None:
        cadence = round((cadence + (g("avg_fractional_cadence") or 0)) * (2 if on_foot else 1))
    maker, product = g("manufacturer", 0), g("product", 0)
    if maker == "garmin" and product is not None:
        names = TYPES["garmin_product"]
        product = names.get(product, names.get(str(product), product))
    main.update({
        "Passo medio (min/km)": _time(1000 / speed) if speed and on_foot else None,
        "Velocità media (km/h)": round(speed * 3.6, 2) if speed else None,
        "FC media": g("avg_heart_rate"), "FC max": g("max_heart_rate"), "Calorie": g("total_calories"),
        "Dislivello + (m)": g("total_ascent"), "Dislivello - (m)": g("total_descent"),
        "Cadenza media": cadence, "Potenza media (W)": g("avg_power"),
        "Potenza normalizzata (W)": g("normalized_power"),
        "Effetto aerobico": g("total_training_effect"),
        "Effetto anaerobico": g("total_anaerobic_training_effect"),
        "Carico allenamento": round(g("training_load_peak"), 1) if g("training_load_peak") else None,
        "Temperatura media (°C)": g("avg_temperature"),
        "Giri": counts.get(LAP), "Punti registrati": counts.get(RECORD),
        "Dispositivo": " ".join(str(x) for x in (maker, product) if x is not None) or None})
    return main, tech


def worker(job):
    """Per i processi paralleli: (principali, tecniche, errore)."""
    act, rel, path = job
    try:
        if not rel.lower().endswith(".fit"):
            return basic_row(act, rel), {}, None
        with open(path, "rb") as f:
            return *fit_row(act, rel, f.read()), None
    except Exception as e:
        return basic_row(act, rel), {}, f"{type(e).__name__}: {e}"
