"""SismoAg panel cekirdegi: paket cozme, bina durumu, onceliklendirme, kayit.

Arayuzden bagimsizdir; bu sayede donanim olmadan test edilebilir.
"""
import csv
import json
import math
import os
import re
from dataclasses import dataclass, field
from datetime import datetime

STATUS_LABELS = {"N": "Normal", "S": "Sallantı", "H": "Hasarlı", "Y": "YIKILDI", "K": "Veri Yok"}
SEVERITY = {"N": 0, "K": 1, "S": 2, "H": 3, "Y": 4}
LATCHED = ("H", "Y")

# Verici 5 dk + en fazla 30 sn arayla kalp atisi gonderir; 3 tanesinin kacmasi sessizliktir
SILENCE_TIMEOUT_S = 3 * 330

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,8}$")
_LEGACY_RE = re.compile(r"^([A-Za-z0-9_-]{1,8}):([NSHYK])(?::(-?\d+(?:\.\d+)?))?$")


def valid_building_id(value):
    return isinstance(value, str) and _ID_RE.fullmatch(value) is not None


def parse_line(line):
    """Seri porttan gelen satiri pakete cevirir; tanimadigi satirda None doner."""
    line = line.strip()
    rssi = snr = None
    if line.startswith("RX|"):
        parts = line.split("|", 3)
        if len(parts) != 4:
            return None
        try:
            rssi, snr = int(parts[1]), float(parts[2])
        except ValueError:
            return None
        line = parts[3]

    if line.startswith("{"):
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            return None
        if not isinstance(data, dict):
            return None
    else:
        match = _LEGACY_RE.match(line)
        if not match:
            return None
        data = {"id": match[1], "s": match[2], "a": float(match[3] or 0)}

    bid, status = data.get("id"), data.get("s")
    if not valid_building_id(bid) or not isinstance(status, str) or status not in SEVERITY:
        return None

    cols = data.get("c", data.get("cols", []))
    cols = list(cols) if isinstance(cols, (str, list)) else []
    if any(not isinstance(c, str) or c not in SEVERITY for c in cols):
        return None

    try:
        accel, tilt = float(data.get("a", 0)), float(data.get("e", 0))
        if not all(math.isfinite(value) for value in (accel, tilt)) or (
            snr is not None and not math.isfinite(snr)
        ):
            return None
        return {
            "id": bid,
            "s": status,
            "a": accel,
            "e": tilt,
            "cols": cols,
            "n": data.get("n"),
            "t": data.get("t", "E"),
            "up": data.get("up"),
            "rssi": rssi,
            "snr": snr,
        }
    except (TypeError, ValueError, OverflowError):
        return None


@dataclass
class Building:
    id: str
    lat: float = None
    lon: float = None
    status: str = "K"
    accel: float = 0.0
    tilt: float = 0.0
    cols: list = field(default_factory=list)
    last_seen: float = None
    rssi: int = None
    snr: float = None
    last_seq: int = None
    received: int = 0
    lost: int = 0
    silent: bool = False
    ever_shaken: bool = False

    @property
    def priority(self):
        """Ekip yonlendirme puani. Sarsildiktan sonra susan bina, cihazi yikilmis
        olabilecegi icin ayakta gorunen binadan once gelir."""
        destroyed = self.cols.count("Y")
        if self.status == "Y":
            return 100 + destroyed * 10
        if self.silent and self.ever_shaken:
            return 90
        if self.status == "H":
            return 70
        if self.status == "S":
            return 50
        if self.silent:
            return 30
        return 0


