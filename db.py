"""SQLite helpers for the salon booking app."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

DB_PATH = Path(__file__).parent / "salon.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS stylists (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  name          TEXT    NOT NULL,
  title         TEXT    NOT NULL,
  years         INTEGER NOT NULL,
  specialty     TEXT    NOT NULL,
  bio           TEXT    NOT NULL,
  accent_color  TEXT    NOT NULL,
  open_hour     INTEGER NOT NULL,
  close_hour    INTEGER NOT NULL,
  working_days  TEXT    NOT NULL,
  display_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS services (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  name             TEXT    NOT NULL UNIQUE,
  duration_minutes INTEGER NOT NULL,
  price_cents      INTEGER NOT NULL,
  description      TEXT
);

CREATE TABLE IF NOT EXISTS stylist_services (
  stylist_id INTEGER NOT NULL REFERENCES stylists(id) ON DELETE CASCADE,
  service_id INTEGER NOT NULL REFERENCES services(id) ON DELETE CASCADE,
  PRIMARY KEY (stylist_id, service_id)
);

CREATE TABLE IF NOT EXISTS blackouts (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  stylist_id INTEGER NOT NULL REFERENCES stylists(id) ON DELETE CASCADE,
  date       TEXT    NOT NULL,
  reason     TEXT,
  UNIQUE(stylist_id, date)
);

CREATE TABLE IF NOT EXISTS appointments (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  stylist_id     INTEGER NOT NULL REFERENCES stylists(id),
  service_id     INTEGER NOT NULL REFERENCES services(id),
  date           TEXT    NOT NULL,
  start_time     TEXT    NOT NULL,
  end_time       TEXT    NOT NULL,
  customer_name  TEXT    NOT NULL,
  customer_phone TEXT    NOT NULL,
  customer_email TEXT,
  notes          TEXT,
  created_at     TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_appt_stylist_date ON appointments(stylist_id, date);
"""

STYLISTS_SEED = [
    {
        "name": "Maya Chen",
        "title": "Senior Stylist",
        "years": 12,
        "specialty": "Precision cuts & color",
        "bio": (
            "Maya trained in Tokyo and has spent the last decade perfecting "
            "precision bobs and dimensional color work. She's the person to "
            "see when you want a real transformation — and she'll talk you "
            "out of one if it isn't right for you."
        ),
        "accent_color": "#b9745d",
        "open_hour": 9,
        "close_hour": 17,
        "working_days": "0,1,2,3,4,5",
        "display_order": 1,
    },
    {
        "name": "Theo Park",
        "title": "Stylist",
        "years": 5,
        "specialty": "Textured cuts, fades, beards",
        "bio": (
            "Theo specializes in modern men's cuts, skin fades, and beard "
            "shaping. He's quick, exacting, and great at low-maintenance "
            "looks that grow out cleanly. Off Mondays — he plays in a band."
        ),
        "accent_color": "#4a7c7e",
        "open_hour": 10,
        "close_hour": 19,
        "working_days": "1,2,3,4,5",
        "display_order": 2,
    },
    {
        "name": "Sofia Reyes",
        "title": "Junior Stylist",
        "years": 2,
        "specialty": "Balayage & blow-outs",
        "bio": (
            "Sofia is our balayage specialist and the fastest blow-out in "
            "the salon. She trained under Maya and has a great eye for "
            "warm, sun-kissed color. Works the weekend shift."
        ),
        "accent_color": "#8e6fae",
        "open_hour": 11,
        "close_hour": 18,
        "working_days": "2,3,4,5,6",
        "display_order": 3,
    },
]

SERVICES_SEED = [
    {"name": "Haircut",          "duration_minutes": 30,  "price_cents": 4000,  "description": "Cut and style"},
    {"name": "Beard trim",       "duration_minutes": 30,  "price_cents": 2000,  "description": "Shape and tidy"},
    {"name": "Blow-out",         "duration_minutes": 30,  "price_cents": 3500,  "description": "Wash and style"},
    {"name": "Color",            "duration_minutes": 90,  "price_cents": 12000, "description": "Single-process or balayage"},
    {"name": "Haircut + Color",  "duration_minutes": 120, "price_cents": 15000, "description": "Full transformation"},
]

STYLIST_SERVICES = {
    "Maya Chen":   ["Haircut", "Beard trim", "Blow-out", "Color", "Haircut + Color"],
    "Theo Park":   ["Haircut", "Beard trim"],
    "Sofia Reyes": ["Haircut", "Blow-out", "Color"],
}


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        _seed_if_empty(conn)


