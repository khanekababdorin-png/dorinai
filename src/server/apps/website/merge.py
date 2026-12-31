"""T-108: the site's data = the CURRENT source + the owner's values on top.

A draft or release keeps whole copies of menu / packs / branches / site from the day it was saved. Only the fields the
owner can edit are taken from such a copy, matched by id (prices by the label of the variant, never by position).
Everything else — new dishes, order, layout, map links — comes from the current source, so an export never undoes a
newer change of the site. An owner value whose place is gone from the source is returned in `left_out`, never dropped
silently. A photo in a copy is the owner's only when it comes from the owner's library (assets/img/u/…); any other path is
just the source of that day."""
import copy
from dataclasses import dataclass

from apps.core.money import format_amount


@dataclass(frozen=True)
class LeftOut:
    """An owner value that has no place in the current source."""
    where: str           # in plain words
    value: str
    path: tuple          # where it is saved: ("menu", dish id[, label]) / ("texts", key) …


ITEM_FIELDS = ("name", "description")
PACK_FIELDS = ("name", "contents", "price_rial")
BRANCH_FIELDS = ("name", "address", "phone", "phoneDisplay", "hours")
SITE_FIELDS = ("hours",)


def is_library_path(path) -> bool:
    return str(path or "").startswith("assets/img/u/")


def _take(target, saved, fields):
    for f in fields:
        if saved.get(f) is not None:
            target[f] = copy.deepcopy(saved[f])
    if is_library_path(saved.get("image")):
        target["image"] = saved["image"]


def _by_id(rows):
    return {r.get("id"): r for r in rows or []}


def merge_menu(src, saved):
    out, left = copy.deepcopy(src), []
    old = _by_id((saved or {}).get("items"))
    for it in out["items"]:
        s = old.pop(it["id"], None)
        if s is None:
            continue
        _take(it, s, ITEM_FIELDS)
        prices = {v.get("label"): v.get("price_rial") for v in reversed(s.get("variants") or [])}
        for v in it["variants"]:
            p = prices.pop(v["label"], None)
            if p is not None:
                v["price_rial"] = p
        left += [LeftOut(f"قیمت «{it['name']} — {label}»", f"{format_amount(p)} ریال", ("menu", it["id"], label))
                 for label, p in prices.items() if isinstance(p, int)]
    left += [LeftOut("غذایی که دیگر در منوی سایت نیست", str(s.get("name")), ("menu", i)) for i, s in old.items()]
    return out, left


def merge_packs(src, saved):
    out, left = copy.deepcopy(src), []
    old = _by_id((saved or {}).get("packs"))
    for p in out["packs"]:
        s = old.pop(p["id"], None)
        if s:
            _take(p, s, PACK_FIELDS)
    if (saved or {}).get("common"):
        out["common"] = list(saved["common"])
    left += [LeftOut("پکی که دیگر در سایت نیست", str(s.get("name")), ("packs", i)) for i, s in old.items()]
    return out, left


def merge_branches(src, saved):
    out, left = copy.deepcopy(src), []
    old = _by_id((saved or {}).get("branches"))
    for b in out["branches"]:
        s = old.pop(b["id"], None)
        if s:
            _take(b, s, BRANCH_FIELDS)
    left += [LeftOut("شعبه‌ای که دیگر در سایت نیست", str(s.get("name")), ("branches", i)) for i, s in old.items()]
    return out, left


def merge_site(src, saved):
    out = copy.deepcopy(src)
    _take(out, saved or {}, SITE_FIELDS)
    return out, []


MERGERS = {"site": merge_site, "menu": merge_menu, "branches": merge_branches, "packs": merge_packs}
LIST_OF = {"menu": "items", "packs": "packs", "branches": "branches"}


def keep_left_out(name, new, saved):
    """`new` (a full section on the current source) + the values of `saved` that have no place now, so saving another
    field never drops them silently."""
    new = copy.deepcopy(new)
    if name not in LIST_OF or not saved:
        return new
    rows = new[LIST_OF[name]]
    have = _by_id(rows)
    for s in saved.get(LIST_OF[name]) or []:
        if s.get("id") not in have:
            rows.append(copy.deepcopy(s))
        elif name == "menu":
            labels = {v["label"] for v in have[s["id"]]["variants"]}
            have[s["id"]]["variants"] += [copy.deepcopy(v) for v in s.get("variants") or [] if v.get("label") not in labels]
    return new


def without(content, paths):
    """A copy of a saved content without the values at `paths` (LeftOut.path)."""
    out = copy.deepcopy(content)
    for path in paths:
        if path[0] in LIST_OF:
            rows = out[path[0]][LIST_OF[path[0]]]
            if len(path) == 2:
                rows[:] = [r for r in rows if r.get("id") != path[1]]
            else:
                for r in rows:
                    if r.get("id") == path[1]:
                        r["variants"] = [v for v in r["variants"] if v.get("label") != path[2]]
        else:
            (out.get(path[0]) or {}).pop(path[1], None)
    return out
