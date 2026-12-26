"""T-093g (owner) — the warehouse groups. THE writing rules of a group (owner only), the count reminder of a group, and
the group a person last chose on the warehouse pages (remembered between pages).

* create / rename / order / switch off / count method / count rhythm: `save_group` (owner only, audited).
* «سردخانه» and «افزودنی‌ها» (ItemGroup.SYSTEM) keep all their rules: renamed yes, switched off or deleted never.
* Delete: only an EMPTY group that is not a system group (`delete_group`). A group with any item — active or not, with
  or without records — is never deleted (the database refuses it too: Item.group is PROTECT).
* Count method: «فقط تعداد» / «فقط وزن» fix the unit of the group's items (pieces / kg). A change is refused when an item
  of the group has the other unit (its old amounts would be read in another unit). Old counts keep the method they were
  typed with (StockCount.method), so a change applies to later counts only.
* Count rhythm: weekly (reminder after 7 days) or the end of every Jalali month (reminder when the last month end has
  passed without a count on or after it). A neutral reminder only.
No group is created by code: the owner adds his own groups.
"""
import datetime

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit, jalali
from .models import Item, ItemGroup

COOKIE = "wh_g"                  # the chosen group (a group code; nothing else is kept in it)
REMIND_DAYS = 7


def _require_owner(user):
    if not getattr(user, "is_owner", False):
        raise PermissionDenied


def all_groups():
    return list(ItemGroup.objects.order_by("sort_order", "id"))


def by_code(code):
    return ItemGroup.objects.filter(code=code).first() if code else None


def stock_groups(active_only=True):
    """T-095 part C (owner): the groups that are STOCKED and COUNTED — every group, the additives included (each with its
    own count rhythm), at central and at the branches. Selling to a branch still uses goods_groups (no additive)."""
    qs = ItemGroup.objects.all()
    if active_only:
        qs = qs.filter(is_active=True)
    # the additives group is shown only once it has an active item (no empty choice before the owner defines one)
    return [g for g in qs.order_by("sort_order", "id")
            if not g.is_additive or Item.objects.filter(group=g, is_active=True).exists()]


def goods_groups(active_only=True):
    """The groups that are sold, stocked and counted (every group but the additives)."""
    qs = ItemGroup.objects.exclude(code=ItemGroup.ADDITIVE)
    if active_only:
        qs = qs.filter(is_active=True)
    return list(qs.order_by("sort_order", "id"))


def _next_code():
    n = ItemGroup.objects.count() + 1
    while ItemGroup.objects.filter(code=f"g{n}").exists():
        n += 1
    return f"g{n}"


def _clean_name(name, group=None):
    name = " ".join((name or "").split())[:60]
    if not name:
        raise BusinessError("نام گروه را بنویسید.")
    others = ItemGroup.objects.exclude(pk=group.pk) if group is not None else ItemGroup.objects.all()
    if any(g.name.replace("‌", " ") == name.replace("‌", " ") for g in others):
        raise BusinessError(f"گروهی به نام «{name}» هست؛ نام دیگری بنویسید.")
    return name


def _check_method(group, method):
    """A method with a fixed unit is refused while the group has an item of the other unit."""
    unit = {ItemGroup.Method.NUMBER: Item.Unit.PIECE, ItemGroup.Method.WEIGHT: Item.Unit.KG}.get(method)
    if unit is None or group is None or group.pk is None:
        return
    other = list(Item.objects.filter(group=group).exclude(unit=unit).values_list("name", flat=True)[:5])
    if other:
        word = "عددی" if unit == Item.Unit.KG else "کیلویی"
        raise BusinessError(f"این گروه کالای {word} دارد ({'، '.join(other)})؛ روش «{ItemGroup.Method(method).label}» "
                            f"با آن جور نیست. اول آن کالا را به گروه دیگری ببرید یا روش دیگری انتخاب کنید.")


