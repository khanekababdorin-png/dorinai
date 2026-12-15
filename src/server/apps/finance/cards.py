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
from apps.core import audit, jalali
from apps.core.money import format_amount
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


def _with_next(url, nxt):
    from urllib.parse import quote
    return f"{url}?next={quote(nxt)}" if url else ""


def entries(location, source, day, back):
    """Every outflow of the card on `day`, in entry order. `back` = this page (the edit pages return to it)."""
    from apps.parties.models import Barat, CounterpartyEntry
    code = location.code
    out = []
    expenses = (Expense.objects.filter(payment_source=source, expense_date=day, is_void=False)
                .order_by("expense_time", "id"))
    barats = {b.expense_id: b for b in Barat.objects.filter(expense__in=expenses, is_void=False)}
    auto = set(Expense.objects.filter(pk__in=[e.pk for e in expenses], central_payments__auto_expense=True,
                                      central_payments__is_void=False).values_list("pk", flat=True))
    for e in expenses:
        b = barats.get(e.pk)
        if b is not None:      # «پرداخت به تأمین‌کننده‌ی مرکزی»: expense + barat = one document, edited on the barat
            out.append(Entry("expense", e.category or "پرداخت به تأمین‌کننده", e.description, e.amount, e.source_note,
                             badge=f"برات {b.number}",
                             edit_url=_with_next(reverse("parties:barat_detail", args=[code, b.pk]), back), obj=e))
            continue
        out.append(Entry("expense", e.category, e.description, e.amount, e.source_note,
                         badge="پرداخت به مرکزی" if e.pk in auto else "",
                         edit_url=_with_next(reverse("branch:expense_edit", args=[code, e.pk]), back),
                         void_url=_with_next(reverse("branch:expense_void", args=[code, e.pk]), back),
                         owner_key="expense", obj=e))
    for x in SourceExit.objects.filter(source=source, exit_date=day, is_void=False).order_by("id"):
        out.append(Entry("exit", "خروج", x.get_title_display(), x.amount, x.note,
                         edit_url=_with_next(reverse("finance:exit_edit", args=[code, x.pk]), back),
                         void_url=_with_next(reverse("finance:exit_void", args=[code, x.pk]), back),
                         owner_key="source_exit", obj=x))
    for p in (CounterpartyEntry.objects.filter(payment_source=source, entry_date=day, is_void=False,
                                               kind=CounterpartyEntry.Kind.PAYMENT)
              .select_related("counterparty").order_by("id")):
        out.append(Entry("supplier", "پرداخت به تأمین‌کننده", p.counterparty.name, p.amount, p.description,
                         edit_url=_with_next(reverse("parties:supplier_entry_edit", args=[code, p.pk]), back),
                         void_url=_with_next(reverse("parties:supplier_entry_void", args=[code, p.pk]), back),
                         owner_key="counterparty_entry", obj=p))
    return out


def past_days(source, day, n=PAST_DAYS):
    """The days before `day` (newest first): balance only (the real one, else the system's computed one)."""
    op = services.current_opening(source)
    rows = []
    for i in range(1, n + 1):
        d = day - timedelta(days=i)
        if op and d < op.start_date:
            break
        amount, is_real = services.card_balance(source, d)
        rows.append({"day": d, "amount": amount, "is_real": is_real})
    return rows


# ------------------------------------------------------------------ writing

def create_expense(request, location, *, source, day, amount, category, description, note=""):
    """The same steps as branch.views.expense_create (no new rule): edit window, employee link, audit, owner review.
    T-029: the category is mandatory here."""
    from apps.branch import review
    from apps.personnel import services as personnel_services
    category, description = category.strip()[:80], description.strip()[:300]
    if not category:
        raise branch_services.BusinessError("دسته‌ی هزینه را بنویسید (اجباری است).")
    if not description:
        description = category
    branch_services.check_edit_day(request.user, location, day)
    if not source.is_active:
        branch_services.soft("این کارت غیرفعال است.")
    if source.requires_note and not note.strip():
        raise branch_services.BusinessError("برای این کارت، توضیح را بنویسید.")
    e = Expense(location=location, expense_date=day,
                expense_time=timezone.localtime().time().replace(second=0, microsecond=0),
                amount=amount, category=category, description=description, payment_source=source,
                source_note=note.strip()[:150] if source.requires_note else "", created_by=request.user)
    personnel_services.link_expense(e, None)
    e.save()
    audit.log(request, "expense.create", obj=e, location=location, after=e.snapshot(),
              summary=f"هزینه {format_amount(e.amount)} ریال — {e.category}: {e.description}")
    review.on_expense_saved(request, e)
    return e


def category_label(entry):
    return entry.category or "بدون دسته"


def day_label(day):
    return jalali.format_date(day, with_weekday=True)
