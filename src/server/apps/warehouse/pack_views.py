"""T-110 part F (owner only): the page «کیسه و ظرف هر فاکتور». Rules: warehouse.packs."""
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import jalali, prewarn
from . import packs as svc, prechecks
from .dishes import Book, FROM_START, TODAY, best_names
from .models import Item
from .models_packs import PackRow

FIELDS = {svc.BAG: ("item", "qty"), svc.BOX: ("first", "last", "item", "qty"), svc.DISH: ("code", "qty")}
SPARE = {svc.BAG: 2, svc.BOX: 5, svc.DISH: 3}
MODES = ((TODAY, "از امروز به بعد"), (FROM_START, "از اول"))
TEXT = {
    svc.BAG: ("کیسهٔ هر فاکتور", "هر فاکتور فروش چه کیسه‌ای و چند تا می‌برد."),
    svc.BOX: ("ظرف بر اساس تعداد سیخ", "پله‌ها از ۱ و پشت سر هم. بالاتر از پلهٔ آخر، پله‌ها تکرار می‌شوند."),
    svc.DISH: ("سیخ هر کباب فله", "هر غذا چند سیخ حساب می‌شود. پیشنهاد ۱ است؛ تا ذخیره نکنید حساب نمی‌شود."),
}


def _number(raw, whole=False):
    text = jalali.to_ascii_digits(str(raw or "")).strip().replace("٫", ".").replace("/", ".")
    if not text:
        return None
    try:
        n = Decimal(text)
    except InvalidOperation:
        raise BusinessError("عدد را درست بنویسید.")
    if not n.is_finite() or n < 0 or n >= 1_000_000 or n != round(n, 0 if whole else 3):
        raise BusinessError("عدد را درست بنویسید.")
    return int(n) if whole else n


def _posted(data, part):
    """(typed rows as text, PackRow objects); a row with nothing typed is left out. A suggested dish without a number too."""
    lists = [data.getlist(f) for f in FIELDS[part]]
    typed = [dict(zip(FIELDS[part], values)) for values in zip(*lists)]
    typed = [t for t in typed if any(str(v).strip() for v in t.values())]
    return typed


def _rows(part, typed):
    items = {str(i.pk): i for i in Item.objects.filter(pk__in=[t["item"] for t in typed if t.get("item", "").isascii() and t.get("item", "").isdigit()])}
    return [PackRow(item=items.get(t.get("item", "")), first=_number(t.get("first"), True), last=_number(t.get("last"), True),
                    code=jalali.to_ascii_digits(t.get("code", "")).strip()[:40], qty=_number(t.get("qty"))) for t in typed
            if part != svc.DISH or str(t.get("qty", "")).strip()]


def packs(request, ctx):
    part, error, typed, mode = request.POST.get("part"), "", None, TODAY
    if request.method == "POST" and part in FIELDS:
        typed, mode = _posted(request.POST, part), request.POST.get("mode", "")
        try:
            rows = _rows(part, typed)
            if part == svc.DISH and any(not r.code for r in rows):
                raise BusinessError("کد غذا را بنویسید.")
            with transaction.atomic():
                v = svc.save(request, part, rows, mode)
                prewarn.saved(request, v, prechecks.pack_rows(rows))
        except BusinessError as e:
            error = str(e)
        else:
            messages.success(request, f"«{TEXT[part][0]}» ذخیره شد.")
            return redirect(reverse("warehouse:packs") + f"#pack-{part}")
    names, boxes = best_names(), []
    rules = svc.Rules()
    today = timezone.localdate()
    for p in FIELDS:
        live = rules.on(p, today)
        rows = typed if error and p == part else [
            {"item": str(r.item_id or ""), "first": r.first, "last": r.last, "code": r.code, "qty": f"{r.qty.normalize():f}"} for r in live]
        if not rows and p == svc.DISH:
            rows = [{"code": c, "qty": "1"} for c in svc.SUGGESTED]
        rows = [{**r, "name": names.get(r.get("code", ""), "")} for r in rows] + [{} for _ in range(2 if live else SPARE[p])]
        boxes.append({"part": p, "title": TEXT[p][0], "hint": TEXT[p][1], "rows": rows, "filled": bool(live),
                      "error": error if p == part else "", "mode": mode if p == part else TODAY,
                      "versions": [{"from": v.effective_from, "by": v.created_by, "at": v.created_at} for v in rules.parts[p]]})
    items = Item.objects.filter(is_active=True).select_related("group").order_by("group__sort_order", "sort_order", "id")
    groups = {}
    for i in items:
        groups.setdefault(i.group, []).append({"id": str(i.pk), "name": i.name, "unit": "عدد" if i.is_piece else "گرم"})
    order = sorted(groups.items(), key=lambda g: g[0].code != "packaging")
    own = [f"{names.get(c) or c} (کد {jalali.to_fa_digits(c)})" for c in svc.skipped(Book(), rules, today)]
    return render(request, "warehouse/packs.html", {**ctx, "own": own, "boxes": boxes, "groups": order, "modes": MODES, "back": reverse("warehouse:home")})
