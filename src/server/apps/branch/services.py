"""
Business logic for branch operations. Views call these functions; they never compute totals themselves.

Cash-closing formulas (owner decision 1405/09/20). They are shared by every branch and work on field
ROLES (CashFieldDef.role), never on branch-specific field codes:

    کل صندوق             = Σ پوز + Σ واریزی (incl. «اشخاص» rows) + دریافتی نقدی + وجه مانده − پرداختی وجه مانده
                           + فیش مرجوعی                       (owner decision 1405/09/21)
    صندوق بعد از مرجوعی  = کل صندوق − فیش مرجوعی              (returns are added once and removed once)
    کسر و اضافه          = کل صندوق − کل فیش                  (T-037, D-047; superseded: صندوق بعد از مرجوعی − کل فیش;
                                                               + اضافه، − کسری، 0 برابر)
    فروش شیفت            = صندوق بعد از مرجوعی                (no second deduction of receivables or returns)
    فروش روز             = شیفت اول + شیفت دوم، or «کل شیفت» alone (the two modes never mix on one day)

Empty amount inputs count as zero (owner decision 1405/09/21); the views convert them before saving.

Calculated fields can never be typed in by a user: they are computed from the stored inputs whenever read.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import models, transaction
from django.db.models import Case, Count, F, Q, Sum, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.core import audit, jalali
from apps.core.money import format_amount
from apps.core.names import OWNER, named
from .models import (CashClosing, CashClosingPersonLine, CashClosingValue, CashFieldDef, Expense, PersonAccount,
                     Receivable, ReceivablePayment)

R = CashFieldDef.Role
K = CashFieldDef.Kind
SPLIT = (CashClosing.Shift.FIRST, CashClosing.Shift.SECOND)
FULL = CashClosing.Shift.FULL


class BusinessError(Exception):
    """A validation error with a Persian message to show to the user."""


def soft(message: str, *, user=None):
    """T-024 pilot: a FORMER blocking rule. With settings.PILOT_SOFT_RULES the record is saved and `message` is shown as
    a warning; otherwise it blocks as before. The owner is never blocked (owner policy)."""
    from apps.core import pilot
    req = pilot.current_request()
    u = user or getattr(req, "user", None)
    if pilot.soft_rules() or (u is not None and getattr(u, "is_owner", False)):
        pilot.warn(message)
        return
    raise BusinessError(message)


# ------------------------------------------------------------------ edit window

def _setting_date(value):
    """A date setting given as a date, a Jalali string (1405/09/27) or an ISO string (2026-12-18); '' -> None."""
    if not value:
        return None
    if isinstance(value, date):
        return value
    value = jalali.to_ascii_digits(str(value).strip())
    if value[:2] == "14" or value[:2] == "13":
        return jalali.parse(value)
    return date.fromisoformat(value)


BACKFILL_OPEN = "open"


def backfill_period(today=None):
    """(first day, last day) of the backfill period while it is open (T-006 / D-024), else None.
    Open while today <= BRANCH_BACKFILL_UNTIL; closes by itself afterwards.
    D-079 (owner, T-063): BRANCH_BACKFILL_UNTIL = "open" (the default) = no end date -> (first day, None), open until
    the owner closes it (an end date, or empty = off)."""
    today = today or timezone.localdate()
    start = _setting_date(settings.BRANCH_BACKFILL_FROM)
    raw_until = str(settings.BRANCH_BACKFILL_UNTIL or "").strip().lower()
    if start is None:
        return None
    if raw_until == BACKFILL_OPEN:
        return start, None
    until = _setting_date(settings.BRANCH_BACKFILL_UNTIL)
    if until is None or today > until:
        return None
    return start, until


def edit_window_start(user, location):
    """First date a user may create/edit for this branch, or None when there is no date limit (owner).
    THE ONE edit-window rule: branch managers = today and BRANCH_EDIT_WINDOW_DAYS earlier; during the backfill
    period also every day from BRANCH_BACKFILL_FROM (T-006). Future dates stay forbidden (can_edit_day)."""
    if user.is_owner:
        return None
    start = timezone.localdate() - timedelta(days=settings.BRANCH_EDIT_WINDOW_DAYS)
    bf = backfill_period()
    if bf is not None and bf[0] < start:
        start = bf[0]
    return start


FUTURE_MESSAGE = named("ثبت یا ویرایش با تاریخ آینده فقط برای مالک مجاز است.")


def future_allowed(user, day) -> bool:
    """T-040 (owner, D-050) — THE ONE future-date rule, whole app: only the OWNER may record / edit anything dated after
    today (Asia/Tehran); branch and central managers never (blocking, also during the D-040 pilot)."""
    return day is None or day <= timezone.localdate() or bool(getattr(user, "is_owner", False))


def check_future_day(user, day):
    """T-040 (D-050): managers -> BusinessError; the owner -> saved, with one small warning."""
    if not future_allowed(user, day):
        raise BusinessError(FUTURE_MESSAGE)
    if day is not None and day > timezone.localdate():
        from apps.core import pilot
        pilot.warn(f"توجه: تاریخ در آینده است (فقط {OWNER} مجاز است).")


def in_edit_window(user, location, day) -> bool:
    """The normal rule (before the T-024 pilot): today + BRANCH_EDIT_WINDOW_DAYS earlier (+ backfill), no future."""
    start = edit_window_start(user, location)
    return (start is None or start <= day) and (user.is_owner or day <= timezone.localdate())


def can_edit_day(user, location, day) -> bool:
    """T-024 pilot: every writer of the branch may create/edit any date (outside the normal window = a warning,
    check_edit_day). With PILOT_SOFT_RULES off the normal window applies again. Owner: never limited."""
    if not user.can_write_location(location):
        return False
    if not future_allowed(user, day):          # T-040 (D-050): future = owner only, blocking
        return False
    from apps.core import pilot
    return user.is_owner or pilot.soft_rules() or in_edit_window(user, location, day)


def edit_window_message():
    n = settings.BRANCH_EDIT_WINDOW_DAYS
    span = "امروز" if n == 0 else ("امروز و دیروز" if n == 1 else f"امروز و {jalali.to_fa_digits(n)} روز قبل")
    bf = backfill_period()
    if bf is not None and bf[1] is None:        # D-079: open until the owner closes it
        return (f"مدیر شعبه می‌تواند از {jalali.format_input(bf[0])} تا امروز ثبت یا ویرایش کند (دوره‌ی تکمیل سوابق، "
                f"تا وقتی {OWNER} آن را ببندد). تاریخ آینده مجاز نیست.")
    if bf is not None:
        return (f"تا {jalali.format_input(bf[1])} مدیر شعبه می‌تواند از {jalali.format_input(bf[0])} تا امروز ثبت یا "
                f"ویرایش کند (دوره‌ی تکمیل سوابق)؛ بعد از آن فقط {span}. تاریخ آینده مجاز نیست.")
    return f"مدیر شعبه فقط برای {span} می‌تواند ثبت یا ویرایش کند. برای تاریخ‌های قبل‌تر با {OWNER} هماهنگ کنید."


def check_edit_day(user, location, day):
    if not user.can_write_location(location):
        raise BusinessError("دسترسی ثبت در این شعبه را ندارید.")
    check_future_day(user, day)                # T-040 (D-050): managers refused, owner warned
    if not in_edit_window(user, location, day):
        soft(edit_window_message(), user=user)


def likely_duplicate_expenses(location, day, source, amount, exclude_pk=None):
    """T-036 (owner): live expenses that look like the one being saved — same branch, date, payment source and amount,
    recorded by ANY user (owner or manager). Warning only: the caller asks «باز هم ثبت شود» and never blocks. Reads
    only; nothing is changed, merged or removed."""
    if not (location and day and source and amount):
        return []
    qs = (Expense.objects.filter(location=location, expense_date=day, payment_source=source, amount=amount,
                                 is_void=False).select_related("created_by").order_by("id"))
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return list(qs)


# ------------------------------------------------------------------ cash closing: reading

def closing_fields(location_id):
    return list(CashFieldDef.objects.filter(location=location_id, is_active=True))


def closing_fields_for(closing, *, active=None, values=None):
    """Fields of ONE saved closing: the active fields, plus the field of a deactivated main source when this closing
    holds an amount for it (so deactivating a source never rewrites the totals of earlier reports).
    T-071: `active` / `values` = already-read active fields / the closing's values with their field (CashWindow)."""
    fields = list(active) if active is not None else closing_fields(closing.location_id)
    codes = {f.code for f in fields}
    vals = values if values is not None else closing.values.select_related("field")
    extra = [v.field for v in vals if v.field.code not in codes and v.field.source_id and v.field.kind == K.MANUAL]
    return sorted(fields + extra, key=lambda f: (f.sort_order, f.id))


def compute_totals(fields, amounts: dict) -> dict:
    """Shared formulas. `amounts` holds the entered values by field code (plus the receivable sums).
    Returns {"total_register", "total_after_returns", "over_short", "sales"}; a value is None when an
    input is missing, so an incomplete figure is never shown as complete."""
    def total(role):
        vals = [amounts.get(f.code) for f in fields if f.role == role]
        return None if any(v is None for v in vals) else sum(vals)

    parts = [total(R.POS), total(R.DEPOSIT), total(R.CASH), total(R.RECEIVABLE_CREATED)]
    paid, returned = total(R.RECEIVABLE_PAID), total(R.RETURNED)
    if any(v is None for v in parts + [paid, returned]):
        return {"total_register": None, "total_after_returns": None, "over_short": None, "sales": None}
    register = sum(parts) - paid + returned       # «فیش مرجوعی» is part of the register total ...
    after = register - returned                   # ... and is taken out exactly once here (sales).
    has_slips = any(f.role == R.TOTAL_SLIPS for f in fields)
    slips = total(R.TOTAL_SLIPS) if has_slips else None
    # T-036/T-037 (owner, D-047): کسر و اضافه = کل صندوق − کل فیش; «فیش مرجوعی» is NOT taken out in this figure
    # (before: صندوق بعد از مرجوعی − کل فیش). Positive = «اضافه», negative = «کسری». Sales are unchanged.
    return {"total_register": register, "total_after_returns": after,
            "over_short": (register - slips) if slips is not None else None, "sales": after}


