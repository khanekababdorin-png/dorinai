"""
T-029 (owner, ui-redesign-v2.md §2.2): the «کارت‌ها» pages — one page per card (main source), laid out like the paper
forms docs/forms/card-gf.jpg / card-bh-ah.jpg:

    TOP     the entry forms: expense (mandatory category), supplier payment, exit
    MIDDLE  every entry of the day stays listed in the same box, each with ✎ ویرایش (never hidden)
    BELOW   the computed summary (finance.services.card_day): total outflow, last night's real balance, inflow,
            computed balance, real balance (entered here), surplus / shortage
    UNDER   the past days (balance only)

NO new money rule: figures come from finance.services (card_day / card_balance), and every write goes through the
existing services: the expense steps of branch.views.expense_create, parties.services.pay_supplier,
finance.services.save_exit and save_real_balance. A record is shown once and counted once.
"""
from dataclasses import dataclass
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from apps.branch import services as branch_services
from apps.branch.models import Expense, PaymentSource
from apps.core import audit, once
from apps.core.db import lock_location
from apps.core.money import format_amount
from apps.core.names import OWNER
from . import services
from .models import SourceExit

PAST_DAYS = 30


def card_sources(location):
    """The branch's cards: its main sources (POS / deposit / cash), active ones and deactivated ones with history."""
    return [s for s in services.sources_of(location) if s.kind != PaymentSource.Kind.OTHER]


@dataclass
class Entry:
    kind: str            # expense / exit / supplier
    category: str
    subject: str
    amount: int
    note: str = ""
    badge: str = ""
    edit_url: str = ""
    void_url: str = ""
    owner_key: str = ""   # owner pencil (record_edit key)
    obj: object = None
    by: str = ""          # T-036: who recorded it (shown on every row)
    review: str = ""      # T-036: exit review status label (pending until the owner decides)
    review_kind: str = "" # pending / good / bad (colour only)
    warned: bool = False  # T-104 part 3e: saved in spite of a warning (core.prewarn)


def _with_next(url, nxt):
    from urllib.parse import quote
    return f"{url}?next={quote(nxt)}" if url else ""


def entries(location, source, day, back, user=None):
    """Every outflow of the card on `day`, in entry order. `back` = this page (the edit pages return to it).
    T-074 (D-093): exits only as `user` may see them (finance.services.exit_scope): the others as ONE row «خروج درین»
    (manager «فقط خودش») or not at all (manager «هیچ»). The card's totals are unchanged (they include every exit)."""
    from apps.parties.models import Barat, CounterpartyEntry
    from apps.personnel.services import staff_payment_title        # T-053: name + type + salary month
    code = location.code
    out = []
    expenses = (Expense.objects.filter(payment_source=source, expense_date=day, is_void=False)
                .select_related("created_by", "employee__location").order_by("expense_time", "id"))
    barats = {b.expense_id: b for b in Barat.objects.filter(expense__in=expenses, is_void=False)}
    auto = set(Expense.objects.filter(pk__in=[e.pk for e in expenses], central_payments__auto_expense=True,
                                      central_payments__is_void=False).values_list("pk", flat=True))
    for e in expenses:
        b = barats.get(e.pk)
        if b is not None:      # «پرداخت به تأمین‌کننده‌ی مرکزی»: expense + barat + central payment = one document
            # T-101 (D-119): the normal ✎ and void like every other row (date, amount, card, note); the barat and the
            # central payment follow (central.services.sync_auto_payment). The supplier: void + new entry.
            out.append(Entry("expense", e.category or "پرداخت به تأمین‌کننده", e.description, e.amount, e.source_note,
                             badge="تسویه مرکزی", obj=e,   # T-090: the owner's 🗑 deletes the whole document
                             edit_url=_with_next(reverse("branch:expense_edit", args=[code, e.pk]), back),
                             void_url=_with_next(reverse("branch:expense_void", args=[code, e.pk]), back),
                             owner_key="expense", by=e.created_by.label))
            continue
        central_staff = e.employee_id is not None and e.employee.is_central     # T-049 (D-058)
        staff_title = staff_payment_title(e)
        out.append(Entry("expense", e.category, staff_title or e.description, e.amount, e.source_note,
                         badge="پرداخت به مرکزی" if e.pk in auto else ("پرسنل مرکزی — از بدهی به مرکزی کم شد"
                                                                     if central_staff else ""),
                         edit_url=_with_next(reverse("branch:staff_payment" if staff_title else "branch:expense_edit",
                                                     args=[code, e.pk]), back),      # T-107a: the staff payment's page
                         void_url=_with_next(reverse("branch:expense_void", args=[code, e.pk]), back),
                         owner_key="expense", obj=e, by=e.created_by.label))
    day_exits = SourceExit.objects.filter(source=source, exit_date=day, is_void=False)
    for x in (services.visible_exits(user, day_exits).select_related("created_by", "review").order_by("id")):
        rv = getattr(x, "review", None)
        review, review_kind = _exit_review_label(rv)
        out.append(Entry("exit", "خروج", x.get_title_display(), x.amount, x.note, by=x.created_by.label,
                         review=review, review_kind=review_kind,
                         edit_url=_with_next(reverse("finance:exit_edit", args=[code, x.pk]), back),
                         void_url=_with_next(reverse("finance:exit_void", args=[code, x.pk]), back),
                         owner_key="source_exit", obj=x))
    hidden = services.hidden_exits_total(user, day_exits)
    if hidden:
        out.append(Entry("exit_total", "خروج", services.exits_total_label(user), hidden))
    for p in (CounterpartyEntry.objects.filter(payment_source=source, entry_date=day, is_void=False,
                                               kind=CounterpartyEntry.Kind.PAYMENT)
              .select_related("counterparty", "created_by").order_by("id")):
        out.append(Entry("supplier", "پرداخت به تأمین‌کننده", p.counterparty.name, p.amount, p.description,
                         by=p.created_by.label,
                         edit_url=_with_next(reverse("parties:supplier_entry_edit", args=[code, p.pk]), back),
                         void_url=_with_next(reverse("parties:supplier_entry_void", args=[code, p.pk]), back),
                         owner_key="counterparty_entry", obj=p))
    # T-104 part 3e (D-123): the small mark of a record saved in spite of a warning (core.prewarn, read live)
    from apps.core import prewarn
    marked = {}
    for e in out:
        o = getattr(e, "obj", None)
        if o is not None:
            label = o.__class__.__name__
            if label not in marked:
                marked[label] = prewarn.warned_ids(label)
            e.warned = str(o.pk) in marked[label]
    return out


