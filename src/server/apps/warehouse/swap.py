"""T-095 (owner) part D — interchangeable items. OWNER ONLY (every writer refuses anyone else; the page is an owner page,
404 for everyone else). Rules, one function each:

* `save_group` .......... create / change a group: name, members (an item in at most one group), usual shares, on / off.
* `link_back_waste` ..... the ONE group «پشت‌چرخی» lowers (or none). A later link counts back: every record is read again.
* `split_nights` ........ the night use of the members: the group TOTAL is the dish analysis; the split between the items
                          is the owner's usual share (an estimate). Shares missing or not adding to 100 = the analysis
                          per item (nothing changes). Read by warehouse.use — staff see items only, never the group.
* `group_report` ........ after a count of a place: the group total's difference (shortage / surplus on the TOTAL, never
                          per item), the «پشت‌چرخی» kg inside it, and the real average share of each item since the base
                          against the usual one (`far` when it moved more than FAR points).
* `save_back_waste` ..... a branch manager's «پشت‌چرخی»: kg only, on the day. Void with a reason (owner restore).
Nothing here changes money or a stored count."""
from dataclasses import dataclass, field
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit
from .models import Item
from .models_swap import BackWaste, SwapGroup, SwapMember

FAR = Decimal("10")          # percentage points: the real share is «far» from the usual one beyond this
HUNDRED = Decimal(100)
Q3 = Decimal("0.001")


def _owner(user):
    if not getattr(user, "is_owner", False):
        raise PermissionDenied


def groups(active_only=False):
    from django.db.models import Prefetch
    qs = SwapGroup.objects.prefetch_related(Prefetch("members", queryset=SwapMember.objects.filter(active=True)
                                                     .select_related("item")))
    return list(qs.filter(is_active=True) if active_only else qs)


@transaction.atomic
def save_group(request, group=None, *, name, members, is_active=True) -> SwapGroup:
    """`members` = [(item, share percent or None)]. At least two items; an item already in another group is refused."""
    _owner(request.user)
    name = " ".join((name or "").split())[:100]
    if not name:
        raise BusinessError("نام گروه را بنویسید.")
    members = [(i, s) for i, s in members if i is not None]
    if len({i.pk for i, _ in members}) != len(members):
        raise BusinessError("یک کالا دو بار آمده است.")
    if len(members) < 2:
        raise BusinessError("گروه جایگزین دست‌کم دو کالا دارد.")
    units = {i.unit for i, _ in members}
    if len(units) > 1:
        raise BusinessError("کالاهای یک گروه باید یک واحد داشته باشند (همه کیلویی یا همه عددی).")
    for i, s in members:
        if s is not None and not (0 <= s <= 100):
            raise BusinessError(f"سهم «{i.name}» باید بین ۰ و ۱۰۰ باشد.")
        mine = SwapMember.objects.filter(item=i, active=True).select_related("group")
        other = mine.exclude(group=group).first() if group else mine.first()
        if other is not None:
            raise BusinessError(f"«{i.name}» در گروه «{other.group.name}» است؛ هر کالا فقط در یک گروه.")
    before = None
    if group is None:
        group = SwapGroup.objects.create(name=name, is_active=bool(is_active), created_by=request.user)
    else:
        group = SwapGroup.objects.select_for_update().get(pk=group.pk)
        before = group.snapshot()
        group.name, group.is_active = name, bool(is_active)
        group.save(update_fields=["name", "is_active"])
        # finance review: a member taken out is switched off, never deleted (before / after in the audit log)
        SwapMember.objects.filter(group=group, active=True).exclude(item__in=[i for i, _ in members]).update(active=False)
    for i, s in members:
        SwapMember.objects.update_or_create(item=i, defaults={"group": group, "share": s, "active": True})
    audit.log(request, "warehouse.swap", obj=group, before=before, after=group.snapshot(),
              summary=f"گروه جایگزین «{group.name}»")
    return group