def current_overrides(closing):
    """T-024 decision (2): {field code: ClosingOverride} — the owner's current manual values of calculated fields."""
    from .models import ClosingOverride
    return {o.field.code: o for o in ClosingOverride.objects.filter(closing=closing, superseded_at__isnull=True)
            .select_related("field")}


def figures_many(closings, calculated_only=False) -> dict:
    """T-109: {closing id: (amounts by field code, totals)} of several reports, read together (six queries, whatever their
    number). closing_figures is this for one report; figures_from holds the formula."""
    from .models import CashClosingPersonLine, CashClosingValue, ClosingOverride, Receivable, ReceivablePayment
    closings = list(closings)
    if not closings:
        return {}
    of = {"closing__in": [c.pk for c in closings]}
    active, values, ov = {}, {}, {}
    for f in CashFieldDef.objects.filter(location__in={c.location_id for c in closings}, is_active=True):
        active.setdefault(f.location_id, []).append(f)
    for v in CashClosingValue.objects.filter(**of).select_related("field"):
        values.setdefault(v.closing_id, []).append(v)
    if not calculated_only:
        for o in ClosingOverride.objects.filter(superseded_at__isnull=True, **of).select_related("field"):
            ov.setdefault(o.closing_id, {})[o.field.code] = o

    def sums(qs):
        return dict(qs.filter(**of).order_by().values("closing_id").annotate(s=Sum("amount")).values_list("closing_id", "s"))
    created = sums(Receivable.objects.filter(is_void=False))
    paid = sums(ReceivablePayment.objects.filter(is_void=False))
    persons = sums(CashClosingPersonLine.objects.filter(superseded_at__isnull=True))
    out = {}
    for c in closings:
        vals = values.get(c.pk, [])
        out[c.pk] = figures_from(closing_fields_for(c, active=active.get(c.location_id, []), values=vals), vals,
                                 created.get(c.pk) or 0, paid.get(c.pk) or 0, persons.get(c.pk) or 0, ov.get(c.pk, {}))
    return out


def closing_figures(closing: CashClosing, calculated_only=False):
    """(amounts by field code including calculated fields, totals dict).
    T-024 (2): the owner's overrides replace calculated values (the chain below follows: کل صندوق → صندوق بعد از
    مرجوعی (= فروش), and کل صندوق → کسر و اضافه (T-037, D-047), unless that figure is overridden itself).
    calculated_only=True ignores them."""
    return figures_many([closing], calculated_only)[closing.pk]


def figures_from(fields, values, created, paid, persons, ov):
    """THE formula of closing_figures, on already-read data (T-071: the cash window reads many days at once and calls
    this same function, so the result is the same by construction). `values` = the closing's CashClosingValue rows
    with their field; created / paid / persons = the sums of its live receivables, payments and «اشخاص» rows; `ov` =
    current_overrides()."""
    manual_codes = {f.code for f in fields if f.kind == K.MANUAL}
    # Values stored for fields that are now calculated are kept in the database but ignored.
    amounts = {v.field.code: v.amount for v in values if v.field.code in manual_codes}
    for f in fields:
        if f.kind == K.RECEIVABLE_CREATED:
            amounts[f.code] = created
        elif f.kind == K.RECEIVABLE_PAID:
            amounts[f.code] = paid
        elif f.kind == K.PERSON_LINES:
            amounts[f.code] = persons
    for f in fields:                       # overridden line totals (e.g. وجه مانده) feed the formulas
        if f.kind != K.COMPUTED and f.kind != K.MANUAL and f.code in ov:
            amounts[f.code] = ov[f.code].amount
    totals = compute_totals(fields, amounts)
    by_role = {f.role: ov[f.code].amount for f in fields if f.kind == K.COMPUTED and f.code in ov}
    if by_role and totals.get("total_register") is not None:
        R_ = CashFieldDef.Role
        returned = sum(amounts.get(f.code) or 0 for f in fields if f.role == R_.RETURNED)
        slips = [amounts.get(f.code) for f in fields if f.role == R_.TOTAL_SLIPS]
        reg = by_role.get(R_.TOTAL_REGISTER, totals["total_register"])
        after = by_role.get(R_.TOTAL_AFTER_RETURNS, reg - returned)
        over = by_role.get(R_.OVER_SHORT, (reg - sum(slips)) if slips and None not in slips else totals["over_short"])  # D-047
        totals = {"total_register": reg, "total_after_returns": after, "over_short": over, "sales": after}
    for f in fields:
        if f.kind == K.COMPUTED and f.role in totals:
            amounts[f.code] = totals[f.role]
    return amounts, totals


def closing_amounts(closing: CashClosing) -> dict:
    return closing_figures(closing)[0]


def closing_sales(closing: CashClosing):
    return closing_figures(closing)[1]["sales"]


def sales_rows(closings):
    """One row per day (newest first): each shift's sales and the day's sales (= the daily-sales rule above, read
    from the closings' figures). Shared by «گزارش‌های صندوق» and the month list of tab «گزارش صندوق» (T-007/T-008)."""
    days = {}
    live = [c for c in closings if not c.is_void]          # T-024: a soft-deleted report counts nowhere
    figures = figures_many(live)
    for c in live:
        days.setdefault(c.business_date, {})[c.shift] = {"closing": c, "sales": figures[c.pk][1]["sales"],
                                                        "auto": c.auto_created}
    rows = []
    for day, by_shift in sorted(days.items(), reverse=True):
        full = by_shift.get(FULL)
        # T-029a: a report auto-created by a POS payment to central is not a real report: the day stays «ناقص»
        complete = (full is not None and full["sales"] is not None and not full["auto"]) or             all(by_shift.get(s) and by_shift[s]["sales"] is not None and not by_shift[s]["auto"] for s in SPLIT)
        derived = {}
        if full is not None and len(set(SPLIT) & set(by_shift)) == 1:
            # T-024: the other shift = کل شیفت − the entered shift (calculated, never stored)
            entered = (set(SPLIT) & set(by_shift)).pop()
            other = (set(SPLIT) - {entered}).pop()
            if full["sales"] is not None and by_shift[entered]["sales"] is not None:
                derived = {other: full["sales"] - by_shift[entered]["sales"]}
        rows.append({"day": day, "s1": by_shift.get(1), "s2": by_shift.get(2), "s3": full,
                     "d1": derived.get(1), "d2": derived.get(2),
                     "total": (full["sales"] if full is not None and full["sales"] is not None else
                               sum(v["sales"] for v in by_shift.values() if v["sales"] is not None)),
                     "complete": complete})
    return rows


@dataclass
class MonthSales:
    start: date
    day: date
    rows: list                 # sales_rows of the period, newest first
    total: int | None          # Σ day sales recorded; None = no closing in the period («داده ثبت نشده»)
    day_count: int             # calendar days from start to day
    missing_days: int          # days without any closing
    incomplete_days: int       # days with a closing but not a complete day

    @property
    def complete(self):
        return self.total is not None and not self.missing_days and not self.incomplete_days


def month_sales(location, day: date) -> MonthSales:
    """T-008 (owner 1405/09/23), READ ONLY: daily sales from the 1st of `day`'s Jalali month up to `day`, and the
    month-to-date total = Σ of the day sales above (no new rule). Missing / partial days are counted so the page
    labels the total «ناقص» instead of treating them as zero."""
    start = jalali.month_start(day)
    closings = CashClosing.objects.filter(location=location, business_date__gte=start, business_date__lte=day,
                                          is_void=False)
    rows = sales_rows(closings.select_related("created_by"))
    day_count = (day - start).days + 1
    return MonthSales(start=start, day=day, rows=rows,
                      total=sum(r["total"] for r in rows) if rows else None,
                      day_count=day_count, missing_days=day_count - len(rows),
                      incomplete_days=sum(1 for r in rows if not r["complete"]))


@dataclass
class DaySummary:
    location_id: int
    day: date
    sales: int | None = None               # None = no cash closing registered for that day
    shifts: list = field(default_factory=list)   # shifts that have a closing, e.g. [1, 2]
    auto_shifts: list = field(default_factory=list)   # T-029a: of those, auto-created by a POS payment («ناقص»)
    expenses: int | None = None            # None = no expense and no supplier payment registered for that day
    expense_count: int = 0
    central_settlement: int = 0            # part of the day's expenses paid to the central office (not counted)
    supplier_pos: int = 0                  # T-014a: «اشخاص» rows (payments on a supplier's «پوز X»), counted
    supplier_bank: int = 0                 # T-014a: payment entries on the branch's own supplier accounts, counted

    @property
    def sales_complete(self):
        real = set(self.shifts) - set(self.auto_shifts)
        return FULL in real or real >= set(SPLIT)

    @property
    def missing_shift_labels(self):
        """Labels of the shifts with no cash closing, e.g. ["شیفت دوم"]. Never treated as zero.
        A day closed in «کل شیفت» mode misses nothing. T-029a: an auto-created report (POS payment) counts as missing."""
        real = set(self.shifts) - set(self.auto_shifts)
        if FULL in real:
            return []
        return [CashClosing.Shift(v).label for v in SPLIT if v not in real]


