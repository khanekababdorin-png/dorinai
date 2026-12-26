"""T-094 (owner) part C — the SALES USE of a branch (filled in part C). Nothing is stored: stock.load asks here."""
from datetime import date, timedelta

from apps.salesfiles.services import START, night_rows


def night_days(place) -> set:
    """The days of this branch that have a live NIGHT file (a month file never fills a night)."""
    far = date(9999, 12, 31)
    return set(night_rows(place, START - timedelta(days=3660), far).values_list("file__period_start", flat=True).distinct())


def moves(place, first, last, ids):
    """[(item id, stock.Move)] — the sales use of the nights first..last (part C)."""
    return []


def notes(place, rows, user):
    """Neutral notes of a branch's stock page (part C)."""
    return None
