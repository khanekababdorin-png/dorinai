"""T-095 (owner) part G — DISPLAY ONLY: the lunch and dinner POS of ONE branch on ONE day become ONE green card with
their sum; tapping it shows both. Different branches, other payments and void rows stay separate. Records, balances,
running totals and editing do not change (every part keeps its own links and delete button inside the card)."""
from django import template

register = template.Library()


def _get(r, name, default=None):
    return r.get(name, default) if isinstance(r, dict) else getattr(r, name, default)


def _central_key(r):
    obj = _get(r, "obj")
    if (_get(r, "kind") != "payment" or obj is None or getattr(obj, "source_kind", "") != "person_pos"
            or obj.is_void or _get(r, "before_opening") or _get(r, "unconfirmed")):
        return None
    return (_get(r, "date"), obj.person_id)


def _party_key(r):
    if _get(r, "kind") != "pos" or _get(r, "is_void") or _get(r, "before_opening"):
        return None
    loc = _get(r, "location")
    return (_get(r, "day"), getattr(loc, "pk", None))


def _merge(rows, key, amount):
    rows = list(rows)
    groups = {}
    for r in rows:
        k = key(r)
        if k is not None:
            groups.setdefault(k, []).append(r)
    out, done = [], set()
    for r in rows:
        k = key(r)
        if k is None or len(groups[k]) < 2:
            out.append(r)
            continue
        if k in done:
            continue
        done.add(k)
        parts = groups[k]
        out.append({"group": True, "parts": parts, "first": parts[0], "date": k[0], "day": k[0],
                    "amount": sum(amount(p) for p in parts), "running": _get(parts[0], "running")})
    return out


@register.filter
def pos_days_central(rows):
    """«حساب با مرکزی» rows (newest first): POS payments of one person on one day → one card."""
    return _merge(rows, _central_key, lambda r: _get(r, "credit") or 0)


@register.filter
def pos_days_party(rows):
    """Counterparty statement rows (newest first): «پوز» rows of one branch on one day → one card."""
    return _merge(rows, _party_key, lambda r: _get(r, "amount") or 0)
