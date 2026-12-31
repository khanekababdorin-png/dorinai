"""T-095 (owner) part F — the forgotten-load hint. DISPLAY ONLY: nothing is ever saved by itself; the central side (or
the owner) confirms by sending the normal «فروش به شعبه» form, which may carry the real (earlier) date.

* `missing_loads(branch)` .. a branch item whose stock the night sales brought near or below zero (at most one pack;
                             one kg / one piece without a pack size) since its base, with NO load (confirmed or on its
                             way) since that base → one neutral line «احتمالاً باری ثبت نشده».
* `count_matches(branch)` .. at a count, a central SHORTAGE that equals a branch SURPLUS of the same item (counts at
                             most COUNT_DAYS apart) → shown as a probable unrecorded load.
Shown to the central manager and the owner only (the central page); never to the branch."""
from datetime import timedelta
from decimal import Decimal

from . import access, parts, stock

COUNT_DAYS = 7
TOLERANCE = Decimal("0.1")          # kg (or pieces) — two counts «equal» within this


def _near(s):
    return s.current_size or Decimal(1)


def missing_loads(branch, day=None, reader=None):
    """`reader` (T-109): the stock.Reader of the page, so that no place is read twice; its day is used."""
    if access.is_central(branch) or not parts.place_on(branch):
        return []
    reader = reader or stock.Reader(stock.stock_items(), day)
    day, out = reader.day, []
    for s in reader.load(branch).values():
        st = s.state(day)
        if st.base_day is None or st.qty is None:
            continue
        since = [m for m in s.moves if st.base_day < m.day <= day]
        uses = [m for m in since if m.kind == "use" and m.known and m.loose]
        if not uses or any(m.kind == "in" for m in since):
            continue
        total = st.qty.total
        if total is not None and total <= _near(s):
            out.append({"item": s.item, "total": total, "day": max(m.day for m in uses),
                        "text": stock.amount_text(abs(total), s.piece), "below": total < 0})
    return out


def count_matches(branch, day=None, reader=None):
    if access.is_central(branch) or not parts.place_on(branch):
        return []
    central = next((p for p in access.all_places() if access.is_central(p)), None)
    if central is None:
        return []
    reader = reader or stock.Reader(stock.stock_items(), day)
    day = reader.day
    cdata, bdata = reader.load(central), reader.load(branch)
    out = []
    for it in reader.items:
        cs, bs = cdata[it.pk], bdata[it.pk]
        cc, bc = cs.latest_count(day), bs.latest_count(day)
        if cc is None or bc is None or abs((cc.day - bc.day).days) > COUNT_DAYS:
            continue
        if cs.in_swap or bs.in_swap:
            continue                  # an interchangeable item is judged on its group total only (finance review)
        dc, db = cs.diff(cc), bs.diff(bc)
        if dc is None or db is None or dc >= 0 or db <= 0:
            continue
        if abs(dc + db) <= TOLERANCE:
            out.append({"item": it, "qty": db, "day": min(cc.day, bc.day), "text": stock.amount_text(db, it.is_piece)})
    return out


def for_branch(branch, reader=None):
    """Both kinds for the central page of one branch (one list, one line each)."""
    reader = reader or stock.Reader(stock.stock_items())
    rows = [{**r, "why": "low"} for r in missing_loads(branch, reader=reader)]
    seen = {r["item"].pk for r in rows}
    rows += [{**r, "why": "count"} for r in count_matches(branch, reader=reader) if r["item"].pk not in seen]
    return rows
