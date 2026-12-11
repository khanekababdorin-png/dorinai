"""
Business logic of «حساب با مرکزی». Views call these functions; they never compute totals themselves.

    مانده بدهی شعبه = Σ فاکتورهای ورودی از مرکزی − Σ پرداخت‌های شعبه به مرکزی   (void records excluded)

Payment sources (owner decision 1405/09/21), in this order:
  1. «پوزهای X»: the «اشخاص» rows (e.g. پوز قاسمی، پوز توکلی) of the cash closings of THE SAME DAY as the payment,
     one source per (closing, person), with the amount still unused. The aggregate POS fields (EO/PM),
     cash and deposits are NOT sources.
  2. Expenses recorded for that same day (هزینه / خرج‌کرد), with the amount still unused.
A source that is not recorded, or whose amount is already fully used, cannot be chosen. The total used from
one source can never exceed its amount; this is checked again inside a locked transaction on save.
"""
from dataclasses import dataclass
from datetime import date

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.branch import services as branch_services
from apps.branch.models import CashClosingPersonLine, Expense
from apps.branch.services import BusinessError, check_edit_day
from apps.core import audit, jalali
from apps.core.models import Location
from apps.core.money import format_amount
from .models import CentralInvoice, CentralPayment

PK = CentralPayment.SourceKind


# ------------------------------------------------------------------ balance

@dataclass
class Balance:
    invoices: int
    payments: int
    as_of: date | None = None

    @property
    def balance(self):
        return self.invoices - self.payments

    @property
    def status(self):
        """«شعبه بدهکار» / «تسویه» / «مرکزی بدهکار»."""
        b = self.balance
        return "branch_owes" if b > 0 else ("settled" if b == 0 else "central_owes")

    @property
    def status_label(self):
        return {"branch_owes": "شعبه به مرکزی بدهکار است", "settled": "شعبه با مرکزی تسویه است",
                "central_owes": "مرکزی به شعبه بدهکار است"}[self.status]

    @property
    def amount_abs(self):
        return abs(self.balance)


def balance(location, as_of: date | None = None) -> Balance:
    inv = CentralInvoice.objects.filter(location=location, is_void=False)
    pay = CentralPayment.objects.filter(location=location, is_void=False)
    if as_of:
        inv, pay = inv.filter(invoice_date__lte=as_of), pay.filter(paid_on__lte=as_of)
    return Balance(inv.aggregate(s=Sum("amount"))["s"] or 0, pay.aggregate(s=Sum("amount"))["s"] or 0, as_of)


def ledger(location, as_of: date | None = None):
    """Invoices and payments in date order with the running balance after each line (void lines listed, not counted)."""
    rows = []
    inv = CentralInvoice.objects.filter(location=location).select_related("created_by")
    pay = CentralPayment.objects.filter(location=location).select_related(
        "created_by", "person", "closing", "expense__payment_source")
    if as_of:
        inv, pay = inv.filter(invoice_date__lte=as_of), pay.filter(paid_on__lte=as_of)
    for i in inv:
        rows.append({"kind": "invoice", "date": i.invoice_date, "obj": i, "debit": i.amount, "credit": 0,
                     "order": (i.invoice_date, i.created_at, 0, i.pk)})
    for p in pay:
        rows.append({"kind": "payment", "date": p.paid_on, "obj": p, "debit": 0, "credit": p.amount,
                     "order": (p.paid_on, p.created_at, 1, p.pk)})
    rows.sort(key=lambda r: r["order"])
    running = 0
    for r in rows:
        if not r["obj"].is_void:
            running += r["debit"] - r["credit"]
        r["running"] = running
    return rows


# ------------------------------------------------------------------ payment sources

@dataclass
class Source:
    key: str            # "p:<closing_id>:<person_id>" or "e:<expense_id>"
    kind: str
    label: str
    amount: int         # amount recorded in the source
    used: int           # amount already used by non-void payments
    closing_id: int | None = None
    person_id: int | None = None
    expense_id: int | None = None

    @property
    def remaining(self):
        return self.amount - self.used


def person_pos_used(closing_id, person_id, exclude_payment=None) -> int:
    qs = CentralPayment.objects.filter(closing_id=closing_id, person_id=person_id, is_void=False)
    if exclude_payment:
        qs = qs.exclude(pk=exclude_payment)
    return qs.aggregate(s=Sum("amount"))["s"] or 0


def expense_used(expense_id) -> int:
    return CentralPayment.objects.filter(expense_id=expense_id, is_void=False).aggregate(s=Sum("amount"))["s"] or 0