def day_summary(location, day: date, window=None) -> DaySummary:
    """T-109: `window` = the branch's reports already read by the page (branch.cash.CashWindow); same figures."""
    s = DaySummary(location_id=location.id, day=day)
    if window is not None and window.covers(day):
        closings, sales_of = window.closings(day), lambda c: window.figures(c)[1]["sales"]
        closings = [closings[k] for k in sorted(closings)]
    else:
        closings, sales_of = list(CashClosing.objects.filter(location=location, business_date=day, is_void=False)
                                  .order_by("shift")), closing_sales
    if closings:
        total = 0
        full = [c for c in closings if c.shift == FULL]
        for c in (full or closings):     # T-024: «کل شیفت» is the whole day; a shift beside it is inside it
            v = sales_of(c)
            if v is None:          # misconfigured form: never show a partial number as if complete
                total = None
                break
            total += v
        s.sales = total
        s.shifts = [c.shift for c in closings]
        s.auto_shifts = [c.shift for c in closings if c.auto_created]
    agg = Expense.objects.filter(location=location, expense_date=day, is_void=False).aggregate(
        s=Sum("amount"), n=Count("id"))
    s.supplier_pos, s.supplier_bank = supplier_payments_total(location, day)
    if agg["n"] or s.supplier_pos or s.supplier_bank:
        # Owner decision 1405/09/21: a payment to the central office is a settlement, not an operating expense.
        # The part of an expense used as a central-payment source is left out of the expense totals.
        # T-014a (owner 1405/09/23, D-033): EVERY payment to a supplier (own-branch or central account; «پوز X» row,
        # bank form, barat) IS a branch expense, counted once; only plain central payments (no barat) stay out.
        s.central_settlement = central_settlement_total(location, day) if agg["n"] else 0
        s.expenses = (agg["s"] or 0) - s.central_settlement + s.supplier_pos + s.supplier_bank
        s.expense_count = agg["n"]
    return s


def daily_expenses(location, first, last) -> dict:
    """T-085 (charts), READ ONLY: {date: expenses} of one branch — see daily_expenses_many."""
    return daily_expenses_many([location], first, last).get(location.pk, {})


def daily_expenses_many(locations, first, last) -> dict:
    """T-085 (charts), READ ONLY: {location_id: {date: expenses}} for first..last with EXACTLY day_summary's rule
    (D-032 / D-033 / T-024 / D-058): Expense rows − plain central payments − central-staff payments + own-supplier
    «اشخاص» rows + own-supplier PAYMENT entries; only days that have any of these (a day without = absent, never
    zero). Four grouped queries for all branches and the whole range instead of four per branch per day."""
    from collections import defaultdict
    from apps.central.models import CentralPayment
    from apps.parties.models import CounterpartyEntry
    ids = [l.pk for l in locations]

    def grouped(qs, loc_field, date_field, **extra):
        return {(r[loc_field], r[date_field]): r for r in
                qs.order_by().values(loc_field, date_field).annotate(s=Sum("amount"), **extra)}

    rows = grouped(Expense.objects.filter(location_id__in=ids, expense_date__gte=first, expense_date__lte=last,
                                          is_void=False), "location_id", "expense_date",
                   staff=Sum("amount", filter=Q(employee__location__kind="kitchen")))
    plain = grouped(CentralPayment.objects.filter(location_id__in=ids, is_void=False, barat__isnull=True,
                                                  expense__is_void=False, expense__expense_date__gte=first,
                                                  expense__expense_date__lte=last),
                    "location_id", "expense__expense_date")
    pos = grouped(CashClosingPersonLine.objects.filter(counted_q(), closing__location_id__in=ids,
                                                       closing__business_date__gte=first,
                                                       closing__business_date__lte=last, superseded_at__isnull=True,
                                                       account__isnull=False, account__location__isnull=False),
                  "closing__location_id", "closing__business_date")
    bank = grouped(CounterpartyEntry.objects.filter(account__location_id__in=ids, entry_date__gte=first,
                                                    entry_date__lte=last, is_void=False,
                                                    kind=CounterpartyEntry.Kind.PAYMENT),
                   "account__location_id", "entry_date")
    out = defaultdict(lambda: defaultdict(int))
    for (loc, d), r in rows.items():
        p = plain.get((loc, d))
        out[loc][d] += (r["s"] or 0) - ((p or {}).get("s") or 0) - (r["staff"] or 0)
    for src in (pos, bank):
        for (loc, d), r in src.items():
            if r["s"]:                                  # like day_summary: a zero sum alone is not an expense day
                out[loc][d] += r["s"]
    return {loc: dict(v) for loc, v in out.items()}


def supplier_payments_total(location, day) -> tuple[int, int]:
    """T-014a (D-033): the day's supplier payments that are not Expense rows, counted ONCE as branch expenses:
    (1) current «اشخاص» rows of the day's closings on the branch's OWN supplier accounts (T-024: central rows are
        not expenses);
    (2) PAYMENT entries on the branch's own supplier accounts (paid from a main source). Read, never copied."""
    from apps.parties.models import CounterpartyEntry      # local import: avoids a cycle
    # T-024 (owner, supersedes D-033 for these rows): a row on a CENTRAL account only reduces the branch's debt to
    # central (its automatic barat) — NOT a branch expense. Only rows on the branch's own supplier accounts count.
    pos = (CashClosingPersonLine.objects.filter(counted_q(), closing__location=location, closing__business_date=day,
                                                superseded_at__isnull=True, account__isnull=False,
                                                account__location__isnull=False)
           .aggregate(s=Sum("amount"))["s"] or 0)
    bank = (CounterpartyEntry.objects.filter(account__location=location, entry_date=day, is_void=False,
                                             kind=CounterpartyEntry.Kind.PAYMENT)
            .aggregate(s=Sum("amount"))["s"] or 0)
    return pos, bank


def with_central_used(expenses):
    """Annotates each expense with `central_used`: the part paid to the central office as a PLAIN payment (non-void,
    no barat), left out of the expense totals; and `supplier_settlement`: the part paid to a CENTRAL supplier
    through a barat (form «پرداخت به تأمین‌کننده» or a manual barat) — badge «تسویه مرکزی», COUNTED as an expense
    (owner decisions D-032, D-033)."""
    live = Q(central_payments__is_void=False)
    # T-049 (D-058): a payment to a CENTRAL employee is wholly a settlement with central (never also a plain central
    # payment source — central.services.sources_for_day excludes it), so its whole amount is «central_used».
    staff = Case(When(employee__location__kind="kitchen", then=F("amount")), default=Value(0),
                 output_field=models.BigIntegerField())
    return expenses.annotate(
        central_used=Coalesce(Sum("central_payments__amount",
                                  filter=live & Q(central_payments__barat__isnull=True)), 0) + staff,
        supplier_settlement=Coalesce(Sum("central_payments__amount",
                                         filter=live & Q(central_payments__barat__isnull=False)), 0))


def central_settlement_total(location, day) -> int:
    """Part of the day's expenses paid to central and left OUT of the expense totals: plain central payments only.
    T-014/T-014a (D-032, D-033): money that reaches a central SUPPLIER (barat) stays IN the expenses.
    T-049 (D-058): + the day's payments to CENTRAL staff (they lower the debt to central, not a branch cost)."""
    from apps.central.models import CentralPayment    # local import: avoids a cycle
    plain = (CentralPayment.objects.filter(location=location, is_void=False, expense__expense_date=day,
                                           expense__is_void=False, barat__isnull=True)
             .aggregate(s=Sum("amount"))["s"] or 0)
    staff = (Expense.objects.filter(location=location, expense_date=day, is_void=False,
                                    employee__location__kind="kitchen").aggregate(s=Sum("amount"))["s"] or 0)
    return plain + staff


# ------------------------------------------------------------------ shift modes

def shift_conflict(location, day, shift):
    """T-024 (owner decision 1, supersedes «never both»): any shift may be entered beside any other; only the SAME
    shift twice is refused (edit it instead). With «کل شیفت», the shift reports of that day are inside it (covered)."""
    taken = set(CashClosing.objects.filter(location=location, business_date=day, is_void=False)
                .values_list("shift", flat=True))
    if shift in taken:
        return "گزارش این شیفت برای این تاریخ قبلاً ثبت شده است. آن را ویرایش کنید."
    return None


def counted_q(prefix="closing__"):
    """T-024: Q for records whose cash report COUNTS: not soft-deleted and not covered by a «کل شیفت» report of the same
    day (its rows are cumulative, so the full report already holds them). Rows with no report (e.g. a receivable
    entered on its own page) always count."""
    return (Q(**{f"{prefix}isnull": True}) |
            Q(**{f"{prefix}is_void": False, f"{prefix}covered": False}))


def covered_split_q(prefix="closing__"):
    """Kept for callers of T-024 part A: the inverse of counted_q for value rows (which always have a report)."""
    return Q(**{f"{prefix}is_void": True}) | Q(**{f"{prefix}covered": True})


# ------------------------------------------------------------------ T-054: cash shortage alert (owner, D-065)

def default_allowance() -> int:
    """T-060 (D-074): the daily shortage allowance (rial) when the owner set none — settings.CASH_SHORTAGE_ALERT_RIAL."""
    return settings.CASH_SHORTAGE_ALERT_RIAL