def _seed_if_empty(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) FROM stylists").fetchone()[0] > 0:
        return

    stylist_ids: dict[str, int] = {}
    for s in STYLISTS_SEED:
        cur = conn.execute(
            """INSERT INTO stylists
               (name, title, years, specialty, bio, accent_color,
                open_hour, close_hour, working_days, display_order)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (s["name"], s["title"], s["years"], s["specialty"], s["bio"],
             s["accent_color"], s["open_hour"], s["close_hour"],
             s["working_days"], s["display_order"]),
        )
        stylist_ids[s["name"]] = cur.lastrowid

    service_ids: dict[str, int] = {}
    for sv in SERVICES_SEED:
        cur = conn.execute(
            """INSERT INTO services (name, duration_minutes, price_cents, description)
               VALUES (?, ?, ?, ?)""",
            (sv["name"], sv["duration_minutes"], sv["price_cents"], sv["description"]),
        )
        service_ids[sv["name"]] = cur.lastrowid

    for stylist_name, svc_names in STYLIST_SERVICES.items():
        for svc_name in svc_names:
            conn.execute(
                "INSERT INTO stylist_services (stylist_id, service_id) VALUES (?, ?)",
                (stylist_ids[stylist_name], service_ids[svc_name]),
            )


# ---------------------------------------------------------------------------
# Stylists
# ---------------------------------------------------------------------------

def list_stylists() -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM stylists ORDER BY display_order, name"
        ).fetchall()


def get_stylist(stylist_id: int) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM stylists WHERE id = ?", (stylist_id,)
        ).fetchone()


# ---------------------------------------------------------------------------
# Services
# ---------------------------------------------------------------------------

def get_service(service_id: int) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM services WHERE id = ?", (service_id,)
        ).fetchone()


def services_for_stylist(stylist_id: int) -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            """SELECT s.* FROM services s
               JOIN stylist_services ss ON ss.service_id = s.id
               WHERE ss.stylist_id = ?
               ORDER BY s.duration_minutes, s.name""",
            (stylist_id,),
        ).fetchall()


def stylist_offers_service(stylist_id: int, service_id: int) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT 1 FROM stylist_services WHERE stylist_id = ? AND service_id = ?",
            (stylist_id, service_id),
        ).fetchone()
    return row is not None


# ---------------------------------------------------------------------------
# Blackouts
# ---------------------------------------------------------------------------

def list_blackouts() -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            """SELECT b.id, b.stylist_id, b.date, b.reason, s.name AS stylist_name,
                      s.accent_color
               FROM blackouts b
               JOIN stylists s ON s.id = b.stylist_id
               ORDER BY b.date, s.name"""
        ).fetchall()


def is_blacked_out(stylist_id: int, date_str: str) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT 1 FROM blackouts WHERE stylist_id = ? AND date = ?",
            (stylist_id, date_str),
        ).fetchone()
    return row is not None


class BlackoutExistsError(Exception):
    pass


def add_blackout(stylist_id: int, date_str: str, reason: str | None) -> int:
    try:
        with get_conn() as conn:
            cur = conn.execute(
                "INSERT INTO blackouts (stylist_id, date, reason) VALUES (?, ?, ?)",
                (stylist_id, date_str, reason or None),
            )
            return cur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise BlackoutExistsError(
            f"Stylist {stylist_id} is already blacked out on {date_str}"
        ) from exc


def delete_blackout(blackout_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM blackouts WHERE id = ?", (blackout_id,))
        return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Appointments
# ---------------------------------------------------------------------------

def appointments_for_stylist_date(stylist_id: int, date_str: str) -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            """SELECT * FROM appointments
               WHERE stylist_id = ? AND date = ?
               ORDER BY start_time""",
            (stylist_id, date_str),
        ).fetchall()


def list_appointments(date_str: str, stylist_id: int | None = None) -> list[sqlite3.Row]:
    query = """
        SELECT a.*, s.name AS stylist_name, s.accent_color,
               sv.name AS service_name, sv.duration_minutes, sv.price_cents
        FROM appointments a
        JOIN stylists s  ON s.id  = a.stylist_id
        JOIN services sv ON sv.id = a.service_id
        WHERE a.date = ?
    """
    params: list = [date_str]
    if stylist_id is not None:
        query += " AND a.stylist_id = ?"
        params.append(stylist_id)
    query += " ORDER BY a.start_time, s.name"
    with get_conn() as conn:
        return conn.execute(query, params).fetchall()


class SlotTakenError(Exception):
    """Raised when the requested window overlaps an existing booking or a blackout."""


def create_appointment(
    *,
    stylist_id: int,
    service_id: int,
    date: str,
    start_time: str,
    end_time: str,
    customer_name: str,
    customer_phone: str,
    customer_email: str | None,
    notes: str | None,
) -> int:
    with get_conn() as conn:
        blacked = conn.execute(
            "SELECT 1 FROM blackouts WHERE stylist_id = ? AND date = ?",
            (stylist_id, date),
        ).fetchone()
        if blacked:
            raise SlotTakenError("Stylist is unavailable on this date")

        overlap = conn.execute(
            """SELECT 1 FROM appointments
               WHERE stylist_id = ? AND date = ?
                 AND start_time < ? AND end_time > ?
               LIMIT 1""",
            (stylist_id, date, end_time, start_time),
        ).fetchone()
        if overlap:
            raise SlotTakenError(f"{date} {start_time} is no longer available")

        cur = conn.execute(
            """INSERT INTO appointments
               (stylist_id, service_id, date, start_time, end_time,
                customer_name, customer_phone, customer_email, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (stylist_id, service_id, date, start_time, end_time,
             customer_name, customer_phone, customer_email or None, notes or None),
        )
        return cur.lastrowid


def delete_appointment(appointment_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM appointments WHERE id = ?", (appointment_id,))
        return cur.rowcount > 0
