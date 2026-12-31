"""T-106 part 4 (owner, D-124): «اصلاح حقوق ماه‌های قبل» — people whose EARLIER months are already wrong because a
salary change before T-106 recalculated every month (Employee.monthly_salary had no history).

NOTHING is repaired by itself (not in a migration, a command or on opening a page). This module only READS:
- the salary history the edit log gives: AuditLog rows with object_type «Employee» and action employee.create /
  employee.update / owner.record_edit hold `monthly_salary` in `before` / `after`; only rows where the two differ count.
  The month of a change = the Jalali month of created_at in Asia/Tehran; the last change of a month wins. None → an
  amount with no earlier amount = the first entry («از ابتدا»), not a change;
- which earlier WORKED months (before the current month, outside «شروع از این موجودی») get another salary from that
  log than the one used now (services.salary_for).
The owner decides per person (one at a time, after a preview); only then services.correct_salary_history writes the
history rows. A decided person comes back only when a NEW difference appears (SalaryReview)."""
import hashlib
import json
from dataclasses import dataclass, field
from datetime import date

from django.db import transaction
from django.db.models import BooleanField, Case, F, When
from django.db.models.fields.json import KT
from django.utils import timezone

from apps.branch.models import Expense
from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.core.models import AuditLog
from apps.core.money import format_amount
from apps.core.names import named
from . import services as ps
from .models import Employee, SalaryRate, SalaryReview

LOG_ACTIONS = ("employee.create", "employee.update", "owner.record_edit")
MISSING = object()


@dataclass
class LogChange:
    log_id: int
    at: object                    # aware datetime
    key: date | None              # None = «از ابتدا» (the first entry)
    old: int | None
    new: int | None
    who: str

    @property
    def month_label(self):
        return "از ابتدا" if self.key is None else ps.month_label(*ps.month_of(self.key))


def _salary(v):
    return None if v in (None, "", "null") else int(v)        # SQLite gives a stored JSON null as the text «null»


def _logs_by_employee(employee_ids=None):
    """{employee id (text): [(log id, time, salary before, salary after, who)]} oldest first. T-109: the database gives
    only the rows whose `after` holds a salary that differs from `before`, and only that one field of them (the edit log
    is long and never shortened); log_changes keeps the exact rule."""
    qs = AuditLog.objects.filter(object_type="Employee", action__in=LOG_ACTIONS, after__has_key="monthly_salary")
    if employee_ids is not None:
        qs = qs.filter(object_id__in=[str(i) for i in employee_ids])
    qs = qs.annotate(old_salary=KT("before__monthly_salary"), new_salary=KT("after__monthly_salary")).annotate(
        same=Case(When(old_salary=F("new_salary"), then=True), default=False, output_field=BooleanField())).filter(same=False)
    out = {}
    for pk, oid, at, old, new, who in qs.order_by("created_at", "id").values_list(
            "id", "object_id", "created_at", "old_salary", "new_salary", "actor_username"):
        out.setdefault(oid, []).append((pk, at, _salary(old), _salary(new), who))
    return out


def log_changes(employee, rows=None) -> list[LogChange]:
    """The salary changes the edit log gives for one person, oldest first (see the module docstring)."""
    if rows is None:
        rows = _logs_by_employee([employee.pk]).get(str(employee.pk), [])
    out, seen_amount = [], False
    for log_id, at, old, new, who in rows:
        if old == new:
            continue
        local = timezone.localtime(at)
        if old is None and not seen_amount:
            key = None                                   # the first entry: «از ابتدا»
        else:
            key = jalali.month_start(local.date())
        out.append(LogChange(log_id, at, key, old, new, who or ""))
        if new is not None or old is not None:
            seen_amount = True
    return out


def log_plan(changes) -> dict:
    """{key: amount} the log gives: «از ابتدا» = the first amount, then each change month (last change wins)."""
    plan = {}
    for c in changes:
        if c.key is not None and None not in plan:
            plan[None] = c.old                           # the log starts with an amount already there
        plan[c.key] = c.new
    return plan


class _Rate:
    """A history row in memory (for the log's view and the preview; never saved)."""

    def __init__(self, key, amount):
        self.from_month, self.amount = key, amount