def daily_allowance(location, source=None) -> int:
    """T-060 (owner, D-074): THE ONE daily shortage alert limit (rial) of a card / POS (`source`) or of the branch's cash
    report (`source` None): the owner's «حد هشدار کسری» value, else default_allowance()."""
    if source is not None:
        return card_allowances([source])[source.pk]
    return cash_allowances([location])[location.pk]


def card_allowances(sources) -> dict:
    """T-109: {card id: its daily allowance} for a list of cards in one query (the rule of daily_allowance)."""
    from .models import ShortageAllowance
    typed = dict(ShortageAllowance.objects.filter(source__in=[s.pk for s in sources]).values_list("source_id", "amount"))
    return {s.pk: typed.get(s.pk, default_allowance()) for s in sources}


def cash_allowances(locations) -> dict:
    """T-109: {branch id: the daily allowance of its cash report} in one query (the rule of daily_allowance)."""
    from .models import ShortageAllowance
    typed = dict(ShortageAllowance.objects.filter(location__in=[l.pk for l in locations], source__isnull=True)
                 .values_list("location_id", "amount"))
    return {l.pk: typed.get(l.pk, default_allowance()) for l in locations}


def shortage_threshold(location=None) -> int:
    """T-054 (D-065/D-066): the cash report's daily threshold (rial). T-060 (D-074): per branch = that branch's cash
    allowance (daily_allowance); without a branch = the default."""
    return daily_allowance(location) if location is not None else default_allowance()


@transaction.atomic
def set_allowance(request, location, source, amount):
    """T-060 (D-074): the owner sets the daily allowance (rial) of a card (`source`) or a branch's cash (`source` None).
    Owner only; applies at once (read live); audited with old / new. Returns True when something changed."""
    from .models import ShortageAllowance
    _owner_only(request)
    if amount is None or amount < 0:
        raise BusinessError("حد هشدار کسری باید عدد صحیح و منفی‌نبودن باشد.")
    if source is not None and source.location_id != location.pk:
        raise BusinessError("این کارت مال این شعبه نیست.")
    from apps.finance.services import card_shortage_applies       # local import: finance imports this module
    if source is not None and not card_shortage_applies(source):   # T-061 (D-077): cash = cash report only
        raise BusinessError("«کارت نقدی» پول نقد است و حد هشدار کارت ندارد؛ کسری نقد فقط در گزارش صندوق است.")
    q = ShortageAllowance.objects.select_for_update()
    a = (q.filter(source=source) if source is not None else q.filter(location=location, source__isnull=True)).first()
    old = a.amount if a is not None else default_allowance()
    if old == amount:
        return False
    before = a.snapshot() if a is not None else {"location": location.pk, "source": getattr(source, "pk", None),
                                                 "amount": None, "default": old}
    if a is None:
        a = ShortageAllowance.objects.create(location=location, source=source, amount=amount, updated_by=request.user)
    else:
        a.amount, a.updated_by = amount, request.user
        a.save(update_fields=["amount", "updated_by", "updated_at"])
    what = f"کارت «{source.card_label}»" if source is not None else "صندوق"
    audit.log(request, "allowance.set", obj=a, location=location, before=before, after=a.snapshot(),
              summary=f"حد هشدار کسری روزانه‌ی {what} شعبه {location.name}: {format_amount(old)} ← "
                      f"{format_amount(amount)} ریال")
    return True


def day_shortage(location, day):
    """T-054 (owner, D-065): the day's cash shortage in rial (> 0) = −«کسر و اضافه» of the day's «جمع» column
    (cash.day_total, the same figure as the grid), counted only after the Sepidz receipt («کل فیش») is entered.
    None = no shortage (surplus / equal), no report, or not computable."""
    from .cash import day_total                                    # local import: cash imports this module
    t = day_total(location, day)
    if not t.has_report or t.over_short is None or not t.slips or t.over_short >= 0:
        return None
    return -t.over_short


def shortage_alert_due(amount, location=None) -> bool:
    """Does a cash shortage raise the owner's ALERT (amount above the branch's alert limit, D-074)? The limit only says
    when the alert comes; every shortage, however small, is shown in red on the pages (T-093c, D-111)."""
    return amount is not None and amount > shortage_threshold(location)


def refresh_shortage_alert(location, day):
    """T-054: keeps the day's CashShortageAlert in step with its figures (creates it when the shortage goes above the
    threshold; updates the amount; 0 when there is no shortage any more). Returns the shortage when an alert is due."""
    from .models import CashShortageAlert
    sh = day_shortage(location, day)
    due = shortage_alert_due(sh, location)
    a = CashShortageAlert.objects.filter(location=location, business_date=day, source__isnull=True).first()
    if a is None and due:
        from django.db import IntegrityError
        try:                     # finance-reviewer W3: a parallel save of the same day must never fail the save
            with transaction.atomic():
                CashShortageAlert.objects.create(location=location, business_date=day, amount=sh)
            return sh
        except IntegrityError:
            a = CashShortageAlert.objects.get(location=location, business_date=day, source__isnull=True)
    if a is not None and a.amount != (sh or 0):
        a.amount = sh or 0
        a.save(update_fields=["amount", "updated_at"])
    return sh if due else None


def open_shortage_alerts():
    """T-054: the cash alerts the owner has not seen: amount above the branch's threshold and different from the amount
    seen. T-060 (D-073): CASH only — the daily card alert (D-066) is replaced by the month-to-date card alert
    (finance.services.card_mtd_alerts, computed live); old card rows stay stored but are no longer shown."""
    from .cash import day_complete
    from .models import CashShortageAlert
    rows = list(CashShortageAlert.objects.filter(source__isnull=True, amount__gt=0).select_related("location"))
    limits = cash_allowances({a.location_id: a.location for a in rows}.values())
    out = []
    for a in rows:
        if a.amount > limits[a.location_id] and a.seen_amount != a.amount:
            a.allowed = limits[a.location_id]
            out.append(a)
    closings = {}              # T-109: the reports of those days in one query
    for c in CashClosing.objects.filter(location__in={a.location_id for a in out}, is_void=False,
                                        business_date__in={a.business_date for a in out}):
        closings.setdefault((c.location_id, c.business_date), {})[c.shift] = c
    for a in out:              # finance-reviewer W2: a day with one shift only / auto-created report = «ناقص»
        a.incomplete = not day_complete(closings.get((a.location_id, a.business_date), {}))
    return out


@transaction.atomic
def mark_shortage_seen(request, alert):
    """T-054: the owner's «دیدم» — stores the amount seen (audited); the alert comes back if the amount changes."""
    _owner_only(request)
    before = alert.snapshot()
    alert.seen_amount, alert.seen_by, alert.seen_at = alert.amount, request.user, timezone.now()
    alert.save(update_fields=["seen_amount", "seen_by", "seen_at", "updated_at"])
    audit.log(request, "shortage.seen", obj=alert, location=alert.location, before=before, after=alert.snapshot(),
              summary=f"کسری {('«' + alert.source.card_label + '»') if alert.source_id else 'صندوق'} شعبه "
                      f"{alert.location.name} — {jalali.format_date(alert.business_date)}: "
                      f"{format_amount(alert.amount)} ریال — دیده شد")


def shortage_warning(location, day):
    """T-054: the manager's Persian warning after a save, or ""."""
    sh = day_shortage(location, day)
    if not shortage_alert_due(sh, location):
        return ""
    return (f"هشدار کسری صندوق: کسری {jalali.format_date(day)} {format_amount(sh)} ریال است. "
            f"گزارش ذخیره شد و به {OWNER} اطلاع داده شد.")


# ------------------------------------------------------------------ T-060: month-to-date strip (owner, D-072)

@dataclass
class MtdCell:
    """T-060 (D-072): one cell of the month-to-date strip. `total` = sum of the daily «کسر / اضافه» (+ surplus,
    − shortage) of the counted days; days without a real figure are skipped (never 0) and counted in `missing`.
    Cards only (D-073): `allowed` = daily allowance × day of the month, `over` = shortage above it."""
    label: str
    total: int | None            # None = no day counted («داده ثبت نشده»)
    counted: int
    missing: int
    source: object = None        # the card; None = the cash report
    allowed: int | None = None
    over: bool = False

    @property
    def shortage(self) -> int:
        return -self.total if self.total is not None and self.total < 0 else 0


def mtd_days(day):
    """T-060: the days of the strip — the 1st of `day`'s Jalali month up to `day` (inclusive)."""
    start = jalali.month_start(day)
    return [start + timedelta(days=i) for i in range((day - start).days + 1)]


def cash_month_to_date(location, day, window=None) -> MtdCell:
    """T-060 (owner, D-072): the cash report's cumulative «کسر و اضافه» from the 1st of the Jalali month to `day`: the
    day's «جمع» figure (cash.day_total, the same as the grid). A day counts only when it has a live report with «کل فیش»
    entered (the D-065 rule: before the Sepidz receipt there is no real figure); other days are missing. Read only."""
    from .cash import CashWindow, day_total                        # local import: cash imports this module
    days = mtd_days(day)
    # T-071: the month's reports read once (or the page's window); the strip is still MONTHLY (restarts on the 1st)
    w = window if window is not None and window.covers(days[0], day) else CashWindow(location, days[0], day)
    total, counted = 0, 0
    for d in days:
        if not w.closings(d):
            continue
        t = day_total(location, d, w)
        if t.has_report and t.over_short is not None and t.slips:
            total += t.over_short
            counted += 1
    return MtdCell(label="صندوق", total=total if counted else None, counted=counted, missing=len(days) - counted)