@transaction.atomic
def link_back_waste(request, group) -> None:
    """`group` None = no group (stored, lowers nothing)."""
    _owner(request.user)
    old = SwapGroup.objects.select_for_update().filter(takes_back_waste=True).first()
    if old is not None and (group is None or old.pk != group.pk):
        old.takes_back_waste = False
        old.save(update_fields=["takes_back_waste"])
    if group is not None and not group.takes_back_waste:
        group = SwapGroup.objects.select_for_update().get(pk=group.pk)
        group.takes_back_waste = True
        group.save(update_fields=["takes_back_waste"])
    audit.log(request, "warehouse.swap.back_waste", obj=group, before={"group": old.pk if old else None},
              after={"group": group.pk if group else None}, summary="پیوند «پشت‌چرخی»")


def back_waste_group():
    return next((g for g in groups(active_only=True) if g.takes_back_waste), None)


# ------------------------------------------------------------------ the split of the use (read by warehouse.use)

def shares():
    """{item id: (group id, share fraction)} of the active groups whose shares are complete (every member has a share
    and they add up to 100). Any other group = None: the analysis per item is used unchanged."""
    out = {}
    for g in groups(active_only=True):
        ms = [m for m in g.members.all() if m.active]
        if not ms or any(m.share is None for m in ms) or sum(m.share for m in ms) != HUNDRED:
            continue
        for m in ms:
            out[m.item_id] = (g.pk, Decimal(m.share) / HUNDRED)
    return out


def split_nights(per, sh):
    """{(item id, day): [amount, soft]} → the same TOTAL per group and night, split by the usual shares (`sh` =
    shares()). A soft member makes every member of its group soft that night. Items outside a complete group stay."""
    from collections import defaultdict
    totals, soft_g, days = defaultdict(Decimal), set(), set()
    out = defaultdict(lambda: [Decimal(0), False])
    for (iid, day), (amount, soft) in per.items():
        if iid in sh:
            gid = sh[iid][0]
            totals[(gid, day)] += amount
            days.add((gid, day))
            if soft:
                soft_g.add((gid, day))
        else:
            out[(iid, day)] = [amount, soft]
    for iid, (gid, frac) in sh.items():
        for g2, day in days:
            if g2 == gid:
                out[(iid, day)] = [totals[(gid, day)] * frac, (gid, day) in soft_g]
    return out


# ------------------------------------------------------------------ the owner's report after a count

@dataclass
class MemberLine:
    item: Item
    usual: Decimal | None
    real: Decimal | None = None
    far: bool = False


@dataclass
class GroupReport:
    group: SwapGroup
    day: object = None
    diff: Decimal | None = None             # counted total − computed total (− «پشت‌چرخی» when linked); None = «ناقص»
    back_kg: Decimal = Decimal(0)
    lines: list = field(default_factory=list)

    @property
    def any_far(self):
        return any(l.far for l in self.lines)


def back_kg(place, first, last):
    """«پشت‌چرخی» kg of a place in (first, last]."""
    from django.db.models import Sum
    v = (BackWaste.objects.filter(location=place, is_void=False, day__gt=first, day__lte=last)
         .aggregate(s=Sum("kg"))["s"])
    return v or Decimal(0)


def group_report(place, group, day=None, reader=None) -> GroupReport | None:
    """The latest day ≤ `day` on which EVERY member was counted at this place; None = no such count yet. `reader` (T-109):
    a stock.Reader of the members of every group of the page (`reports`), its day is used."""
    from . import stock
    members = [m for m in group.members.all() if m.active]
    items = [m.item for m in members]
    reader = reader or stock.Reader(items, day)
    day, loaded = reader.day, reader.load(place)
    data = {i.pk: loaded[i.pk] for i in items}
    common = None
    for s in data.values():
        days = {d for d in s.counts if d <= day}
        common = days if common is None else common & days
    if not common:
        return None
    cday = max(common)
    rep = GroupReport(group, cday)
    counted, computed, uses, ok = Decimal(0), Decimal(0), {}, True
    bases = set()
    for it in items:
        s = data[it.pk]
        c = s.counts[cday]
        exp = s.expected(cday)
        if not exp.known or s.in_old_records(cday) or stock.open_fields(c) or s.sales_open(exp, cday):
            ok = False
            continue
        bases.add(exp.base_day)
        real = stock.qty_of(c).total
        counted += real
        computed += exp.total
        use = sum((m.loose for m in s.moves if m.kind == "use" and exp.base_day < m.day <= cday and m.known),
                  Decimal(0))
        uses[it.pk] = exp.total + use - real           # what really left this item (estimate split included)
    if bases and SwapGroup.objects.filter(pk=group.pk, takes_back_waste=True).exists():
        rep.back_kg = back_kg(place, min(bases), cday)
    if ok and len(bases) == 1:
        rep.diff = (counted - (computed - rep.back_kg)).quantize(Q3)
    total_use = sum((u for u in uses.values() if u > 0), Decimal(0))
    for m in members:
        line = MemberLine(m.item, m.share)
        u = uses.get(m.item_id)
        if total_use > 0 and u is not None:
            line.real = (max(u, Decimal(0)) * HUNDRED / total_use).quantize(Decimal("0.1"))
            line.far = m.share is not None and abs(line.real - m.share) > FAR
        rep.lines.append(line)
    return rep