class Registry:
    def __init__(self):
        self.buildings = {}

    def add(self, bid, lat=None, lon=None):
        building = self.buildings.get(bid)
        if building is None:
            building = self.buildings[bid] = Building(bid, lat, lon)
        elif lat is not None:
            building.lat, building.lon = lat, lon
        return building

    def ingest(self, pkt, now):
        """Paketi isler. Tekrar gelen (ACK kacmis) paket durum degistirmez.
        Donus: (bina, degisti_mi)."""
        building = self.add(pkt["id"])
        n = pkt["n"]
        before = (building.status, building.silent, list(building.cols))
        building.last_seen = now
        building.silent = False
        if pkt["rssi"] is not None:
            building.rssi, building.snr = pkt["rssi"], pkt["snr"]

        if isinstance(n, int):
            if n == building.last_seq:
                return building, before != (building.status, building.silent, building.cols)
            if building.last_seq is not None and n > building.last_seq:
                building.lost += n - building.last_seq - 1
            building.last_seq = n  # n kuculduyse cihaz yeniden baslamistir
        building.received += 1

        # H ve Y kalicidir; yeni gelen daha hafif durum bunlari ezmez
        status = pkt["s"]
        if building.status in LATCHED and SEVERITY[status] < SEVERITY[building.status]:
            status = building.status
        building.status = status
        if status in ("S", "H", "Y"):
            building.ever_shaken = True

        building.accel = pkt["a"]
        building.tilt = pkt["e"]
        cols = pkt["cols"]
        if cols:
            old = building.cols
            if len(old) == len(cols):
                cols = [o if o in LATCHED and SEVERITY[c] < SEVERITY[o] else c
                        for o, c in zip(old, cols)]
            building.cols = cols
        return building, before != (building.status, building.silent, building.cols)

    def check_silence(self, now, timeout=SILENCE_TIMEOUT_S):
        """Zamaninda haber vermeyen binalari isaretler, yeni susanlari dondurur."""
        newly = []
        for building in self.buildings.values():
            if building.last_seen is None or building.silent:
                continue
            if now - building.last_seen > timeout:
                building.silent = True
                newly.append(building)
        return newly

    def triage(self):
        ranked = [b for b in self.buildings.values() if b.priority > 0]
        return sorted(ranked, key=lambda b: (-b.priority, b.id))

    def save(self, path):
        data = {b.id: {"lat": b.lat, "lon": b.lon, "status": b.status, "cols": b.cols,
                       "ever_shaken": b.ever_shaken}
                for b in self.buildings.values()}
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)

    def load(self, path):
        if not os.path.exists(path):
            return
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for bid, item in data.items():
            building = self.add(bid, item.get("lat"), item.get("lon"))
            building.status = item.get("status", "K")
            building.cols = item.get("cols", [])
            building.ever_shaken = item.get("ever_shaken", False)


CSV_FIELDS = ["zaman", "id", "n", "t", "s", "a", "e", "cols", "up", "rssi", "snr"]


class EventLog:
    """Gercek paketleri CSV'ye yazar. Rapor verisine simulasyon karismasin diye
    simulasyon paketleri buraya gonderilmez."""

    def __init__(self, folder):
        os.makedirs(folder, exist_ok=True)
        name = datetime.now().strftime("kayit_%Y%m%d_%H%M%S.csv")
        self.path = os.path.join(folder, name)
        self._file = open(self.path, "w", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._file, CSV_FIELDS)
        self._writer.writeheader()

    def write(self, pkt):
        row = {k: pkt.get(k) for k in CSV_FIELDS if k not in ("zaman", "cols")}
        row["zaman"] = datetime.now().isoformat(timespec="milliseconds")
        row["cols"] = "".join(pkt["cols"])
        self._writer.writerow(row)
        self._file.flush()

    def close(self):
        self._file.close()


def lora_airtime_ms(payload_bytes, sf, bw_hz=125000, cr=1, preamble=8, crc=True):
    """Semtech SX1276 veri sayfasindaki hava suresi formulu (acik basliklikli mod)."""
    symbol_s = (2 ** sf) / bw_hz
    low_rate = 1 if symbol_s > 0.016 else 0
    numerator = 8 * payload_bytes - 4 * sf + 28 + (16 if crc else 0)
    payload_symbols = 8 + max(math.ceil(numerator / (4 * (sf - 2 * low_rate))) * (cr + 4), 0)
    return ((preamble + 4.25) + payload_symbols) * symbol_s * 1000
