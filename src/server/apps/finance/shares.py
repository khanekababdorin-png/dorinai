"""T-100 (owner, 1405/10/06 (2026-12-27)) — the share balance of exits. DISPLAY ONLY: no money moves, nothing here is
stored except the owner's settings (weights, openings). THE rules, one function each:

* the groups ............. finance.ShareGroup / ShareSide (data migration finance/0008; weights = owner settings):
                           1 «درین»: A 1, F 2, M 3 over every branch + their goods from central;
                           2 the Shahin branch: O 25 ↔ Dorin (A + F + M exits in Shahin) 75;
                           3 the Fatemi branch: H 15 ↔ Dorin 85.
* what counts ............ `withdrawn(group, side, first, last)`: the partner exits that count everywhere
                           (services.counted_exits: not void, not rejected) — never «خروج مرکزی» — plus the PRICED goods
                           exits (finance.goods). Goods from central count in group 1 only; a branch group counts that
                           branch's exits and that branch's goods. A goods exit without a price is never counted as zero:
                           the group is marked «ناقص» (`unpriced`).
* per share .............. withdrawn ÷ weight. The highest cumulative per-share side is red; every other side sees how much
                           more it may take to be level (highest per-share × its weight − its withdrawn). All level =
                           nobody red.
* months and carry ....... a Jalali month: this month's withdrawals, and the cumulative WITHDRAWN total = the opening
                           amount + every withdrawal from the opening's start date to the end of the month (shown as
                           «برداشت ماه‌های قبل» + «برداشت این ماه» = «جمع برداشت»). An imbalance therefore carries into the
                           next months. T-102 (owner, D-120): the opening is money already TAKEN — it is always ADDED to the
                           withdrawals and never shown as «مانده» (a remaining amount); the only "may still take" figure is
                           «برای برابر شدن». A start date inside the month shown (not its 1st) splits the two lines into
                           «برداشت پیش از <start>» and «برداشت از <start>».
* opening ................ `set_opening` / `undo_opening`, OWNER ONLY, per group: a start date and the TOTAL each side had
                           withdrawn before it (rial, never divided by the share; stored exactly as typed). Until there is
                           one: this month's withdrawals only — no balance, no red.
* preview ................ `preview(group, start_date, amounts)` (T-102): the SAME `view` with an unsaved opening, for the
                           current month — writes nothing.
* exits before the start . `start_gap(group)` (T-102): withdrawals between the 1st of the start month and the day before
                           the start date (read with `withdrawn`). They count only if they are inside the typed amounts; the
                           owner is told, and `start_from_month_first` (a new opening version, same amounts) is offered.
                           Nothing is moved or changed automatically.
* weights ................ `set_weights`, OWNER ONLY (audited).
* who sees ............... `groups_for(user)`: owner and partners all three; the branch person (a branch manager whose
                           exit letter is one side of a branch group, e.g. O at Shahin) only that group, with Dorin as ONE
                           sum; everyone else nothing (404 on the page)."""
from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.core.names import letter_name
from .models import GoodsExit, ShareGroup, ShareOpening, ShareSide, SourceExit

DORIN = "درین"


# ------------------------------------------------------------------ who sees

def groups_for(user):
    if user is None or not user.is_authenticated or not user.is_active:
        return []
    qs = list(ShareGroup.objects.select_related("location").prefetch_related("sides"))
    if user.is_owner or user.is_partner:
        return qs
    if getattr(user, "is_branch_manager", False) and user.location_id and user.exit_letter:
        return [g for g in qs if g.location_id == user.location_id
                and any(s.letters == user.exit_letter for s in g.sides.all())]
    return []


def can_see(user, group) -> bool:
    return any(g.pk == group.pk for g in groups_for(user))


def side_label(side):
    return side.label or (DORIN if side.is_dorin else letter_name(side.letters))


# ------------------------------------------------------------------ what counts

def _cash(group, letters, first, last):
    from .services import counted_exits
    qs = SourceExit.objects.filter(title__in=list(letters), exit_date__lte=last)
    if first is not None:
        qs = qs.filter(exit_date__gte=first)
    if group.location_id:
        qs = qs.filter(location_id=group.location_id)
    qs = counted_exits(qs).exclude(title__in=SourceExit.CENTRAL_EXPENSE_TITLES)
    return qs.aggregate(s=Sum("amount"))["s"] or 0


