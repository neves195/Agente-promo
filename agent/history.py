"""Histórico de preços em SQLite: mediana dos últimos N dias por modelo."""
import sqlite3
import statistics
from datetime import date, timedelta
from pathlib import Path

from .models import Offer


class History:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS prices (day TEXT, key TEXT, min_price REAL, PRIMARY KEY(day, key))")
        self.db.execute("CREATE TABLE IF NOT EXISTS alerted (url TEXT PRIMARY KEY, price REAL, day TEXT)")

    def median(self, key: str, days: int, before: date) -> float | None:
        since = (before - timedelta(days=days)).isoformat()
        rows = self.db.execute("SELECT min_price FROM prices WHERE key=? AND day>=? AND day<?",
                               (key, since, before.isoformat())).fetchall()
        return statistics.median(r[0] for r in rows) if len(rows) >= 3 else None

    def annotate(self, offers: list[Offer], days: int, today: date) -> None:
        for o in offers:
            med = self.median(o.model_key, days, today)
            if med:
                o.discount_vs_history = (med - o.price) / med
                o.extra["history_median"] = med

    def record(self, offers: list[Offer], today: date) -> None:
        best: dict[str, float] = {}
        for o in offers:
            best[o.model_key] = min(o.price, best.get(o.model_key, o.price))
        for key, price in best.items():
            self.db.execute("INSERT INTO prices VALUES (?,?,?) ON CONFLICT(day, key) DO UPDATE SET "
                            "min_price=MIN(min_price, excluded.min_price)", (today.isoformat(), key, price))
        self.db.commit()

    def new_alerts(self, offers: list[Offer]) -> list[Offer]:
        """Só devolve ofertas que ainda não geraram alerta (ou cujo preço caiu mais desde o último)."""
        fresh = []
        for o in offers:
            row = self.db.execute("SELECT price FROM alerted WHERE url=?", (o.url,)).fetchone()
            if row is None or o.price < row[0]:
                fresh.append(o)
        return fresh

    def mark_alerted(self, offers: list[Offer], today: date) -> None:
        for o in offers:
            self.db.execute("INSERT OR REPLACE INTO alerted VALUES (?,?,?)", (o.url, o.price, today.isoformat()))
        self.db.commit()
