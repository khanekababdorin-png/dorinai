"""
Business logic of «حساب با مرکزی». Views call these functions; they never compute totals themselves.

    مانده بدهی شعبه = مانده افتتاحیه + Σ فاکتورهای ورودی از مرکزی − Σ پرداخت‌های شعبه به مرکزی
                      − Σ برگشت کالا به مرکزی (CentralReturn: no payment, no money source)          (void excluded)

The opening balance (owner only, apps/central/models.CentralOpening) applies from its start date; invoices and
payments dated before it are already inside it and are not counted again (they stay in the history).

Payment sources (owner decision 1405/09/21; since 1405/09/23 «پوزهای X» only through a barat, see sources_for_day):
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
from .models import CentralInvoice, CentralOpening, CentralPayment, CentralReturn

PK = CentralPayment.SourceKind


# ------------------------------------------------------------------ balance

@dataclass
class Balance:
    invoices: int
    payments: int
    as_of: date | None = None
    opening: int = 0                    # + branch owes central, − central owes branch
    opening_obj: object = None
    returns: int = 0                    # goods sent back to central (reduce the debt without a payment)
    central_expenses: int = 0           # T-010a: central expenses paid from the branch's sources («خروج مرکزی»)

    @property
    def balance(self):
        return self.opening + self.invoices - self.payments - self.returns - self.central_expenses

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


def current_opening(location):
    return CentralOpening.objects.filter(location=location, superseded_at__isnull=True).first()


def central_expense_exits(location):
    """T-010a: exits of the branch whose title is a central expense («خروج مرکزی»): money the branch paid on behalf of
    central from one of its sources. Read from apps/finance, never copied, so an exit edit/void is reflected at once.
    Same sign as a payment: it lowers the branch's debt to central (or raises central's debt to the branch)."""
    from apps.finance.models import SourceExit          # local import: finance.views imports this module
    return SourceExit.objects.filter(location=location, title__in=SourceExit.CENTRAL_EXPENSE_TITLES)


def balance(location, as_of: date | None = None) -> Balance:
    inv = CentralInvoice.objects.filter(location=location, is_void=False)
    pay = CentralPayment.objects.filter(location=location, is_void=False)
    ret = CentralReturn.objects.filter(location=location, is_void=False)
    cex = central_expense_exits(location).filter(is_void=False)
    op = current_opening(location)
    opening = 0
    if op:
        inv, pay = inv.filter(invoice_date__gte=op.start_date), pay.filter(paid_on__gte=op.start_date)
        ret, cex = ret.filter(return_date__gte=op.start_date), cex.filter(exit_date__gte=op.start_date)
        opening = op.signed_amount if not (as_of and as_of < op.start_date) else 0
    if as_of:
        inv, pay, ret = inv.filter(invoice_date__lte=as_of), pay.filter(paid_on__lte=as_of), ret.filter(return_date__lte=as_of)
        cex = cex.filter(exit_date__lte=as_of)
    return Balance(inv.aggregate(s=Sum("amount"))["s"] or 0, pay.aggregate(s=Sum("amount"))["s"] or 0, as_of,
                   opening, op, ret.aggregate(s=Sum("amount"))["s"] or 0, cex.aggregate(s=Sum("amount"))["s"] or 0)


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
    ret = CentralReturn.objects.filter(location=location).select_related("created_by")
    if as_of:
        ret = ret.filter(return_date__lte=as_of)
    for r in ret:
        rows.append({"kind": "return", "date": r.return_date, "obj": r, "debit": 0, "credit": r.amount,
                     "order": (r.return_date, r.created_at, 2, r.pk)})
    cex = central_expense_exits(location).select_related("source", "created_by")
    if as_of:
        cex = cex.filter(exit_date__lte=as_of)
    for x in cex:
        rows.append({"kind": "central_expense", "date": x.exit_date, "obj": x, "debit": 0, "credit": x.amount,
                     "order": (x.exit_date, x.created_at, 3, x.pk)})
    op = current_opening(location)
    if op and not (as_of and as_of < op.start_date):
        rows.append({"kind": "opening", "date": op.start_date, "obj": op, "debit": max(op.signed_amount, 0),
                     "credit": max(-op.signed_amount, 0), "order": (op.start_date, None, -1, 0)})
    rows.sort(key=lambda r: (r["order"][0], r["order"][2], r["order"][1] or timezone.now(), r["order"][3]))
    running = 0
    for r in rows:
        # Records before the opening's start date are inside the opening amount: listed, not counted again.
        r["before_opening"] = bool(op and r["kind"] != "opening" and r["date"] < op.start_date)
        counted = not r["before_opening"] and not getattr(r["obj"], "is_void", False)
        if r["kind"] == "opening":
            running = op.signed_amount
        elif counted:
            running += r["debit"] - r["credit"]
        r["running"] = running
    return rows


@transaction.atomic
def set_opening(request, *, location, direction, amount, start_date, note):
    """Owner only. A correction adds a new version; invoices and payments are never changed."""
    if not request.user.is_owner:
        raise BusinessError("مانده افتتاحیه فقط از داشبورد مالک ثبت یا اصلاح می‌شود.")
    if direction not in CentralOpening.Direction.values:
        raise BusinessError("وضعیت حساب را انتخاب کنید.")
    if direction == CentralOpening.Direction.SETTLED:
        amount = 0
    elif amount <= 0:
        raise BusinessError("مبلغ باید بیشتر از صفر باشد (برای حساب تسویه، «تسویه» را انتخاب کنید).")
    if not note.strip():
        raise BusinessError("توضیح یا دلیل را بنویسید.")
    old = current_opening(location)
    if old:
        old.superseded_at, old.superseded_by = timezone.now(), request.user
        old.save(update_fields=["superseded_at", "superseded_by"])
    new = CentralOpening.objects.create(location=location, direction=direction, amount=amount, start_date=start_date,
                                        note=note.strip()[:300], created_by=request.user)
    audit.log(request, "central_opening.update" if old else "central_opening.create", obj=new, location=location,
              before=old.snapshot() if old else None, after=new.snapshot(),
              summary=f"مانده افتتاحیه حساب با مرکزی شعبه {location.name}: {new.get_direction_display()} "
                      f"{format_amount(amount)} ریال از {jalali.format_date(start_date)}. {note}")
    return new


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


def sources_for_day(location, day: date, only_available=True, include_person_pos=True) -> list[Source]:
    """Payment sources of one branch and day: «پوزهای X» first, then that day's recorded expenses.
    Owner decision 1405/09/23: money in a «پوز X» reaches central ONLY through a barat (apps/parties), so the ordinary
    «پرداخت به مرکزی» form asks with include_person_pos=False. The «پوز X» rows are still listed for barats, and the
    amount already used by earlier ordinary payments still counts against them (one cap per source)."""
    out = []
    # 1. «پوزهای X» = current «اشخاص» rows of the day's cash closings, summed per (closing, person).
    base = CashClosingPersonLine.objects.all() if include_person_pos else CashClosingPersonLine.objects.none()
    lines = (base
             .filter(closing__location=location, closing__business_date=day, superseded_at__isnull=True)
             .filter(person__is_active=True)          # a deactivated «پوز X» is not offered for a new payment
             .values("closing_id", "closing__shift", "person_id", "person__name", "person__pos_name", "person__sort_order")
             .annotate(total=Sum("amount"))
             .order_by("closing__shift", "person__sort_order", "person_id"))
    shift_labels = dict(branch_services.CashClosing.Shift.choices)
    for l in lines:
        used = person_pos_used(l["closing_id"], l["person_id"])
        out.append(Source(key=f"p:{l['closing_id']}:{l['person_id']}", kind=PK.PERSON_POS,
                          label=f"{l['person__pos_name'] or 'پوز ' + l['person__name']} — {shift_labels[l['closing__shift']]}",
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
    # «پوز X» rows are not accepted here any more (barat only); a posted «p:...» key is refused as unknown.
    sources = {s.key: s for s in sources_for_day(location, day, only_available=False, include_person_pos=False)}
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
    b = payment.barat_obj
    if b is not None:      # both effects of a barat are voided together (apps/parties.services.void_barat)
        raise BusinessError(f"این پرداخت بخشی از برات {b.number} است؛ آن را از صفحه‌ی همان برات باطل کنید.")
    check_edit_day(request.user, payment.location, payment.paid_on)
    before = payment.snapshot()
    payment.is_void, payment.voided_by, payment.voided_at, payment.void_reason = True, request.user, timezone.now(), reason
    payment.save()
    audit.log(request, "central_payment.void", obj=payment, location=payment.location, before=before,
              after=payment.snapshot(), summary=f"ابطال پرداخت به مرکزی {format_amount(payment.amount)} ریال. دلیل: {reason}")


# ------------------------------------------------------------------ future: central warehouse transfers (حواله)

@transaction.atomic
def record_transfer_invoice(request, *, location, invoice_date, amount, description, external_ref,
                            category=CentralInvoice.Category.OTHER, note=""):
    """Entry point for the FUTURE warehouse connection (no warehouse / transfer module exists yet; nothing calls this
    automatically). A delivered transfer document (سردخانه، برنج، ...) increases the branch's debt to central as an
    invoice with origin=transfer. Idempotent per (branch, transfer number): importing the same document again returns
    the existing invoice and never doubles the debt. Owner only until the central dashboard is approved."""
    if not request.user.is_owner:
        raise BusinessError("ثبت حواله‌ی مرکزی فعلاً فقط برای مالک مجاز است.")
    ref = (external_ref or "").strip()
    if not ref:
        raise BusinessError("شماره‌ی حواله لازم است.")
    if not amount or amount <= 0:
        raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
    existing = CentralInvoice.objects.filter(location=location, origin=CentralInvoice.Origin.TRANSFER,
                                             external_ref=ref).first()
    if existing:
        return existing, False
    inv = CentralInvoice.objects.create(location=location, invoice_date=invoice_date, category=category,
                                        description=description.strip()[:300], amount=amount, note=note[:500],
                                        external_ref=ref, origin=CentralInvoice.Origin.TRANSFER, created_by=request.user)
    audit.log(request, "central_invoice.create", obj=inv, location=location, after=inv.snapshot(),
              summary=f"حواله‌ی مرکزی {ref}: {format_amount(amount)} ریال — {inv.description}")
    return inv, True


# ------------------------------------------------------------------ writing: goods returned to central

RETURN_FIELDS = ("return_date", "category", "description", "amount", "external_ref", "note")


@transaction.atomic
def save_return(request, *, location, ret: CentralReturn | None, data: dict) -> CentralReturn:
    """Records / corrects a goods return (reduces the debt, no payment). Same date rules as invoices."""
    check_edit_day(request.user, location, data["return_date"])
    if data["amount"] is None or data["amount"] <= 0:
        raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
    if ret is None:
        ret = CentralReturn(location=location, created_by=request.user)
        before, action = None, "central_return.create"
    else:
        if ret.is_void:
            raise BusinessError("این سند برگشت باطل شده است.")
        check_edit_day(request.user, location, ret.return_date)
        before, action = ret.snapshot(), "central_return.update"
        ret.updated_by, ret.updated_at = request.user, timezone.now()
    for k in RETURN_FIELDS:
        setattr(ret, k, data[k].strip() if isinstance(data[k], str) else data[k])
    ret.save()
    audit.log(request, action, obj=ret, location=location, before=before, after=ret.snapshot(),
              summary=f"برگشت کالا به مرکزی {ret.number}: {format_amount(ret.amount)} ریال — {ret.description}")
    return ret


@transaction.atomic
def void_return(request, ret: CentralReturn, reason: str):
    if ret.is_void:
        raise BusinessError("این سند برگشت قبلاً باطل شده است.")
    check_edit_day(request.user, ret.location, ret.return_date)
    before = ret.snapshot()
    ret.is_void, ret.voided_by, ret.voided_at, ret.void_reason = True, request.user, timezone.now(), reason
    ret.save()
    audit.log(request, "central_return.void", obj=ret, location=ret.location, before=before, after=ret.snapshot(),
              summary=f"ابطال برگشت کالا {ret.number}. دلیل: {reason}")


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