def _follow_report_date(request, closing):
    """T-101 B9 (owner, D-119): the customer debts («وجه مانده») and their payments created BY a cash report keep the
    report's date: a report moved to another day takes them with it (as its central payments, PART A). Audited."""
    day = closing.business_date
    for r in Receivable.objects.filter(closing=closing).exclude(created_on=day):
        before = r.snapshot()
        r.created_on = day
        r.save(update_fields=["created_on"])
        audit.log(request, "receivable.update", obj=r, location=closing.location, before=before, after=r.snapshot(),
                  summary=f"تاریخ طلب «{r.customer_label}» هم‌گام با تاریخ گزارش صندوق: {jalali.format_date(day)}")
    for p in ReceivablePayment.objects.filter(closing=closing).exclude(paid_on=day):
        before = p.snapshot()
        p.paid_on = day
        p.save(update_fields=["paid_on"])
        audit.log(request, "receivable_payment.update", obj=p, location=closing.location, before=before,
                  after=p.snapshot(), summary=f"تاریخ وصول طلب هم‌گام با تاریخ گزارش صندوق: {jalali.format_date(day)}")


def refresh_day(request, location, day):
    """T-024: recomputes `covered` for the live reports of one day (a shift beside a live «کل شیفت» is covered) and
    keeps the automatic barats in step (a covered or deleted report has none). Called after every save, soft delete,
    restore or owner edit of a report."""
    from apps.parties.services import sync_closing_barats      # local import: avoids a cycle
    closings = list(CashClosing.objects.filter(location=location, business_date=day))
    has_full = any(c.shift == FULL and not c.is_void for c in closings)
    for c in closings:
        cov = bool(has_full and c.shift in SPLIT and not c.is_void)
        if c.covered != cov:
            CashClosing.objects.filter(pk=c.pk).update(covered=cov)
            c.covered = cov
        if request is not None:
            sync_closing_barats(request, c)
            _follow_report_date(request, c)
    refresh_shortage_alert(location, day)                      # T-054 (D-065)
    # T-060 (D-073): the card alert is month-to-date and computed on read — no stored card alert to refresh
    # T-105 (D-121): the sales files of the branch check their date again against this day's «کل فیش» (read only)
    from apps.salesfiles.services import recheck_safely        # local import: salesfiles imports branch
    transaction.on_commit(lambda: recheck_safely(location, day))


def derived_shift(location, day):
    """T-024 decision (1): with «کل شیفت» and exactly one of shift 1 / shift 2, the other shift is calculated PER ROW:
    every field amount, every «اشخاص» person and every total = کل شیفت − the entered shift (display only).
    Returns {"shift", "label", "amounts", "totals", "persons"} or None."""
    by = {c.shift: c for c in CashClosing.objects.filter(location=location, business_date=day, is_void=False)}
    if FULL not in by or len(set(SPLIT) & set(by)) != 1:
        return None
    entered = by[(set(SPLIT) & set(by)).pop()]
    other = (set(SPLIT) - {entered.shift}).pop()
    fa, ft = closing_figures(by[FULL])
    ea, et = closing_figures(entered)
    amounts = {k: (v - ea[k]) if v is not None and ea.get(k) is not None else None for k, v in fa.items()}
    totals = {k: (v - et[k]) if v is not None and et.get(k) is not None else None for k, v in ft.items()}

    def by_person(c):
        out = {}
        for l in current_person_lines(c):
            out[l.person.name] = out.get(l.person.name, 0) + l.amount
        return out
    fp, ep = by_person(by[FULL]), by_person(entered)
    persons = {n: fp.get(n, 0) - ep.get(n, 0) for n in sorted(set(fp) | set(ep))}
    return {"shift": other, "label": CashClosing.Shift(other).label, "amounts": amounts, "totals": totals,
            "persons": persons, "full": by[FULL], "entered": entered}


# ------------------------------------------------------------------ cash closing: writing

@dataclass
class NewReceivableLine:
    customer_name: str
    customer_phone: str
    amount: int


@dataclass
class PaymentLine:
    receivable_id: int | None      # T-040 (D-050): None = no earlier «وجه مانده» for this customer
    amount: int
    customer_name: str = ""


@dataclass
class PersonLine:
    person_id: int
    amount: int
    target: str = ""        # T-014a: "branch" (default) / "central" — only used when the supplier has both accounts


def active_persons(location):
    """«پوز X» offered for NEW cash-closing rows: active, linked to an active counterparty (apps/parties) that has an
    active own account with this branch or an active central account (T-014a; one POS per supplier per branch)."""
    return list(PersonAccount.objects.filter(location=location, is_active=True, counterparty__is_active=True)
                .filter(Q(counterparty__accounts__location=location, counterparty__accounts__is_active=True) |
                        Q(counterparty__accounts__location__isnull=True, counterparty__accounts__is_active=True))
                .distinct().order_by("sort_order", "id"))


def _line_target(line):
    """"central" / "branch": which account a stored «اشخاص» row is on (T-014a choice)."""
    return "central" if line.account_id and line.account.location_id is None else "branch"


def current_person_lines(closing: CashClosing):
    """The «اشخاص» rows of the report as it stands now (earlier, superseded versions excluded)."""
    return list(closing.person_lines.filter(superseded_at__isnull=True).select_related("person"))


def open_receivables(location):
    """Non-void receivables of this branch that still have a remaining balance."""
    items = []
    for r in (Receivable.objects.filter(counted_q(), location=location, is_void=False,
                                        auto_from_payment=False)       # T-024: once per row; T-040: never an open debt
              .order_by("created_on", "id")):
        if r.remaining > 0:
            items.append(r)
    return items


@transaction.atomic
def save_closing(request, *, location, closing, business_date, shift, manual_values: dict,
                 new_receivables: list, payments: list, note: str, person_lines: list = (),
                 auto_created: bool = False) -> CashClosing:
    """Create (closing=None) or update a cash closing with its receivable and «اشخاص» lines. All-or-nothing.
    `person_lines` is the complete list of «اشخاص» rows of the report; on an edit it replaces the previous rows
    (which are kept, marked superseded). T-029a: auto_created=True only from a direct POS payment to central (the
    report is then «ناقص»); any other save of the report clears that mark."""
    user = request.user
    now = timezone.now()
    check_edit_day(user, location, closing.business_date if closing else business_date)
    fields = {f.code: f for f in CashFieldDef.objects.filter(location=location, is_active=True)}
    manual_codes = {c for c, f in fields.items() if f.kind == CashFieldDef.Kind.MANUAL}
    if set(manual_values) != manual_codes:
        raise BusinessError("همه‌ی فیلدهای مبلغی گزارش باید وارد شوند.")
    has_person_field = any(f.kind == CashFieldDef.Kind.PERSON_LINES for f in fields.values())
    if person_lines and not has_person_field:
        raise BusinessError("ردیف «اشخاص» برای این شعبه تعریف نشده است.")
    persons = {p.pk: p for p in active_persons(location)}
    if closing is not None:   # a «پوز X» deactivated later may stay on the report it was already on
        persons.update({l.person_id: l.person for l in current_person_lines(closing)})
    for line in person_lines:
        if line.person_id not in persons:          # only this branch's active people
            raise BusinessError("شخص انتخاب‌شده برای این شعبه تعریف نشده است.")
        if line.amount <= 0:
            raise BusinessError("مبلغ ردیف اشخاص باید بیشتر از صفر باشد.")

    if closing is None:
        if shift not in CashClosing.Shift.values:
            raise BusinessError("شیفت نامعتبر است.")
        # Lock the branch row so two simultaneous saves cannot create a split and a full-shift report together.
        type(location).objects.select_for_update().filter(pk=location.pk).first()
        conflict = shift_conflict(location, business_date, shift)
        if conflict:
            raise BusinessError(conflict)
        if shift == FULL:        # the shift reports of the day will be inside it
            check_no_manual_payments(CashClosing.objects.filter(location=location, business_date=business_date,
                                                                shift__in=SPLIT, is_void=False), "ثبت «کل شیفت» کنار")
        closing = CashClosing.objects.create(location=location, business_date=business_date, shift=shift,
                                             note=note, created_by=user, auto_created=auto_created)
        before = None
        action = "closing.create"
    else:
        before = closing_snapshot(closing)
        closing.note = note
        closing.updated_by = user
        closing.updated_at = now
        if closing.auto_created and not auto_created:   # T-029a: the report itself was saved -> no longer «ناقص»
            closing.auto_created = False
        closing.save(update_fields=["note", "updated_by", "updated_at", "auto_created"])
        action = "closing.update"

    for code, amount in manual_values.items():
        CashClosingValue.objects.update_or_create(closing=closing, field=fields[code],
                                                  defaults={"amount": amount})

    if has_person_field:
        # T-029a (finance-reviewer T-029 WARN b): a re-saved row stays on the account it is stored on, even when that
        # account was deactivated since — it never moves between the branch and the central account on its own.
        stored = {}
        for l in current_person_lines(closing):
            if l.account_id:
                stored.setdefault(l.person_id, {}).setdefault(_line_target(l), l.account)
        # Earlier rows are kept (superseded), never deleted; the audit log stores before/after.
        closing.person_lines.filter(superseded_at__isnull=True).update(superseded_at=now, superseded_by=user)
        from apps.parties.services import resolve_account       # local import: avoids a cycle
        for pos, line in enumerate(person_lines):
            person = persons[line.person_id]
            kept = stored.get(line.person_id, {})
            if line.target in kept:
                account = kept[line.target]
            elif not line.target and len(kept) == 1:      # single-account form row: the one account it is on
                account = next(iter(kept.values()))
            else:
                # T-014a: «بابت حساب شعبه» (default) or «بابت حساب مرکزی» when the supplier has both accounts
                account = resolve_account(person.counterparty, location, line.target) or person.account
            CashClosingPersonLine.objects.create(closing=closing, person=person, account=account,
                                                 amount=line.amount, position=pos, created_by=user)
        # T-014 (D-032): automatic barats are kept in step by refresh_day below (after the covered flags, T-024).

    for line in new_receivables:
        r = Receivable.objects.create(location=location, customer_name=line.customer_name,
                                      customer_phone=line.customer_phone, amount=line.amount,
                                      created_on=closing.business_date, origin=Receivable.Origin.CLOSING,
                                      closing=closing, created_by=user)
        audit.log(request, "receivable.create", obj=r, location=location, after=r.snapshot(),
                  summary=f"طلب جدید {format_amount(r.amount)} ریال ({r.customer_label}) در گزارش صندوق.")

    from apps.core import pilot
    for line in payments:
        if line.receivable_id is None:
            # T-040 (owner, D-050): no earlier «وجه مانده» — never blocked. A «طلب قبلی» of exactly this amount carries the
            # payment (same accounting effect: the report's «پرداختی وجه مانده» grows); it is never an open debt.
            r = Receivable.objects.create(location=location, customer_name=(line.customer_name or "").strip()[:120],
                                          amount=line.amount, created_on=closing.business_date,
                                          origin=Receivable.Origin.LEGACY, auto_from_payment=True, created_by=user,
                                          note="ساخته‌شده برای پرداختی بدون وجه مانده‌ی ثبت‌شده (T-040)")
            audit.log(request, "receivable.create", obj=r, location=location, after=r.snapshot(),
                      summary=f"طلب قبلی {format_amount(r.amount)} ریال ({r.customer_label}) برای پرداختی بدون وجه "
                              "مانده‌ی ثبت‌شده.")
            pilot.warn(f"برای «{r.customer_label}» وجه مانده‌ی قبلی ثبت نشده بود؛ پرداختی ذخیره شد.")
        else:
            # Lock the receivable row so two simultaneous payments cannot overdraw it.
            r = (Receivable.objects.select_for_update()
                 .filter(pk=line.receivable_id, location=location, is_void=False).first())
            if r is None:
                raise BusinessError("طلب انتخاب‌شده پیدا نشد یا باطل شده است.")
            if line.amount > r.remaining:  # T-040 (D-050): a warning only, never a block (was soft, T-024)
                pilot.warn(f"مبلغ پرداختی برای «{r.customer_label}» بیشتر از مانده‌ی بدهی "
                           f"({format_amount(r.remaining)} ریال) است؛ ذخیره شد.")
        p = ReceivablePayment.objects.create(receivable=r, amount=line.amount, paid_on=closing.business_date,
                                             closing=closing, created_by=user)
        audit.log(request, "receivable_payment.create", obj=p, location=location, after=p.snapshot(),
                  summary=f"وصول {format_amount(p.amount)} ریال از طلب «{r.customer_label}»؛ "
                          f"مانده: {format_amount(r.remaining)} ریال.")

    refresh_day(request, location, closing.business_date)     # T-024: covered flags + automatic barats in step
    closing.refresh_from_db()
    if action == "closing.update" and has_person_field:
        # «پوزهای X» already used for payments to the central office cannot be reduced below the used amount
        # (checked AFTER the automatic barats follow the new rows; KEPT blocking, T-024).
        from apps.central.services import check_closing_person_amounts   # local import: avoids a cycle
        check_closing_person_amounts(closing)
    after = closing_snapshot(closing)
    audit.log(request, action, obj=closing, location=location, before=before, after=after,
              summary=f"گزارش صندوق {closing.get_shift_display()} — {jalali.format_date(closing.business_date)}")
    return closing