def as_rates(plan):
    return [_Rate(k, v) for k, v in plan.items()]


def worked_months(employee, today=None, with_current=False):
    """Earlier months (before the current month) the person worked in, outside «شروع از این موجودی», oldest first.
    with_current: the current month too (the preview must show every month a correction changes)."""
    today = today or timezone.localdate()
    periods = list(employee.periods.all())
    if not periods:
        return []
    cur = ps.month_of(today)
    op = ps.current_opening(employee)
    opening = ps.month_of(op.start_date) if op is not None else None
    m, out = ps.month_of(min(p.start_date for p in periods)), []
    while m < cur or (with_current and m == cur):
        if (opening is None or m >= opening) and ps.worked_days(employee, *m) > 0:
            out.append(m)
        m = ps.shift_month(*m, 1)
    return out


def differences(employee, changes=None, today=None, rates=None):
    """[(month, log amount, used amount)] for the earlier worked months where the log gives another salary."""
    changes = log_changes(employee) if changes is None else changes
    if not any(c.key is not None for c in changes):
        return []
    log_rates = as_rates(log_plan(changes))
    rates = ps.salary_rates(employee) if rates is None else rates
    out = []
    for m in worked_months(employee, today):
        a, b = ps.salary_for(employee, *m, rates=log_rates), ps.salary_for(employee, *m, rates=rates)
        if a != b:
            out.append((m, a, b))
    return out


def _decided(employee):
    """The (month, log amount, used amount) triples the owner already decided on (all reviews of the person)."""
    done = set()
    for r in SalaryReview.objects.filter(employee=employee):
        for item in (r.rows or {}).get("diffs", []):
            done.add((tuple(item[0]), item[1], item[2]))
    return done


def open_differences(employee, changes=None, today=None):
    decided = _decided(employee)
    return [d for d in differences(employee, changes, today) if (d[0], d[1], d[2]) not in decided]


def waiting(today=None):
    """«منتظر شما»: every person with an open difference (all branches + central). Reads only."""
    logs = _logs_by_employee()
    out = []
    ids = []
    for oid, rows in logs.items():
        ch = log_changes(None, rows)
        if any(c.key is not None for c in ch):
            ids.append(int(oid))
    for e in (Employee.objects.filter(pk__in=ids).select_related("location")
              .prefetch_related("salary_rates", "periods", "openings")):
        diffs = open_differences(e, log_changes(e, logs.get(str(e.pk), [])), today)
        if diffs:
            out.append((e, diffs))
    out.sort(key=lambda x: (x[0].location_id, x[0].last_name, x[0].first_name, x[0].pk))
    return out


def waiting_count(today=None) -> int:
    return len(waiting(today))


# ------------------------------------------------------------------ the person's page: rows, preview, confirm

class StalePreview(BusinessError):
    """The data changed since the preview: show it again, write nothing."""


@dataclass
class Row:
    key: date | None
    log_amount: object            # MISSING when the log has nothing for this key
    current: object               # MISSING when no history row exists
    amount: int | None            # the value in the form (prefilled)
    newer: bool = False           # an existing row of a normal salary change made after the log's change

    @property
    def name(self):
        return "start" if self.key is None else self.key.isoformat()

    @property
    def label(self):
        return "از ابتدا" if self.key is None else f"از {ps.month_label(*ps.month_of(self.key))}"


def form_rows(employee, changes):
    """The editable history rows: «از ابتدا», every change month of the log and every existing row (up to this month).
    Prefill = the log's amount, only while a difference is OPEN; a row written by a NEWER normal salary change or by an
    earlier correction keeps its own amount. Nothing open (decided, or opened from the person) = the stored rows."""
    plan = log_plan(changes) if open_differences(employee, changes) else {}
    current = {r.from_month: r for r in ps.salary_rates(employee)}
    keys = set(plan) | set(current) | {None}
    month_now = ps.salary_month_start()
    rows = []
    for k in sorted(keys, key=lambda k: (k is not None, k or date.min)):
        if k is not None and k > month_now:
            continue
        cur = current.get(k)
        newer = cur is not None and cur.source == SalaryRate.Source.ENTRY     # written by set_salary (after T-106)
        corrected = cur is not None and cur.source == SalaryRate.Source.CORRECTION
        if newer or corrected or k not in plan:
            amount = cur.amount if cur is not None else None
        else:
            amount = plan[k]
        rows.append(Row(k, plan.get(k, MISSING), cur.amount if cur is not None else MISSING, amount, newer))
    return rows


