"""Slot-window generation: per-stylist hours, blackouts, variable-duration services."""
from __future__ import annotations

from datetime import date as date_cls
from datetime import datetime

import db

DATE_FMT = "%Y-%m-%d"
START_GRANULARITY_MIN = 30  # candidate start times are every 30 minutes


def parse_date(value: str) -> date_cls:
    return datetime.strptime(value, DATE_FMT).date()


def hhmm_to_minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def minutes_to_hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def end_time(start: str, duration_min: int) -> str:
    return minutes_to_hhmm(hhmm_to_minutes(start) + duration_min)


def stylist_working_days(stylist) -> set[int]:
    return {int(x) for x in stylist["working_days"].split(",") if x != ""}


def is_working_day(stylist, d: date_cls) -> bool:
    return d.weekday() in stylist_working_days(stylist)


def available_windows(stylist_id: int, service_id: int, date_str: str) -> list[str]:
    """Start times where this service fits, the stylist is working, and nothing overlaps."""
    stylist = db.get_stylist(stylist_id)
    service = db.get_service(service_id)
    if stylist is None or service is None:
        return []

    d = parse_date(date_str)
    today = date_cls.today()
    if d < today:
        return []
    if not is_working_day(stylist, d):
        return []
    if db.is_blacked_out(stylist_id, date_str):
        return []

    duration = service["duration_minutes"]
    candidates: list[str] = []
    start_min = stylist["open_hour"] * 60
    cutoff = stylist["close_hour"] * 60
    while start_min + duration <= cutoff:
        candidates.append(minutes_to_hhmm(start_min))
        start_min += START_GRANULARITY_MIN

    if d == today:
        now_min = datetime.now().hour * 60 + datetime.now().minute
        candidates = [c for c in candidates if hhmm_to_minutes(c) > now_min]

    existing = db.appointments_for_stylist_date(stylist_id, date_str)
    if not existing:
        return candidates

    booked = [(hhmm_to_minutes(a["start_time"]), hhmm_to_minutes(a["end_time"])) for a in existing]

    def fits(start_hhmm: str) -> bool:
        s = hhmm_to_minutes(start_hhmm)
        e = s + duration
        return all(e <= a_s or s >= a_e for a_s, a_e in booked)

    return [c for c in candidates if fits(c)]