def closing_snapshot(closing: CashClosing) -> dict:
    amounts, totals = closing_figures(closing)
    sales = totals["sales"]
    return {"business_date": closing.business_date.isoformat(), "shift": closing.shift,
            "note": closing.note, "amounts": amounts, "sales": sales, "auto_created": closing.auto_created,
            "person_lines": [{"person": l.person.name, "amount": l.amount, "account": l.account_id}
                             for l in current_person_lines(closing)]}


# ------------------------------------------------------------------ receivables

@transaction.atomic
def void_payment(request, payment: ReceivablePayment, reason: str):
    if payment.is_void:
        raise BusinessError("این پرداخت قبلاً باطل شده است.")
    check_edit_day(request.user, payment.receivable.location, payment.paid_on)
    before = payment.snapshot()
    closing_before = closing_snapshot(payment.closing) if payment.closing_id else None
    payment.is_void, payment.voided_by, payment.voided_at, payment.void_reason = True, request.user, timezone.now(), reason
    payment.save()
    audit.log(request, "receivable_payment.void", obj=payment, location=payment.receivable.location,
              before=before, after=payment.snapshot(), summary=f"ابطال وصول {format_amount(payment.amount)} ریال. دلیل: {reason}")
    if payment.closing_id:
        audit.log(request, "closing.update", obj=payment.closing, location=payment.closing.location,
                  before=closing_before, after=closing_snapshot(payment.closing),
                  summary="به‌روزرسانی گزارش صندوق به دلیل ابطال وصول طلب.")
        refresh_shortage_alert(payment.closing.location, payment.closing.business_date)      # T-054


@transaction.atomic
def void_receivable(request, receivable: Receivable, reason: str):
    if receivable.is_void:
        raise BusinessError("این طلب قبلاً باطل شده است.")
    # A receivable from a cash closing belongs to that report's date; a legacy one to the day it was entered.
    check_edit_day(request.user, receivable.location,
                   receivable.created_on if receivable.closing_id else timezone.localtime(receivable.created_at).date())
    if receivable.payments.filter(is_void=False).exists():
        soft("این طلب پرداخت ثبت‌شده دارد. ابتدا پرداخت‌های آن را باطل کنید.")
    before = receivable.snapshot()
    closing_before = closing_snapshot(receivable.closing) if receivable.closing_id else None
    receivable.is_void, receivable.voided_by, receivable.voided_at, receivable.void_reason = True, request.user, timezone.now(), reason
    receivable.save()
    audit.log(request, "receivable.void", obj=receivable, location=receivable.location,
              before=before, after=receivable.snapshot(), summary=f"ابطال طلب «{receivable.customer_label}». دلیل: {reason}")
    if receivable.closing_id:
        audit.log(request, "closing.update", obj=receivable.closing, location=receivable.location,
                  before=closing_before, after=closing_snapshot(receivable.closing),
                  summary="به‌روزرسانی گزارش صندوق به دلیل ابطال طلب.")
        refresh_shortage_alert(receivable.location, receivable.closing.business_date)        # T-054


# ------------------------------------------------------------------ T-024: owner soft delete / restore / overrides

def _owner_only(request):
    if not request.user.is_owner:
        raise BusinessError(named("فقط مالک."))


def _owner_or_branch_writer(request, closing):
    """T-042 (owner, D-051, pilot): the owner, or the manager of the report's OWN branch for a day they may edit
    (THE ONE edit-window rule; future days = owner only)."""
    if request.user.is_owner:
        return
    if not can_edit_day(request.user, closing.location, closing.business_date):
        raise BusinessError("دسترسی حذف یا بازگردانی این گزارش را ندارید.")


def _manual_central_payments(closings):
    """Live central payments / barats made BY HAND from these reports' «پوز X» rows (not automatic barats)."""
    from apps.central.models import CentralPayment
    return CentralPayment.objects.filter(closing__in=closings, is_void=False).exclude(barat__origin="closing")


def check_no_manual_payments(closings, what):
    """KEPT blocking (T-024, finance-reviewer): a report whose «پوز X» rows already paid central by hand cannot become
    uncounted (deleted / inside «کل شیفت»), else the full report would pay central a second time."""
    n = _manual_central_payments(closings).count()
    if n:
        raise BusinessError(f"از «پوز X» این گزارش {jalali.to_fa_digits(n)} پرداخت دستی به مرکزی ثبت شده است؛ "
                            f"{what} آن را دو بار حساب می‌کند. اول آن پرداخت‌ها را در «حساب با مرکزی» باطل کنید (پرداخت به تأمین‌کننده‌ی مرکزی: {OWNER} با ✎ همان پرداخت).")


@transaction.atomic          # T-101 (item 6): was on _manual_central_payments (a query), belongs here
def void_closing(request, closing: CashClosing, reason: str):
    """T-024 (3): OWNER soft delete of a whole cash report. Nothing is removed: the report and its rows stay, count
    nowhere, and can be restored. Its automatic barats are voided by refresh_day (recreated on restore).
    T-042 (D-051): also the branch's own manager (pilot: everything shown is editable and deletable)."""
    _owner_or_branch_writer(request, closing)
    if closing.is_void:
        raise BusinessError("این گزارش قبلاً حذف شده است.")
    check_no_manual_payments([closing], "حذف")
    before = closing_snapshot(closing)
    closing.is_void, closing.voided_by, closing.voided_at = True, request.user, timezone.now()
    closing.void_reason = (reason or "").strip() or "بدون توضیح"
    closing.save(update_fields=["is_void", "voided_by", "voided_at", "void_reason"])
    refresh_day(request, closing.location, closing.business_date)
    audit.log(request, "closing.void", obj=closing, location=closing.location, before=before,
              after={**before, "is_void": True, "void_reason": closing.void_reason},
              summary=f"حذف (نرم) گزارش صندوق {closing.get_shift_display()} — "
                      f"{jalali.format_date(closing.business_date)}. دلیل: {closing.void_reason}")
    return closing