def parse_rows(employee, post, changes):
    """{key: amount} from the posted form (amounts as typed; empty = «ثبت نشده»); plus the optional added month."""
    from apps.core.money import parse_amount
    out = {}
    rows = form_rows(employee, changes)
    if {k for k in post if k.startswith("amount_")} - {f"amount_{r.name}" for r in rows}:
        # finance-reviewer WARN: a typed amount is never dropped silently (decided in another tab meanwhile)
        raise BusinessError("این صفحه قدیمی شده است؛ مبلغ‌های تازه را ببینید و دوباره پیش‌نمایش بگیرید.")
    for r in rows:
        if f"amount_{r.name}" not in post:
            # finance-reviewer BLOCKER: the row appeared AFTER the form was opened (e.g. a normal salary change in another
            # tab). It keeps its stored amount; only a field that was there and is empty means «ثبت نشده».
            if r.current is not MISSING:
                out[r.key] = r.current
            continue
        amount = _amount(post[f"amount_{r.name}"].strip(), parse_amount)
        if f"orig_{r.name}" in post and post[f"orig_{r.name}"].strip() != ("" if r.amount is None else str(r.amount)) \
                and _same(post[f"amount_{r.name}"], post[f"orig_{r.name}"]):
            # T-107a part 4: a field the owner did not touch follows the stored row (changed in another tab meanwhile);
            # the old amount is never put back by a second confirm
            amount = r.amount
        if amount is None and r.key is None and r.current is MISSING:
            continue                                     # no «از ابتدا» row and none typed: nothing to write
        out[r.key] = amount
    add_m, add_a = (post.get("add_month") or "").strip(), (post.get("add_amount") or "").strip()
    if add_m and add_a:
        ym = ps.parse_month(add_m)
        if ym is None:
            raise BusinessError("ماه اضافه‌شده معتبر نیست.")
        key = ps.month_bounds(*ym)[0]
        if key > ps.salary_month_start():
            raise BusinessError("ماه حقوق نمی‌تواند بعد از ماه جاری باشد.")
        out[key] = _amount(add_a, parse_amount)
    return out


def _same(a, b) -> bool:
    from apps.core.money import parse_amount

    def rial(v):
        return parse_amount(v) if v.strip() else None
    try:
        return rial(a) == rial(b)
    except ValueError:
        return False


def _amount(raw, parse_amount):
    if not raw:
        return None
    try:
        v = parse_amount(raw)
    except (ValueError, TypeError):
        raise BusinessError("مبلغ حقوق را درست وارد کنید (فقط عدد).")
    if v is None or v <= 0:
        raise BusinessError("حقوق ماهانه باید بیشتر از صفر باشد (یا خالی بماند).")
    return v


@dataclass
class MonthPreview:
    month: tuple
    now: object                   # MonthSalary with the current history
    after: object                 # MonthSalary with the proposed history
    payments: list = field(default_factory=list)

    @property
    def label(self):
        return ps.month_label(*self.month)


def preview(employee, proposed: dict, changes, today=None):
    """Months whose salary changes with `proposed` ({key: amount}) — figures now and after; the payments of that month
    recorded AFTER the salary change (shown only, never changed). Writes nothing."""
    today = today or timezone.localdate()
    current = ps.salary_rates(employee)
    merged = {r.from_month: r.amount for r in current}
    merged.update(proposed)
    after_rates = as_rates(merged)
    out = []
    for m in worked_months(employee, today, with_current=True):
        if ps.salary_for(employee, *m, rates=current) == ps.salary_for(employee, *m, rates=after_rates):
            continue
        now = ps.month_salary(employee, *m, today=today, rates=current)
        after = ps.month_salary(employee, *m, today=today, rates=after_rates)
        since = next((c.at for c in changes if c.key is not None and c.key > ps.month_bounds(*m)[0]), None)
        pays = [x for x in now.expenses if not x.is_void and since is not None and x.created_at > since]
        out.append(MonthPreview(m, now, after, pays))
    return out