def _goods(group, letters, first, last):
    from apps.core.models import Location
    qs = GoodsExit.objects.filter(is_void=False, title__in=list(letters), exit_date__lte=last)
    if first is not None:
        qs = qs.filter(exit_date__gte=first)
    qs = qs.filter(location_id=group.location_id) if group.location_id else qs.filter(location__kind=Location.Kind.KITCHEN)
    return qs


def withdrawn(group, side, first, last) -> int:
    """Σ of what `side` took in `group` from `first` (None = no limit) to `last`, both included."""
    if last is None or (first is not None and first > last):
        return 0
    g = _goods(group, side.letters, first, last).filter(value__isnull=False).aggregate(s=Sum("value"))["s"] or 0
    return _cash(group, side.letters, first, last) + g


def unpriced(group, side, first, last) -> int:
    if last is None or (first is not None and first > last):
        return 0
    return _goods(group, side.letters, first, last).filter(value__isnull=True).count()


def current_opening(group):
    return ShareOpening.objects.filter(group=group, superseded_at__isnull=True).first()


# ------------------------------------------------------------------ the monthly view

@dataclass
class SideRow:
    side: ShareSide
    label: str
    weight: int
    month: int                          # this month's withdrawals (from the start date when it falls in the month)
    before: int | None = None           # «برداشت ماه‌های قبل»: opening (already TAKEN) + everything from the start to
                                        # last month — a withdrawal, never a remaining amount (T-102)
    total: int | None = None            # «جمع برداشت»: cumulative withdrawn to the end of this month
    per_share: int | None = None        # total ÷ weight, in whole rial (display)
    need: int | None = None             # how much more to take to be level (0 for the highest)
    red: bool = False
    unpriced: int = 0


@dataclass
class GroupView:
    group: ShareGroup
    first: date
    last: date
    opening: ShareOpening | None
    rows: list = field(default_factory=list)
    balanced: bool = False              # an opening covers this month: balance and red are shown
    level: bool = False
    before_start: bool = False          # the month ends before the opening's start date
    mid_start: date | None = None       # T-102: the start date when it falls inside this month and is not its 1st

    @property
    def unpriced(self):
        return sum(r.unpriced for r in self.rows)


def _month(day):
    jy, jm, _ = jalali.to_jalali(day)
    first = jalali.month_start(day)
    nxt = jalali.month_start(first + timedelta(days=32))
    return first, nxt - timedelta(days=1)


def view(group, day, opening=None) -> GroupView:
    """The month of `day`. `opening` = an UNSAVED ShareOpening for the preview (default: the current one)."""
    first, last = _month(day)
    op = current_opening(group) if opening is None else opening
    sides = list(group.sides.all())
    gv = GroupView(group, first, last, op)
    if op is None or last < op.start_date:
        gv.before_start = op is not None
        for s in sides:
            gv.rows.append(SideRow(s, side_label(s), s.weight, withdrawn(group, s, first, last),
                                   unpriced=unpriced(group, s, first, last)))
        return gv
    start = op.start_date
    m_first = max(first, start)
    gv.mid_start = start if first < start <= last else None
    for s in sides:
        month = withdrawn(group, s, m_first, last)
        before = op.amount_of(s) + (withdrawn(group, s, start, first - timedelta(days=1)) if first > start else 0)
        gv.rows.append(SideRow(s, side_label(s), s.weight, month, before, before + month,
                               unpriced=unpriced(group, s, start, last)))
    gv.balanced = True
    ps = {r.side.pk: Fraction(r.total, r.weight) for r in gv.rows}
    top = max(ps.values()) if ps else Fraction(0)
    gv.level = len(set(ps.values())) <= 1
    for r in gv.rows:
        r.per_share = _rial(ps[r.side.pk])
        r.red = not gv.level and ps[r.side.pk] == top
        r.need = 0 if r.red or gv.level else _rial(top * r.weight - r.total)
    return gv


def _rial(x: Fraction) -> int:
    """Half up to whole rial (display only)."""
    return int((x + Fraction(1, 2)).__floor__()) if x >= 0 else -int((-x + Fraction(1, 2)).__floor__())


def views_for(user, day):
    return [view(g, day) for g in groups_for(user)]


# ------------------------------------------------------------------ T-104 (owner, D-123): who sees which figure