def sources_for_day(location, day: date, only_available=True) -> list[Source]:
    """Payment sources of one branch and day: «پوزهای X» first, then that day's recorded expenses."""
    out = []
    # 1. «پوزهای X» = current «اشخاص» rows of the day's cash closings, summed per (closing, person).
    lines = (CashClosingPersonLine.objects
             .filter(closing__location=location, closing__business_date=day, superseded_at__isnull=True)
             .values("closing_id", "closing__shift", "person_id", "person__name", "person__sort_order")
             .annotate(total=Sum("amount"))
             .order_by("closing__shift", "person__sort_order", "person_id"))
    shift_labels = dict(branch_services.CashClosing.Shift.choices)
    for l in lines:
        used = person_pos_used(l["closing_id"], l["person_id"])
        out.append(Source(key=f"p:{l['closing_id']}:{l['person_id']}", kind=PK.PERSON_POS,
                          label=f"پوز {l['person__name']} — {shift_labels[l['closing__shift']]}",
                          amount=l["total"], used=used, closing_id=l["closing_id"], person_id=l["person_id"]))
    # 2. Recorded (non-void) expenses of the day.
    for e in Expense.objects.filter(location=location, expense_date=day, is_void=False).select_related("payment_source"):
        out.append(Source(key=f"e:{e.pk}", kind=PK.EXPENSE,
                          label=f"هزینه: {e.description} ({e.payment_source.name})",
                          amount=e.amount, used=expense_used(e.pk), expense_id=e.pk))
    if only_available:
        out = [s for s in out if s.remaining > 0]
    return out


def day_warnings(location, day: date) -> list[str]:
    """Soft warnings before a payment is recorded. They never block the payment (expenses of a day are never
    'closed'), but the sources list only contains what is actually recorded."""
    warnings = []
    s = branch_services.day_summary(location, day)
    if not s.shifts:
        warnings.append("گزارش صندوق این روز هنوز ثبت نشده است؛ «پوزهای X» این روز قابل انتخاب نیستند.")
    elif not s.sales_complete:
        warnings.append(f"گزارش صندوق این روز کامل نیست: {' و '.join(s.missing_shift_labels)} هنوز ثبت نشده است.")
    if s.expenses is None:
        warnings.append("هیچ هزینه‌ای برای این روز ثبت نشده است. اگر هزینه‌ای مانده، ابتدا آن را ثبت کنید.")
    return warnings


# ------------------------------------------------------------------ writing: payments

@dataclass
class PaymentLine:
    source_key: str
    amount: int
    note: str = ""


def _lock_branch(location):
    """Serialises central-account writes of one branch so two saves cannot use the same money twice."""
    Location.objects.select_for_update().filter(pk=location.pk).first()


@transaction.atomic
def save_payments(request, *, location, day: date, lines: list[PaymentLine]) -> list[CentralPayment]:
    check_edit_day(request.user, location, day)
    if not lines:
        raise BusinessError("حداقل یک ردیف پرداخت با منبع و مبلغ وارد کنید.")
    _lock_branch(location)
    sources = {s.key: s for s in sources_for_day(location, day, only_available=False)}
    wanted = {}
    for i, line in enumerate(lines, start=1):
        src = sources.get(line.source_key)
        if src is None:
            raise BusinessError(f"ردیف {jalali.to_fa_digits(i)}: منبع انتخاب‌شده برای این روز ثبت نشده است.")
        if line.amount <= 0:
            raise BusinessError(f"ردیف {jalali.to_fa_digits(i)}: مبلغ باید بیشتر از صفر باشد.")
        wanted[src.key] = wanted.get(src.key, 0) + line.amount
        if wanted[src.key] > src.remaining:
            raise BusinessError(f"ردیف {jalali.to_fa_digits(i)}: مبلغ از مانده‌ی قابل استفاده‌ی «{src.label}» "
                                f"({format_amount(max(src.remaining, 0))} ریال) بیشتر است.")
    created = []
    for line in lines:
        src = sources[line.source_key]
        p = CentralPayment.objects.create(
            location=location, paid_on=day, amount=line.amount, note=line.note[:300], source_kind=src.kind,
            closing_id=src.closing_id, person_id=src.person_id, expense_id=src.expense_id, created_by=request.user)
        audit.log(request, "central_payment.create", obj=p, location=location, after=p.snapshot(),
                  summary=f"پرداخت به مرکزی {format_amount(p.amount)} ریال از «{src.label}»")
        created.append(p)
    return created