def _exit_review_label(rv):
    """T-087 (owner, D-102): no approval step — an exit shows no status, except one the owner had REJECTED before
    T-087: it still leaves the card, but is not counted in the partners' exit totals (display only)."""
    from .models import ExitReview
    if rv is not None and rv.status == ExitReview.Status.REJECTED:
        return f"رد {OWNER} — در جمع خروج‌ها حساب نمی‌شود", "bad"
    return "", ""


def past_days(source, day, n=PAST_DAYS, ledger=None, today=None):
    """The days before `day` (newest first). T-052 (owner): the REAL balance of each day (None = not entered →
    «ناقص», never a computed figure shown as if real) and its کسر / اضافه (= CardDay.diff, only with a real balance).
    `amount` / `is_real` kept for older callers (real, else the system's computed balance).
    T-071 (owner, speed): the card's records are read ONCE (services.SourceLedger) and each day follows from the
    previous day's closing balance — was: every day recomputed from the start (≈ 800 ms, ≈ 570 queries)."""
    ledger = ledger or services.SourceLedger(source)
    op = ledger.opening_obj
    rows = []
    # T-089 (owner): «همه‌ی روزها» — from today (or the open day, if later) down to `n` days before the open day
    top = max(today or timezone.localdate(), day)
    for i in range((top - day).days + n + 1):
        d = top - timedelta(days=i)
        if op and d < op.start_date:
            break
        cd = services.card_day(source, d, ledger)
        amount, is_real = services.card_balance(source, d, ledger)
        rows.append({"day": d, "amount": amount, "is_real": is_real, "real": cd.real, "diff": cd.diff})
    return rows


# ------------------------------------------------------------------ writing

def create_expense(request, location, *, source, day, amount, category, description, note="", employee=None,
                   salary_month=None, staff_split="", client_token=None):
    """The same steps as branch.views.expense_create (no new rule): edit window, employee link, audit, owner review.
    T-037 (owner, D-047): the category is OPTIONAL for now (T-029 made it mandatory); suggestions stay.
    T-107a (D-126): `client_token` = the form's one-time token; call inside a transaction (the branch is locked first)."""
    from apps.branch import review
    from apps.personnel import services as personnel_services
    category, description = category.strip()[:80], description.strip()[:300]
    if not description:
        description = category or f"هزینه از {source.card_label}"
    if once.clean(client_token):
        lock_location(location)
        old = once.first_record(Expense, client_token, request.user, lambda x: (
            x.location_id == location.pk and x.payment_source_id == source.pk and x.expense_date == day
            and x.amount == amount and x.category == category
            and (x.employee_id is not None or x.description == description)))
        if old is not None:
            return old
    branch_services.check_edit_day(request.user, location, day)
    if not source.is_active:
        branch_services.soft("این کارت غیرفعال است.")
    if source.requires_note and not note.strip():
        raise branch_services.BusinessError("برای این کارت، توضیح را بنویسید.")
    e = Expense(location=location, expense_date=day,
                expense_time=timezone.localtime().time().replace(second=0, microsecond=0),
                amount=amount, category=category, description=description, payment_source=source,
                source_note=note.strip()[:150] if source.requires_note else "", created_by=request.user)
    e.client_token = once.clean(client_token)
    e.staff_split = staff_split    # T-042: the two rows of one split staff payment share this token
    e.employee = employee      # T-039: the «پرسنل» form names the person (also one who left, for the final settlement)
    personnel_services.link_expense(e, salary_month)
    e.save()
    audit.log(request, "expense.create", obj=e, location=location, after=e.snapshot(),
              summary=f"هزینه {format_amount(e.amount)} ریال — {e.category}: {e.description}")
    review.on_expense_saved(request, e)
    return e