@dataclass
class PublicSide:
    """What everyone EXCEPT the owner sees of one side: the name, this month's withdrawal ÷ the share, and the state.
    No real amount, no earlier months, no total, no cumulative per share, no opening (never put into the page)."""
    label: str
    weight: int
    month_share: int
    need: int | None
    red: bool
    unpriced: int


@dataclass
class PublicView:
    group: ShareGroup
    first: date
    last: date
    balanced: bool
    level: bool
    before_start: bool
    rows: list


def public_view(gv: GroupView) -> PublicView:
    """T-104: the SAME comparison (red and «برای برابر شدن» come from `view`, unchanged) without the real figures."""
    rows = [PublicSide(r.label, r.weight, _rial(Fraction(r.month, r.weight)), r.need, r.red, r.unpriced)
            for r in gv.rows]
    return PublicView(gv.group, gv.first, gv.last, gv.balanced, gv.level, gv.before_start, rows)


@dataclass
class Record:
    day: date
    amount: int | None                  # None = goods «بدون قیمت»
    what: str                           # source name / «کالا: item qty»
    place: str
    by: str
    at: object
    is_goods: bool


def records(group, side, first, last) -> list:
    """OWNER ONLY (the caller checks): every withdrawal and goods exit of `side` in `group` from `first` to `last` —
    exactly the records `withdrawn` counts (+ unpriced goods), newest first."""
    from .services import counted_exits
    if last is None or (first is not None and first > last):
        return []
    qs = SourceExit.objects.filter(title__in=list(side.letters), exit_date__lte=last)
    if first is not None:
        qs = qs.filter(exit_date__gte=first)
    if group.location_id:
        qs = qs.filter(location_id=group.location_id)
    qs = counted_exits(qs).exclude(title__in=SourceExit.CENTRAL_EXPENSE_TITLES)
    out = [Record(x.exit_date, x.amount, x.source.name, x.location.name, x.created_by.label if x.created_by else "",
                  x.created_at, False)
           for x in qs.select_related("source", "location", "created_by")]
    for g in _goods(group, side.letters, first, last).select_related("item", "location", "created_by"):
        out.append(Record(g.exit_date, g.value, f"کالا: {g.item.name} {g.qty_text}", g.place_label,
                          g.created_by.label if g.created_by else "", g.created_at, True))
    out.sort(key=lambda r: (r.day, r.at), reverse=True)
    return out


def preview(group, start_date, amounts: dict) -> GroupView:
    """T-102 (owner only, the caller checks): what «سهم خروج‌ها» will show for the CURRENT month once this opening is
    saved — THE SAME `view` with an unsaved opening ({side pk: total rial, exactly as typed}). Writes nothing."""
    op = ShareOpening(group=group, start_date=start_date, amounts={str(int(k)): int(v) for k, v in amounts.items()})
    return view(group, timezone.localdate(), opening=op)


@dataclass
class StartGap:
    first: date                         # the 1st of the start month
    start: date                         # the start date
    rows: list                          # [(label, rial withdrawn first … start − 1)] per side
    unpriced: int = 0


def start_gap(group, opening=None) -> StartGap | None:
    """T-102: withdrawals of the group between the 1st of the start month and the day before the start date — counted
    only if they are inside the typed opening amounts. None when the start is a 1st or nothing was taken then. Read live
    with `withdrawn` (no second calculation, nothing stored)."""
    op = current_opening(group) if opening is None else opening
    if op is None:
        return None
    first = jalali.month_start(op.start_date)
    if first >= op.start_date:
        return None
    last = op.start_date - timedelta(days=1)
    sides = list(group.sides.all())
    rows = [(side_label(s), withdrawn(group, s, first, last)) for s in sides]
    n = sum(unpriced(group, s, first, last) for s in sides)
    if not any(v for _, v in rows) and not n:
        return None
    return StartGap(first, op.start_date, rows, n)


# ------------------------------------------------------------------ owner settings

def _require_owner(user):
    if not getattr(user, "is_owner", False):
        raise PermissionDenied