def reports(gs, places) -> dict:
    """T-109: {(group id, place id): GroupReport or None} — every place read once for all the groups."""
    from . import stock
    reader = stock.Reader({m.item_id: m.item for g in gs for m in g.members.all() if m.active}.values())
    return {(g.pk, p.pk): group_report(p, g, reader=reader) for g in gs for p in places}


def far_count():
    """How many (group, place) reports have an item far from its usual share — the owner's hub mark."""
    from . import access, parts
    gs = groups(active_only=True)
    if not gs:
        return 0
    places = [p for p in access.all_places() if access.is_central(p) or parts.place_on(p)]
    return sum(1 for r in reports(gs, places).values() if r is not None and r.any_far)


# ------------------------------------------------------------------ «پشت‌چرخی» (branch manager)

def _may_enter(user, place):
    from . import access
    return access.can_enter(user, "waste", place)


@transaction.atomic
def save_back_waste(request, place, *, day, kg, client_token=None) -> BackWaste:
    from . import access
    if access.is_central(place):
        raise BusinessError("پشت‌چرخی فقط در شعبه ثبت می‌شود.")
    if not _may_enter(request.user, place):
        raise PermissionDenied
    if kg is None or kg <= 0:
        raise BusinessError("کیلو را بنویسید (بیشتر از صفر).")
    if day > timezone.localdate():
        raise BusinessError("تاریخ آینده پذیرفته نیست.")
    if client_token and BackWaste.objects.filter(client_token=client_token).exists():
        return BackWaste.objects.get(client_token=client_token)       # a double tap saves once
    w = BackWaste.objects.create(location=place, day=day, kg=kg, created_by=request.user, client_token=client_token)
    audit.log(request, "warehouse.back_waste", obj=w, location=place, after=w.snapshot(), summary="پشت‌چرخی")
    return w


@transaction.atomic
def void_back_waste(request, w, reason) -> None:
    if not (getattr(request.user, "is_owner", False) or (_may_enter(request.user, w.location)
                                                         and w.created_by_id == request.user.pk)):
        raise PermissionDenied
    reason = (reason or "").strip()[:300]
    if not reason:
        raise BusinessError("علت حذف را بنویسید.")
    w = BackWaste.objects.select_for_update().get(pk=w.pk)
    if w.is_void:
        return
    before = w.snapshot()
    w.is_void, w.voided_by, w.voided_at, w.void_reason = True, request.user, timezone.now(), reason
    w.save(update_fields=["is_void", "voided_by", "voided_at", "void_reason"])
    audit.log(request, "warehouse.back_waste.void", obj=w, location=w.location, before=before, after=w.snapshot(),
              summary="پشت‌چرخی حذف شد")


@transaction.atomic
def restore_back_waste(request, w) -> None:
    _owner(request.user)
    w = BackWaste.objects.select_for_update().get(pk=w.pk)
    if not w.is_void:
        return
    before = w.snapshot()
    w.is_void, w.voided_by, w.voided_at, w.void_reason = False, None, None, ""
    w.save(update_fields=["is_void", "voided_by", "voided_at", "void_reason"])
    audit.log(request, "warehouse.back_waste.restore", obj=w, location=w.location, before=before, after=w.snapshot(),
              summary="پشت‌چرخی برگشت")