@transaction.atomic
def restore_closing(request, closing: CashClosing):
    """T-024 (3): the owner restores a soft-deleted report (refused only if another live report of the SAME shift
    and day exists — the database allows one; delete that one first). T-042: also the branch's own manager."""
    _owner_or_branch_writer(request, closing)
    if not closing.is_void:
        raise BusinessError("این گزارش حذف نشده است.")
    if CashClosing.objects.filter(location=closing.location, business_date=closing.business_date,
                                  shift=closing.shift, is_void=False).exists():
        raise BusinessError("برای همین روز و شیفت گزارش فعال دیگری هست؛ اول آن را حذف کنید، بعد این را برگردانید.")
    day_q = CashClosing.objects.filter(location=closing.location, business_date=closing.business_date, is_void=False)
    if closing.shift == FULL:
        check_no_manual_payments(day_q.filter(shift__in=SPLIT), "بازگردانی «کل شیفت» کنار")
    elif day_q.filter(shift=FULL).exists():
        check_no_manual_payments([closing], "بازگردانی کنار «کل شیفت»")
    closing.is_void, closing.voided_by, closing.voided_at, old_reason = False, None, None, closing.void_reason
    closing.void_reason = ""
    closing.save(update_fields=["is_void", "voided_by", "voided_at", "void_reason"])
    refresh_day(request, closing.location, closing.business_date)
    audit.log(request, "closing.restore", obj=closing, location=closing.location,
              before={"is_void": True, "void_reason": old_reason}, after=closing_snapshot(closing),
              summary=f"بازگردانی گزارش صندوق {closing.get_shift_display()} — {jalali.format_date(closing.business_date)}")
    return closing


@transaction.atomic
def set_override(request, closing: CashClosing, field: CashFieldDef, amount, reason: str = ""):
    """T-024 (2): the owner's manual value for a calculated figure (amount=None removes the override). The calculated
    value is kept in the row and in the audit log; earlier overrides are superseded, never deleted."""
    from .cash import closing_view                  # T-107c: the figures the owner sees (with the file's «کل فیش»)
    from .models import ClosingOverride
    _owner_only(request)
    calc_amounts, _ = closing_view(closing, calculated_only=True)
    before_amounts, _ = closing_view(closing)
    now = timezone.now()
    ClosingOverride.objects.filter(closing=closing, field=field, superseded_at__isnull=True).update(
        superseded_at=now, superseded_by=request.user)
    if amount is not None:
        ClosingOverride.objects.create(closing=closing, field=field, amount=amount,
                                       calculated=calc_amounts.get(field.code), reason=(reason or "").strip(),
                                       created_by=request.user)
    after_amounts, _ = closing_view(closing)
    refresh_shortage_alert(closing.location, closing.business_date)                          # T-054
    audit.log(request, "closing.override" if amount is not None else "closing.override_clear", obj=closing,
              location=closing.location,
              before={"field": field.code, "value": before_amounts.get(field.code),
                      "calculated": calc_amounts.get(field.code)},
              after={"field": field.code, "value": after_amounts.get(field.code), "reason": reason},
              summary=f"مقدار مالک برای «{field.label}» در گزارش {closing.get_shift_display()} "
                      f"{jalali.format_date(closing.business_date)}: "
                      f"{'برداشته شد' if amount is None else format_amount(amount) + ' ریال'}")


# ------------------------------------------------------------------ T-037: hard delete of an expense (owner decision)
# (Superseded 1405/10/04 (2026-12-25), T-090 / D-106: the hard delete (rows erased; managers could delete, D-047 /
#  D-048 / D-051) is REMOVED. The owner's «حذف مالک» (apps.owner.delete) voids the records, hides them from every list
#  and can be restored; owner only. can_hard_delete_expense / expense_delete_message / hard_delete_expense are gone;
#  the preview below is still the one list of what goes with an expense.)

def expense_delete_preview(expense):
    """T-037 (owner, D-047): everything that leaves accounting with `expense`: the central payments made from it
    («پرداخت به مرکزی», plain or created by the payment) and the supplier barats of the expense or of those payments
    (a barat and its central payment are one document). Read only."""
    from apps.central.models import CentralPayment
    from apps.parties.models import Barat
    payments = {p.pk: p for p in CentralPayment.objects.filter(expense=expense)}
    barats = {b.pk: b for b in Barat.objects.filter(expense=expense).select_related("central_payment", "account")}
    for b in list(barats.values()):
        payments.setdefault(b.central_payment_id, b.central_payment)
    for b in Barat.objects.filter(central_payment_id__in=list(payments)).select_related("account"):
        barats.setdefault(b.pk, b)
    return {"payments": sorted(payments.values(), key=lambda p: p.pk),
            "barats": sorted(barats.values(), key=lambda b: b.pk)}



# ------------------------------------------------------------------ T-066 (owner, D-086): cash-report day tools
# «انتقال ستون»: the saved report of one column (ناهار / شام / جمع) moves to another column in one click — the SAME
# records (fields, «پوز X» rows, «وجه مانده», automatic barats) only change column; nothing is retyped or copied, so
# nothing is counted twice. Target column already saved = the two swap. Undo = the same move back.
# «پاک کردن این روز»: every live report of the day is soft-deleted (void_closing, logged) and can be brought back.
# Nothing is stored as a running total, so the chain of later days follows on read.

class CashDay:
    """The audit-log object of one branch cash day (no database row): «ثبت نهایی», «پاک کردن این روز»."""

    def __init__(self, day):
        self.pk = day.isoformat()


def _has_lines(closing):
    return (Receivable.objects.filter(closing=closing, is_void=False).exists()
            or ReceivablePayment.objects.filter(closing=closing, is_void=False).exists())


@transaction.atomic
def move_cash_column(request, location, day, src, dst):
    """Moves the live report of column `src` to column `dst` (CashClosing.Shift values); a live report in `dst` moves
    to `src` (swap). Refused when the result would hide money: a «وجه مانده» / manual central payment on a shift
    report that ends up inside a «کل شیفت» (covered reports count nowhere)."""
    shifts = CashClosing.Shift
    if src not in shifts.values or dst not in shifts.values or src == dst:
        raise BusinessError("ستون نامعتبر است.")
    type(location).objects.select_for_update().filter(pk=location.pk).first()
    by = {c.shift: c for c in CashClosing.objects.select_for_update().filter(location=location, business_date=day,
                                                                             is_void=False)}
    if src not in by:
        raise BusinessError(f"ستون «{COLUMN_LABELS[src]}» گزارش ثبت‌شده ندارد؛ چیزی برای انتقال نیست.")
    a, b = by[src], by.get(dst)
    for c in (a, b):
        if c is not None:
            _owner_or_branch_writer(request, c)
    after = {s: c for s, c in by.items() if c not in (a, b)}
    after[dst] = a
    if b is not None:
        after[src] = b
    has_full = FULL in after
    for s, c in after.items():
        if has_full and s in SPLIT and not c.covered:      # it will be inside «کل شیفت»: none of its money counts
            if _has_lines(c):
                raise BusinessError(f"گزارش ستون «{COLUMN_LABELS[s]}» وجه مانده / پرداختی دارد و کنار «جمع» داخل آن "
                                    "حساب نمی‌شود؛ اول آن را به ستون «جمع» ببرید یا وجه مانده را جابه‌جا کنید.")
            check_no_manual_payments([c], "انتقال ستون")
    moved = [(a, src, dst)] + ([(b, dst, src)] if b is not None else [])
    CashClosing.objects.filter(pk=a.pk).update(shift=0)        # free the unique (day, shift) slot for a swap
    if b is not None:
        CashClosing.objects.filter(pk=b.pk).update(shift=src, updated_by=request.user, updated_at=timezone.now())
    CashClosing.objects.filter(pk=a.pk).update(shift=dst, updated_by=request.user, updated_at=timezone.now())
    refresh_day(request, location, day)
    what = "جابه‌جا شد" if b is not None else "منتقل شد"
    for c, old, new in moved:
        c.refresh_from_db()
        audit.log(request, "cash.move_column", obj=c, location=location, before={"shift": old}, after={"shift": new},
                  summary=f"گزارش صندوق {jalali.format_date(day)}: ستون «{COLUMN_LABELS[old]}» به «{COLUMN_LABELS[new]}» "
                          f"{what} (همان رکوردها، بدون تغییر مبلغ)")
    return b is not None


COLUMN_LABELS = {CashClosing.Shift.FIRST: "ناهار", CashClosing.Shift.SECOND: "شام", FULL: "جمع"}


@transaction.atomic
def clear_cash_day(request, location, day, reason=""):
    """«پاک کردن این روز»: every live report of the day soft-deleted through void_closing (one transaction: all or
    none), plus one day-level audit row listing them so «برگشت» can restore exactly these."""
    closings = list(CashClosing.objects.filter(location=location, business_date=day, is_void=False).order_by("shift"))
    if not closings:
        raise BusinessError("برای این روز گزارشی نیست؛ چیزی پاک نشد.")
    why = "پاک کردن این روز" + (f": {reason.strip()}" if (reason or "").strip() else "")
    for c in closings:
        void_closing(request, c, why[:300])
    audit.log(request, "cash.clear_day", obj=CashDay(day), location=location,
              before={"closings": [c.pk for c in closings]}, after={"date": day.isoformat(), "cleared": [c.pk for c in closings]},
              summary=f"پاک کردن گزارش صندوق {jalali.format_date(day)} ({jalali.to_fa_digits(len(closings))} ستون) — "
                      "قابل برگشت")
    return len(closings)