@transaction.atomic
def void_payment(request, payment: CentralPayment, reason: str):
    if payment.is_void:
        raise BusinessError("این پرداخت قبلاً باطل شده است.")
    check_edit_day(request.user, payment.location, payment.paid_on)
    before = payment.snapshot()
    payment.is_void, payment.voided_by, payment.voided_at, payment.void_reason = True, request.user, timezone.now(), reason
    payment.save()
    audit.log(request, "central_payment.void", obj=payment, location=payment.location, before=before,
              after=payment.snapshot(), summary=f"ابطال پرداخت به مرکزی {format_amount(payment.amount)} ریال. دلیل: {reason}")


# ------------------------------------------------------------------ writing: invoices

INVOICE_FIELDS = ("invoice_date", "category", "description", "amount", "note", "external_ref")


@transaction.atomic
def save_invoice(request, *, location, invoice: CentralInvoice | None, data: dict) -> CentralInvoice:
    check_edit_day(request.user, location, data["invoice_date"])
    if invoice is None:
        invoice = CentralInvoice(location=location, created_by=request.user)
        before, action = None, "central_invoice.create"
    else:
        if invoice.is_void:
            raise BusinessError("این فاکتور باطل شده است.")
        check_edit_day(request.user, location, invoice.invoice_date)
        before, action = invoice.snapshot(), "central_invoice.update"
        invoice.updated_by, invoice.updated_at = request.user, timezone.now()
    for k in INVOICE_FIELDS:
        setattr(invoice, k, data[k].strip() if isinstance(data[k], str) else data[k])
    invoice.save()
    audit.log(request, action, obj=invoice, location=location, before=before, after=invoice.snapshot(),
              summary=f"فاکتور مرکزی {format_amount(invoice.amount)} ریال — {invoice.description}")
    return invoice


@transaction.atomic
def void_invoice(request, invoice: CentralInvoice, reason: str):
    if invoice.is_void:
        raise BusinessError("این فاکتور قبلاً باطل شده است.")
    check_edit_day(request.user, invoice.location, invoice.invoice_date)
    before = invoice.snapshot()
    invoice.is_void, invoice.voided_by, invoice.voided_at, invoice.void_reason = True, request.user, timezone.now(), reason
    invoice.save()
    audit.log(request, "central_invoice.void", obj=invoice, location=invoice.location, before=before,
              after=invoice.snapshot(), summary=f"ابطال فاکتور مرکزی {format_amount(invoice.amount)} ریال. دلیل: {reason}")


# ------------------------------------------------------------------ guards used by the branch app

def check_closing_person_amounts(closing):
    """Called by apps/branch/services.save_closing after the «اشخاص» rows of a closing are replaced: a person's
    new total in this closing may not fall below what was already paid to the central office from it."""
    totals = {}
    for l in closing.person_lines.filter(superseded_at__isnull=True):
        totals[l.person_id] = totals.get(l.person_id, 0) + l.amount
    used = (CentralPayment.objects.filter(closing=closing, is_void=False)
            .values("person_id", "person__name").annotate(s=Sum("amount")))
    for u in used:
        if totals.get(u["person_id"], 0) < u["s"]:
            raise BusinessError(f"از «پوز {u['person__name']}» این گزارش {format_amount(u['s'])} ریال بابت پرداخت به "
                                f"مرکزی استفاده شده است؛ مبلغ آن را نمی‌توان کمتر از این عدد کرد. "
                                f"ابتدا پرداخت مربوط را در «حساب با مرکزی» باطل کنید.")


def check_expense_change(expense, new_amount=None, new_date=None, voiding=False):
    """An expense used as a payment source cannot be voided, moved to another day, or reduced below the
    amount already used."""
    used = expense_used(expense.pk)
    if not used:
        return
    if new_date is not None and new_date != expense.expense_date:
        raise BusinessError("این هزینه منبع پرداخت به مرکزی است؛ تاریخ آن را نمی‌توان تغییر داد. "
                            "ابتدا پرداخت مربوط را در «حساب با مرکزی» باطل کنید.")
    if voiding:
        raise BusinessError(f"این هزینه منبع پرداخت به مرکزی ({format_amount(used)} ریال) است. "
                            f"ابتدا پرداخت مربوط را در «حساب با مرکزی» باطل کنید.")
    if new_amount is not None and new_amount < used:
        raise BusinessError(f"از این هزینه {format_amount(used)} ریال بابت پرداخت به مرکزی استفاده شده است؛ "
                            f"مبلغ آن نمی‌تواند کمتر از این عدد باشد.")
