"""T-087 (owner, D-102): «خرج‌های نیاز به بررسی» — the few unusual expenses of the week, for the owner and the partners.

ALL the rules live in this one module, with ONE entry point (`week_flags`), so a later AI review can replace them
without touching the page. READ ONLY: nothing here changes, approves or hides an expense in any total. No AI.

- At most MAX_PER_WEEK items per Jalali week (Saturday–Friday) for ALL branches together — only the strongest; fewer is
  fine and the list is never filled up. An item hidden with «دیدم» still uses its place (the week stays at most 5).
- An expense belongs to the week of its LAST event: max(date of the expense, day it was recorded, day it was changed).
- Never: salary / staff payments (مساعده، تسویه حقوق، …), a «پرداخت به مرکزی» expense (a settlement, D-006), partner
  exits (another model), voided expenses, central-office expenses (branches only).
- Too little history → the history rules stay quiet (MIN_HISTORY).

Rules (each gives a strength; an expense's strength = its strongest rule + a little for each extra rule):
  1. usual     far above the usual (median) of the same kind (category) in the same branch, and above its largest
  2. others    far above the other branches for the same kind, and above their largest (only when the branch's own
               history does not make it usual)
  3. duplicate same branch, dates at most 1 day apart, same amount, similar description — unless that is routine there
  4. no_desc   a large amount whose description says nothing (empty, a number, «خرید», «متفرقه», …)
  5. late      recorded or changed long after its date (not by the owner)
Order: strongest first, EXCEPT an item whose only reason is «late» — always after the others (T-083, owner 1405/10/03).
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from difflib import SequenceMatcher
from statistics import median

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.core import jalali
from apps.core.money import format_amount
from apps.core.suggest import normalize

MAX_PER_WEEK = 5
HISTORY_DAYS = 90            # the baseline: the 90 days before the week
MIN_HISTORY = 6              # fewer earlier expenses of a kind in a branch → no «usual» for it
MIN_BRANCH_HISTORY = 30      # fewer earlier expenses in a branch → no «large» for it
FLOOR = 3_000_000            # rial (300,000 toman): below this nothing is shown
FAR = 3.0                    # «far above» = at least 3 × the usual …
ABOVE_MAX = 1.5              # … AND 1.5 × the largest of the 90 days (a kind that varies a lot, e.g. repairs, stays quiet)
OWN_USUAL = 1.5              # rule 2 stays quiet when the branch's own history already holds such amounts
DUP_DAYS = 1
DUP_SIMILAR = 0.8            # description similarity (0..1) for a duplicate
ROUTINE = 3                  # same amount + similar description ≥ 3 times in the 30 days before = routine, not duplicate
LARGE_FLOOR = 20_000_000     # rial: «large» is at least this …
LARGE_FACTOR = 3.0           # … and at least 3 × the branch's usual expense
LATE_DAYS = 10
GENERIC = {"خرید", "هزینه", "متفرقه", "پرداخت", "سایر", "خرج", "بابت", "موارد"}     # a description that says nothing
SALARY_WORDS = ("حقوق", "مساعده", "دستمزد", "پاداش", "اضافه کار", "تسویه")


@dataclass
class Flag:
    expense_id: int
    location_id: int
    expense_date: date
    amount: int
    score: float
    reason: str               # one sentence, simple Persian
    rule: str
    expense: object = None    # filled for the shown items only (description, card, who recorded)
    late_only: bool = False   # T-083: the only reason is rule 5 «late» → ranked last


def week_of(day: date) -> tuple[date, date]:
    """The Jalali week (Saturday … Friday) that contains `day`."""
    start = day - timedelta(days=(day.weekday() - 5) % 7)          # Python: Saturday = 5
    return start, start + timedelta(days=6)


def _rial(n) -> str:
    return f"{format_amount(round(n))} ریال"


def _is_salary(r) -> bool:
    if r["employee_id"] or r["employee_kind"]:
        return True
    text = normalize(f"{r['category']} {r['description']}")
    return any(w in text for w in SALARY_WORDS)


def _similar(a: str, b: str) -> bool:
    return a == b or (a and b and SequenceMatcher(None, a, b).ratio() >= DUP_SIMILAR)


def _weak_description(r) -> bool:
    d = normalize(r["description"]).strip(" .-_/،")
    return len(d) < 3 or d.replace(" ", "").isdigit() or d in GENERIC


def _last_event(r) -> date:
    days = [r["expense_date"], timezone.localdate(r["created_at"])]
    if r["updated_at"]:
        days.append(timezone.localdate(r["updated_at"]))
    return max(days)


def candidates_and_history(locations, start: date, end: date):
    """Two reads: the week's candidates and the 90-day baseline before the week (plain values, no objects). T-109: the
    baseline only with the columns the rules use, without the staff payments the database can tell already."""
    from apps.central.models import CentralPayment
    from .models import Expense
    base = ("id", "location_id", "expense_date", "amount", "description", "category", "employee_id", "employee_kind")
    live = (Expense.objects.filter(is_void=False, location__in=locations, location__kind="branch")
            .annotate(to_central=Exists(CentralPayment.objects.filter(expense_id=OuterRef("pk")))))
    tz = timezone.get_current_timezone()
    start_dt = datetime.combine(start, time.min, tz)
    end_dt = datetime.combine(end + timedelta(days=1), time.min, tz)
    week = list(live.filter(Q(expense_date__range=(start, end)) | Q(created_at__gte=start_dt, created_at__lt=end_dt)
                            | Q(updated_at__gte=start_dt, updated_at__lt=end_dt))
                .values(*base, "to_central", "created_at", "updated_at", "created_by__role", "updated_by__role"))
    week = [r for r in week if start <= _last_event(r) <= end]
    in_week = {r["id"] for r in week}
    history = [r for r in live.filter(expense_date__gte=start - timedelta(days=HISTORY_DAYS), expense_date__lt=start,
                                      to_central=False, employee_id__isnull=True).values(*base) if r["id"] not in in_week]
    return ([r for r in week if not r["to_central"] and not _is_salary(r)],
            [r for r in history if not _is_salary(r)])


def score_expenses(week: list, history: list) -> list[Flag]:
    """The five rules on plain rows. Pure function (no database) — easy to test and to replace."""
    by_kind, by_branch = {}, {}
    for r in history:
        cat = normalize(r["category"])
        if cat:
            by_kind.setdefault((r["location_id"], cat), []).append(r["amount"])
        by_branch.setdefault(r["location_id"], []).append(r["amount"])
    usual = {k: (median(v), max(v)) for k, v in by_kind.items() if len(v) >= MIN_HISTORY}
    branch_usual = {k: median(v) for k, v in by_branch.items() if len(v) >= MIN_BRANCH_HISTORY}
    everything = history + week
    near = {}
    for r in everything:
        near.setdefault((r["location_id"], r["amount"]), []).append(r)

    flags = []
    for r in week:
        amount, loc, cat = r["amount"], r["location_id"], normalize(r["category"])
        if amount < FLOOR:
            continue
        hits = []                                       # (strength, rule, sentence)
        kind = r["category"] or "این نوع خرج"
        own, own_max = usual.get((loc, cat), (None, None)) if cat else (None, None)
        if own and amount >= FAR * own and amount >= ABOVE_MAX * own_max:
            hits.append((2.0 * amount / (FAR * own), "usual",
                         f"حدود {jalali.to_fa_digits(round(amount / own))} برابر معمول «{kind}» در همین شعبه است "
                         f"(معمول: {_rial(own)})."))
        if cat and not (own and (amount <= OWN_USUAL * own or amount < ABOVE_MAX * own_max)):
            others = [a for (l, c), v in by_kind.items() if c == cat and l != loc and len(v) >= MIN_HISTORY for a in v]
            if others:
                m = median(others)
                if amount >= FAR * m and amount >= ABOVE_MAX * max(others):
                    hits.append((1.8 * amount / (FAR * m), "others",
                                 f"خیلی بیشتر از همین نوع خرج («{kind}») در شعبه‌های دیگر است (معمول آنجا: {_rial(m)})."))
        key = normalize(r["description"])
        for o in near.get((loc, amount), []):
            if o["id"] == r["id"] or abs((o["expense_date"] - r["expense_date"]).days) > DUP_DAYS:
                continue
            if o["id"] > r["id"] or not _similar(key, normalize(o["description"])):
                continue                                # only the later of the two is shown, never both
            routine = sum(1 for x in near[(loc, amount)] if x["id"] != r["id"] and _similar(key, normalize(x["description"]))
                          and 0 < (r["expense_date"] - x["expense_date"]).days <= 30)
            if routine < ROUTINE:
                hits.append((2.5, "duplicate", f"احتمالاً تکراری است: همین مبلغ با شرح مشابه "
                                               f"{jalali.format_date(o['expense_date'])} هم در همین شعبه ثبت شده."))
                break
        bu = branch_usual.get(loc)
        if bu and amount >= max(LARGE_FLOOR, LARGE_FACTOR * bu) and _weak_description(r):
            hits.append((1.5 + min(1.0, amount / (10 * bu)), "no_desc", "مبلغ بزرگی است ولی شرح روشنی ندارد."))
        late_days = 0
        if r["created_by__role"] != "owner":
            late_days = (timezone.localdate(r["created_at"]) - r["expense_date"]).days
        if r["updated_at"] and r["updated_by__role"] not in (None, "owner"):
            late_days = max(late_days, (timezone.localdate(r["updated_at"]) - r["expense_date"]).days)
        if late_days >= LATE_DAYS:
            hits.append((1.0 + min(1.0, late_days / 60), "late",
                         f"{jalali.to_fa_digits(late_days)} روز بعد از تاریخ خودش ثبت یا اصلاح شده است."))
        if hits:
            hits.sort(key=lambda h: -h[0])
            best = hits[0]
            flags.append(Flag(r["id"], loc, r["expense_date"], amount, best[0] + 0.3 * (len(hits) - 1),
                              best[2], best[1], late_only=[h[1] for h in hits] == ["late"]))
    # T-083 (owner, 1405/10/03): an item that is ONLY «recorded late» ranks below every other item (unusual amounts and
    # duplicates first), so it is the first one left out by the weekly cap.
    flags.sort(key=lambda f: (f.late_only, -f.score, -f.amount, f.expense_id))
    return flags[:MAX_PER_WEEK]


def week_flags(locations, day: date | None = None, user=None) -> list[Flag]:
    """THE entry point: at most MAX_PER_WEEK flags of the week of `day` (default today), strongest first, without the
    ones `user` marked «دیدم». Each shown flag carries its Expense (description, card, who recorded)."""
    from .models import Expense, ExpenseFlagSeen
    locations = list(locations)
    if not locations:
        return []
    start, end = week_of(day or timezone.localdate())
    flags = score_expenses(*candidates_and_history(locations, start, end))
    if user is not None and flags:
        seen = set(ExpenseFlagSeen.objects.filter(user=user, expense_id__in=[f.expense_id for f in flags])
                   .values_list("expense_id", flat=True))
        flags = [f for f in flags if f.expense_id not in seen]
    objs = Expense.objects.select_related("location", "payment_source", "created_by").in_bulk(
        [f.expense_id for f in flags])
    for f in flags:
        f.expense = objs.get(f.expense_id)
    return [f for f in flags if f.expense is not None]