@transaction.atomic
def set_weights(request, group, weights: dict):
    """{side pk: positive whole number}. Owner only; audited; an unchanged weight writes nothing."""
    _require_owner(request.user)
    sides = {s.pk: s for s in ShareSide.objects.select_for_update().filter(group=group)}
    before = {side_label(s): s.weight for s in sides.values()}
    changed = False
    for pk, w in weights.items():
        s = sides.get(int(pk))
        if s is None:
            raise BusinessError("این سهم پیدا نشد.")
        try:
            w = int(w)
        except (TypeError, ValueError):
            raise BusinessError("سهم باید عدد صحیح بیشتر از صفر باشد.")
        if w <= 0:
            raise BusinessError("سهم باید عدد صحیح بیشتر از صفر باشد.")
        if w != s.weight:
            s.weight, s.updated_by, s.updated_at = w, request.user, timezone.now()
            s.save(update_fields=["weight", "updated_by", "updated_at"])
            changed = True
    if changed:
        after = {side_label(s): s.weight for s in sides.values()}
        audit.log(request, "share.weights", obj=group, before=before, after=after,
                  summary=f"سهم‌های «{group.name}»: " + "، ".join(f"{k} {v}" for k, v in after.items()))
    return changed


@transaction.atomic
def set_opening(request, group, *, start_date, amounts: dict, note=""):
    """Owner only. A new version; the previous one is kept (superseded) and comes back with «برگشت»."""
    _require_owner(request.user)
    if start_date is None:
        raise BusinessError("تاریخ شروع را انتخاب کنید.")
    sides = {s.pk for s in group.sides.all()}
    clean = {}
    for pk, v in amounts.items():
        if int(pk) not in sides:
            raise BusinessError("این سهم پیدا نشد.")
        if v is None or v < 0:
            raise BusinessError("مبلغ برداشت پیش از شروع نمی‌تواند منفی باشد (صفر = نداشته).")
        clean[str(int(pk))] = int(v)
    missing = sides - {int(k) for k in clean}
    if missing:
        raise BusinessError("مبلغ همه‌ی طرف‌ها را بنویسید (صفر = نداشته).")
    old = ShareOpening.objects.select_for_update().filter(group=group, superseded_at__isnull=True).first()
    if old is not None:
        if old.start_date == start_date and old.amounts == clean and old.note == (note or "").strip()[:300]:
            return old
        old.superseded_at, old.superseded_by = timezone.now(), request.user
        old.save(update_fields=["superseded_at", "superseded_by"])
    op = ShareOpening.objects.create(group=group, start_date=start_date, amounts=clean, note=(note or "").strip()[:300],
                                     previous=old, created_by=request.user)
    audit.log(request, "share.opening", obj=op, before=old.snapshot() if old else None, after=op.snapshot(),
              summary=f"شروع سهم خروج‌ها «{group.name}» از {jalali.format_input(start_date)}")
    return op


@transaction.atomic
def start_from_month_first(request, group):
    """T-102 (owner only): the SAME amounts with the 1st of the start month as the start date — a new version through
    set_opening (logged; «برگشت» brings the previous one back). Only on the owner's tap, never automatically."""
    _require_owner(request.user)
    op = ShareOpening.objects.select_for_update().filter(group=group, superseded_at__isnull=True).first()
    if op is None:
        raise BusinessError("شروعی ثبت نشده است.")
    first = jalali.month_start(op.start_date)
    if first == op.start_date:
        raise BusinessError("تاریخ شروع همین حالا اول ماه است.")
    return set_opening(request, group, start_date=first, amounts={int(k): v for k, v in op.amounts.items()},
                       note=op.note)


@transaction.atomic
def undo_opening(request, group):
    """Owner only. The current opening ends; the one before it is written again (or none is left)."""
    _require_owner(request.user)
    cur = ShareOpening.objects.select_for_update().filter(group=group, superseded_at__isnull=True).first()
    if cur is None:
        raise BusinessError("شروعی برای برگرداندن نیست.")
    cur.superseded_at, cur.superseded_by = timezone.now(), request.user
    cur.save(update_fields=["superseded_at", "superseded_by"])
    prev = cur.previous
    new = None
    if prev is not None:
        new = ShareOpening.objects.create(group=group, start_date=prev.start_date, amounts=prev.amounts, note=prev.note,
                                          previous=prev.previous, is_undo=True, created_by=request.user)
    audit.log(request, "share.opening.undo", obj=new or cur, before=cur.snapshot(),
              after=new.snapshot() if new else None,
              summary=f"برگشت شروع سهم خروج‌ها «{group.name}»" + (
                  f" به {jalali.format_input(new.start_date)}" if new else " — بدون شروع"))
    return new