def current_change(employee, proposed: dict):
    """(now, after) of the CURRENT salary when the correction changes it, else None — shown in the preview also when no
    worked month changes (e.g. a person without a hire date)."""
    merged = {r.from_month: r.amount for r in ps.salary_rates(employee)}
    now = ps.salary_for(employee, *ps.month_of(timezone.localdate()), rates=as_rates(merged))
    merged.update(proposed)
    after = ps.salary_for(employee, *ps.month_of(timezone.localdate()), rates=as_rates(merged))
    return None if now == after else (now, after)


def token(employee, proposed, choice, months, changes):
    """A fingerprint of everything the preview showed; the confirmation is refused when it changed since."""
    data = {
        "rates": sorted([[r.pk, str(r.from_month), r.amount, str(r.updated_at)] for r in ps.salary_rates(employee)]),
        "log": [c.log_id for c in changes],
        "proposed": sorted([[str(k), v] for k, v in proposed.items()]),
        "choice": choice,
        "months": [[list(p.month), p.now.payable, p.now.remaining, p.after.payable, p.after.remaining,
                    sorted(x.pk for x in p.now.expenses)] for p in months],
    }
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


@transaction.atomic
def confirm(request, *, employee, choice, proposed, preview_token):
    """The owner's decision for ONE person (after the preview). «apply» writes only the history rows that differ
    (services.correct_salary_history); «keep» writes nothing but the decision. Both are audited; the decided
    differences do not come back. Returns the SalaryReview."""
    if not request.user.is_owner:
        raise BusinessError(named("اصلاح حقوق ماه‌های قبل فقط کار مالک است."))
    if choice not in SalaryReview.Choice.values:
        raise BusinessError("یکی از دو گزینه را انتخاب کنید.")
    employee = Employee.objects.select_for_update().get(pk=employee.pk)     # everything below read fresh, under the lock
    changes = log_changes(employee)
    # finance-reviewer WARN: the preview token is checked HERE too (under the lock), not only in the view
    if preview_token != token(employee, proposed, choice, preview(employee, proposed, changes), changes):
        raise StalePreview("از زمان پیش‌نمایش داده‌ها تغییر کرده است؛ پیش‌نمایش تازه را ببینید و دوباره تأیید کنید.")
    before = [r.snapshot() for r in ps.salary_rates(employee)]
    written = []
    if choice == SalaryReview.Choice.APPLY:
        written = ps.correct_salary_history(request, employee=employee, rows=proposed)
    employee = Employee.objects.get(pk=employee.pk)
    diffs = differences(employee, changes)
    review = SalaryReview.objects.create(
        employee=employee, choice=choice, fingerprint=",".join(str(c.log_id) for c in changes),
        rows={"diffs": [[list(m), a, b] for m, a, b in diffs],
              "written": [[str(k) if k else None, (b or {}).get("amount"), a["amount"]] for k, b, a in written]},
        created_by=request.user)
    after = [r.snapshot() for r in ps.salary_rates(employee)]
    text = "؛ ".join(f"{'از ابتدا' if k is None else 'از ' + ps.month_label(*ps.month_of(k))}: "
                     f"{_fmt((b or {}).get('amount'))} → {_fmt(a['amount'])}" for k, b, a in written)
    audit.log(request, "salary_fix.apply" if choice == SalaryReview.Choice.APPLY else "salary_fix.keep", obj=review,
              location=employee.location, before={"rates": before}, after={"rates": after, "review": review.snapshot()},
              summary=(f"اصلاح حقوق ماه‌های قبل «{employee.full_name}»: " + (text or "بدون تغییر ردیف")
                       if choice == SalaryReview.Choice.APPLY else
                       f"اصلاح حقوق ماه‌های قبل «{employee.full_name}»: همین بماند (تغییر، اصلاح اشتباه بود)"))
    return review


def _fmt(v):
    return "ثبت نشده" if v is None else format_amount(v)
