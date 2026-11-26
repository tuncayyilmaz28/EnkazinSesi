"""SOS radio frames and local delivery receipts."""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from sismoag_core import valid_building_id

ID_PATTERN = re.compile(r"[0-9a-f]{16}")
FRESH_SECONDS = 120


@dataclass(frozen=True)
class SosReport:
    message_id: str
    node: str
    latitude: float | None
    longitude: float | None
    fix_time: int
    received: int

    @property
    def source(self):
        if not self.fix_time:
            return "Bina düğümü"
        age = self.received - self.fix_time
        return "Güncel telefon konumu" if 0 <= age <= FRESH_SECONDS else "Son bilinen telefon konumu"

    def location(self, registry):
        if self.latitude is not None:
            return self.latitude, self.longitude
        building = registry.buildings.get(self.node)
        if building is not None and building.lat is not None and building.lon is not None:
            return building.lat, building.lon
        return None


def parse_sos(line, received):
    parts = line.split("|")
    if len(parts) != 6 or parts[0] != "SOS1":
        return None
    _, message_id, node, lat, lon, fix = parts
    if not ID_PATTERN.fullmatch(message_id) or not valid_building_id(node):
        return None
    if any(not re.fullmatch(r"-?[0-9]{1,10}", field) for field in (lat, lon, fix)):
        return None
    lat, lon, fix = int(lat), int(lon), int(fix)
    if not (-900000000 <= lat <= 900000000 and -1800000000 <= lon <= 1800000000):
        return None
    if not 0 <= fix <= min(4294967295, received + 300) or (not fix and (lat or lon)):
        return None
    return SosReport(message_id, node, lat / 1e7 if fix else None, lon / 1e7 if fix else None, fix, received)


class SosInbox:
    def __init__(self, path):
        self.path = path

    def connect(self):
        db = sqlite3.connect(self.path)
        db.execute("""CREATE TABLE IF NOT EXISTS sos (
            message_id TEXT PRIMARY KEY, node TEXT NOT NULL, latitude REAL, longitude REAL,
            fix_time INTEGER NOT NULL, received INTEGER NOT NULL
        )""")
        return db

    def receive(self, report):
        """Commit before confirming. Retransmissions retain their original receipt time."""
        with closing(self.connect()) as db, db:
            values = (report.message_id, report.node, report.latitude, report.longitude,
                      report.fix_time, report.received)
            insert = db.execute("INSERT OR IGNORE INTO sos VALUES (?, ?, ?, ?, ?, ?)", values)
            stored = db.execute("SELECT * FROM sos WHERE message_id = ?", (report.message_id,)).fetchone()
            if stored[2:5] != values[2:5]:
                raise ValueError("SOS kimliği başka bir kayıtla çakışıyor")
        return SosReport(*stored), insert.rowcount == 1

    def recent(self, limit=100):
        with closing(self.connect()) as db:
            rows = db.execute("SELECT * FROM sos ORDER BY received DESC, rowid DESC LIMIT ?", (limit,))
            return [SosReport(*row) for row in rows]