@transaction.atomic
def save_group(request, group=None, *, name, sort_order=None, is_active=True, count_method=None, count_rhythm=None):
    """Owner: create (group=None) or change a group. Returns the group."""
    _require_owner(request.user)
    if group is not None:
        group = ItemGroup.objects.select_for_update().get(pk=group.pk)
    name = _clean_name(name, group)
    count_method = count_method or (group.count_method if group else ItemGroup.Method.PACKS)
    count_rhythm = count_rhythm or (group.count_rhythm if group else ItemGroup.Rhythm.WEEKLY)
    if count_method not in ItemGroup.Method.values:
        raise BusinessError("روش شمارش را انتخاب کنید.")
    if count_rhythm not in ItemGroup.Rhythm.values:
        raise BusinessError("زمان شمارش را انتخاب کنید.")
    if group is not None and group.is_system and not is_active:
        raise BusinessError(f"گروه «{group.name}» خاموش نمی‌شود؛ فقط نامش عوض می‌شود.")
    _check_method(group, count_method)
    if sort_order is None:
        sort_order = group.sort_order if group is not None else (
            (ItemGroup.objects.order_by("-sort_order").values_list("sort_order", flat=True).first() or 0) + 10)
    if group is None:
        group = ItemGroup.objects.create(code=_next_code(), name=name, sort_order=max(0, int(sort_order)),
                                         is_active=bool(is_active), count_method=count_method,
                                         count_rhythm=count_rhythm, created_by=request.user)
        audit.log(request, "warehouse.group.create", obj=group, after=group.snapshot(), summary=f"گروه تازه: «{group.name}»")
        return group
    before = group.snapshot()
    group.name, group.sort_order, group.is_active = name, max(0, int(sort_order)), bool(is_active)
    group.count_method, group.count_rhythm = count_method, count_rhythm
    if group.snapshot() == before:
        return group
    group.updated_by, group.updated_at = request.user, timezone.now()
    group.save()
    bits = []
    if before["name"] != group.name:
        bits.append(f"نام از «{before['name']}» به «{group.name}»")
    if before["is_active"] != group.is_active:
        bits.append("روشن شد" if group.is_active else "خاموش شد")
    if before["count_method"] != group.count_method:
        bits.append(f"روش شمارش: {group.get_count_method_display()} (از شمارش بعدی)")
    if before["count_rhythm"] != group.count_rhythm:
        bits.append(f"زمان شمارش: {group.get_count_rhythm_display()}")
    if before["sort_order"] != group.sort_order:
        bits.append("ترتیب عوض شد")
    audit.log(request, "warehouse.group.update", obj=group, before=before, after=group.snapshot(),
              summary=f"گروه «{group.name}»: " + "، ".join(bits))
    return group


@transaction.atomic
def delete_group(request, group):
    """Owner: an EMPTY group that is not «سردخانه» / «افزودنی‌ها» is deleted (nothing else ever pointed at it)."""
    _require_owner(request.user)
    group = ItemGroup.objects.select_for_update().get(pk=group.pk)
    if group.is_system:
        raise BusinessError(f"گروه «{group.name}» حذف نمی‌شود.")
    if Item.objects.filter(group=group).exists():
        raise BusinessError(f"گروه «{group.name}» کالا دارد و حذف نمی‌شود؛ می‌توانید خاموشش کنید.")
    before = group.snapshot()
    audit.log(request, "warehouse.group.delete", obj=group, before=before, after=None,
              summary=f"گروه خالی «{group.name}» حذف شد")
    group.delete()


# ------------------------------------------------------------------ count reminder

def last_month_end(today):
    """The last day (Gregorian) of the Jalali month before the one that contains `today`."""
    return jalali.month_start(today) - datetime.timedelta(days=1)


def last_count_day(place, group, day=None):
    from .models import StockCount
    return (StockCount.objects.filter(location=place, is_void=False, item__group=group,
                                      day__lte=day or timezone.localdate())
            .order_by("-day").values_list("day", flat=True).first())


def reminder(place, group, today=None):
    """{"day", "days", "late", "rhythm", "due"} — neutral only. Weekly: the last count is older than 7 days. Month end:
    the end of the last Jalali month has passed without a count on or after it."""
    today = today or timezone.localdate()
    d = last_count_day(place, group, today)
    n = (today - d).days if d else None
    if group.count_rhythm == ItemGroup.Rhythm.MONTH_END:
        due = last_month_end(today)
        late = d is not None and d < due
        return {"day": d, "days": n, "late": late, "rhythm": group.count_rhythm, "due": due,
                "text": f"پایان ماه {jalali.format_date(due)} شمرده نشده؛ وقت شمارش است" if late else ""}
    late = n is not None and n > REMIND_DAYS
    return {"day": d, "days": n, "late": late, "rhythm": group.count_rhythm, "due": None,
            "text": f"{jalali.to_fa_digits(n)} روز گذشته؛ وقت شمارش است" if late else ""}


# ------------------------------------------------------------------ the chosen group (remembered between pages)

def choose(request, usable):
    """(chosen group or None, list of usable groups). `?g=<code>` wins, then the remembered choice (cookie). With one
    usable group it is always chosen (no choice is shown). A remembered group that is not usable here is ignored."""
    usable = list(usable)
    if len(usable) == 1:
        return usable[0], usable
    codes = {g.code: g for g in usable}
    asked = (request.GET.get("g") or "").strip()
    if asked in codes:
        return codes[asked], usable
    kept = (request.COOKIES.get(COOKIE) or "").strip()
    return codes.get(kept), usable


def remember(response, group, request=None):
    """Keeps the chosen group for the next warehouse page (a group code only)."""
    if group is not None and (request is None or request.COOKIES.get(COOKIE) != group.code):
        response.set_cookie(COOKIE, group.code, max_age=365 * 24 * 3600, samesite="Lax", httponly=False)
    return response


def bar(request, usable, chosen, *, mode="link"):
    """What the group buttons (templates/warehouse/_groups.html) need. `mode`: link = each button opens the page for
    that group; filter = the buttons only filter the item lists of a form (nothing typed is lost)."""
    usable = list(usable)
    return {"groups": usable, "chosen": chosen, "show": len(usable) > 1, "mode": mode}