def cleared_closings(location, day):
    """The reports of the day's latest «پاک کردن این روز» that are still deleted ([] = nothing to bring back)."""
    from apps.core.models import AuditLog
    log = (AuditLog.objects.filter(location=location, action="cash.clear_day", object_type="CashDay",
                                   object_id=day.isoformat()).order_by("-created_at", "-id").first())
    if log is None:
        return []
    # finance-reviewer WARN: once undone, that clear is finished; and only reports deleted BY the clear come back
    if AuditLog.objects.filter(location=location, action="cash.clear_day_undo", object_type="CashDay",
                               object_id=day.isoformat(), id__gt=log.id).exists():
        return []
    ids = (log.after or {}).get("cleared") or []
    return list(CashClosing.objects.filter(pk__in=ids, location=location, is_void=True,
                                           void_reason__startswith="پاک کردن این روز").order_by("shift"))


@transaction.atomic
def undo_clear_cash_day(request, location, day):
    """«برگشت»: restores the reports of the latest «پاک کردن این روز» (restore_closing: refused if that column has a
    new live report — delete it first)."""
    closings = cleared_closings(location, day)
    if not closings:
        raise BusinessError("چیزی برای برگرداندن نیست.")
    for c in closings:
        restore_closing(request, c)
    audit.log(request, "cash.clear_day_undo", obj=CashDay(day), location=location,
              after={"date": day.isoformat(), "restored": [c.pk for c in closings]},
              summary=f"برگشت پاک کردن گزارش صندوق {jalali.format_date(day)}")
    return len(closings)


# ------------------------------------------------------------------ T-068 (owner, D-089): «مصرف ذغال»
CHARCOAL_MAX_KG = Decimal("9999.99")
CHARCOAL_FIELDS = (("lunch_kg", "ناهار"), ("dinner_kg", "شام"), ("total_kg", "جمع کل"))


def parse_kg(raw):
    """«۱۲٫۵» / «12.5» / «12/5» / «12,5» → Decimal('12.5'); empty → None; refuses negatives / > 9999.99 / > 2 decimals."""
    s = jalali.to_ascii_digits(str(raw or "")).strip().replace("٫", ".").replace("/", ".").replace(",", ".").replace("،", ".")
    if not s:
        return None
    try:
        v = Decimal(s)
    except InvalidOperation:
        raise BusinessError("عدد کیلو نامعتبر است (مثلاً ۱۲ یا ۱۲٫۵).")
    if not v.is_finite() or v < 0:
        raise BusinessError("مصرف ذغال نمی‌تواند منفی باشد.")
    if v > CHARCOAL_MAX_KG:
        raise BusinessError("مصرف ذغال بیشتر از ۹۹۹۹ کیلو نمی‌شود.")
    if v != v.quantize(Decimal("0.01")):
        raise BusinessError("حداکثر دو رقم اعشار.")
    return v


def charcoal_complete(lunch, dinner, total):
    """THE ONE rule: جمع کل = ناهار + شام. Two of three entered → the third is calculated; all three must agree.
    Returns (lunch, dinner, total); fewer than two entered → returned as entered (nothing guessed)."""
    known = [v is not None for v in (lunch, dinner, total)]
    if sum(known) == 2:
        if total is None:
            total = lunch + dinner
        elif lunch is None:
            lunch = total - dinner
        else:
            dinner = total - lunch
        if lunch < 0 or dinner < 0:
            raise BusinessError("مصرف ذغال: جمع کل از ناهار یا شام کمتر است.")
    elif sum(known) == 3 and lunch + dinner != total:
        raise BusinessError("مصرف ذغال: جمع کل باید برابر ناهار + شام باشد (یکی را خالی بگذارید تا خودکار حساب شود).")
    return lunch, dinner, total


CHARCOAL_UNITS = {"kg": ("کیلوگرم", Decimal("1")), "halab": ("حلب", Decimal("3.5"))}   # T-072 (owner): 1 حلب = 3.5 kg


def to_kg(value, unit):
    """T-072 (owner): a typed value in `unit` → kilograms, rounded to 2 decimals (owner: 4.375 → 4.38). None stays None."""
    if value is None:
        return None
    from decimal import ROUND_HALF_UP
    kg = (value * CHARCOAL_UNITS[unit][1]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if kg > CHARCOAL_MAX_KG:
        raise BusinessError("مصرف ذغال بیشتر از ۹۹۹۹ کیلو نمی‌شود.")
    return kg


def charcoal_unit(post):
    """The unit chosen beside the row (cc_unit): «kg» (default) or «halab»."""
    u = (post.get("cc_unit") or "kg").strip()
    return u if u in CHARCOAL_UNITS else "kg"


def charcoal_from_post(post):
    """Parsed and completed values of the cash form (cc_1 / cc_2 / cc_3), ALWAYS in kilograms. Raises BusinessError.
    T-072 (owner): the values may be typed in «حلب» (cc_unit=halab; 1 حلب = 3.5 kg): the agreement جمع = ناهار + شام is
    checked in the typed unit, the typed values are converted to kg (2 decimals), a missing one is calculated in kg
    from the converted ones, and with both shifts known the total is their kg sum (so the stored rule stays exact)."""
    unit = charcoal_unit(post)
    vals = []
    for i, (_, label) in enumerate(CHARCOAL_FIELDS, start=1):
        try:
            vals.append(parse_kg(post.get(f"cc_{i}")))
        except BusinessError as e:
            raise BusinessError(f"مصرف ذغال ({label}): {e}")
    if unit == "kg":
        return charcoal_complete(*vals)
    lunch, dinner, total = charcoal_complete(*vals)          # checked in the typed unit

    def kg(v, i):
        try:
            return to_kg(v, unit)
        except BusinessError as e:
            raise BusinessError(f"مصرف ذغال ({CHARCOAL_FIELDS[i][1]}): {e}")
    typed = sum(v is not None for v in vals)
    if typed == 2:                                           # the typed two converted, the third from them (kg)
        out = charcoal_complete(*(kg(v, i) for i, v in enumerate(vals)))
    else:
        lunch, dinner = kg(lunch, 0), kg(dinner, 1)
        out = (lunch, dinner, lunch + dinner) if lunch is not None and dinner is not None else             (lunch, dinner, kg(total, 2))
    if out[2] is not None and out[2] > CHARCOAL_MAX_KG:      # finance-reviewer WARN: the kg total too
        raise BusinessError("مصرف ذغال (جمع کل): بیشتر از ۹۹۹۹ کیلو نمی‌شود.")
    return out


def charcoal_of(location, day):
    from .models import CharcoalUsage
    return CharcoalUsage.objects.filter(location=location, business_date=day).first()


@transaction.atomic
def save_charcoal(request, location, day, values, unit="kg") -> bool:
    """Creates / updates the day's «مصرف ذغال» (never touches money). True = something changed. Audited before/after."""
    from .models import CharcoalUsage
    lunch, dinner, total = values
    row = CharcoalUsage.objects.select_for_update().filter(location=location, business_date=day).first()
    if row is None:
        if lunch is None and dinner is None and total is None:
            return False
        row = CharcoalUsage(location=location, business_date=day, created_by=request.user)
        before = None
    else:
        if row.values() == (lunch, dinner, total):
            return False
        before = row.snapshot()
        row.updated_by, row.updated_at = request.user, timezone.now()
    check_edit_day(request.user, location, day)        # only when something changes (an unchanged save: no warning)
    row.lunch_kg, row.dinner_kg, row.total_kg = lunch, dinner, total
    row.save()
    after = row.snapshot()
    txt = " / ".join(f"{label} {jalali.to_fa_digits(after[f]) if after[f] is not None else '—'}" for f, label in CHARCOAL_FIELDS)
    audit.log(request, "charcoal.save", obj=row, location=location, before=before, after=after,
              summary=f"مصرف ذغال {jalali.format_date(day)} (کیلو): {txt}"
                      + (f" — وارد شده به {CHARCOAL_UNITS[unit][0]}" if unit != "kg" else ""))   # T-072
    return True


# ------------------------------------------------------------------ T-100: «توضیحات» of one night's cash report

def cash_note(location, day):
    """The live «توضیحات» of the day, or None. Display only (no calculation reads it)."""
    from .models import CashDayNote
    return CashDayNote.objects.filter(location=location, business_date=day, superseded_at__isnull=True).first()


def sees_cash_note(user) -> bool:
    """T-100 (owner): the branch (its manager), the owner and the partners. Not the accountant (not named by the owner)."""
    return not getattr(user, "is_accountant", False)


@transaction.atomic
def save_cash_note(request, location, day, text):
    """Optional, never required, no effect on any amount. Same writers and day rule as the cash report itself
    (check_edit_day). An unchanged text writes nothing; a change keeps the old version (superseded) and is audited."""
    from apps.core.db import lock_location
    from .models import CashDayNote
    text = (text or "").strip()
    if len(text) > CashDayNote.TEXT_MAX:
        raise BusinessError("توضیحات حداکثر ۱۰۰۰ نویسه است.")
    check_edit_day(request.user, location, day)
    lock_location(location)
    old = cash_note(location, day)
    if (old.text if old else "") == text:
        return old
    before = old.snapshot() if old else None
    if old is not None:
        old.superseded_at = timezone.now()
        old.save(update_fields=["superseded_at"])
    note = CashDayNote.objects.create(location=location, business_date=day, text=text, created_by=request.user)
    audit.log(request, "cash_note.save", obj=note, location=location, before=before, after=note.snapshot(),
              summary=f"توضیحات گزارش صندوق {jalali.format_input(day)}: {text[:80] or '(خالی)'}")
    return note
