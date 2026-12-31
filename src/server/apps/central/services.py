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
from django.db.models import Q, Sum
from django.utils import timezone

from apps.branch import services as branch_services
from apps.branch.models import CashClosingPersonLine, Expense
from apps.branch.services import BusinessError, soft, check_edit_day
from apps.core.db import lock_location
from apps.core import audit, jalali
from apps.core.deleted import hide_deleted
from apps.core.models import Location
from apps.core.money import format_amount
from apps.core.names import named
from .models import CentralInvoice, CentralInvoiceChange, CentralOpening, CentralPayment, CentralReturn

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
    central_staff: int = 0              # T-049 (D-058): salary payments to CENTRAL staff from the branch's cards

    @property
    def balance(self):
        return (self.opening + self.invoices - self.payments - self.returns - self.central_expenses
                - self.central_staff)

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

    # T-076 (owner, D-096) — DISPLAY ONLY, the balance itself is unchanged: «مانده حساب کل» is shown from the
    # BRANCH's side on every view (branch, owner, central): branch owes central = minus (red), central owes the
    # branch = plus (green), zero = neutral.
    @property
    def branch_signed(self):
        return -self.balance

    @property
    def tone(self):
        return "neg" if self.balance > 0 else ("zero" if self.balance == 0 else "pos")


def current_opening(location):
    return CentralOpening.objects.filter(location=location, superseded_at__isnull=True).first()


def _all_central_expense_exits():
    from apps.finance.models import SourceExit          # local import: finance.views imports this module
    return SourceExit.objects.filter(title__in=SourceExit.CENTRAL_EXPENSE_TITLES)


def central_expense_exits(location):
    """T-010a: exits of the branch whose title is a central expense («خروج مرکزی»): money the branch paid on behalf of
    central from one of its sources. Read from apps/finance, never copied, so an exit edit/void is reflected at once.
    Same sign as a payment: it lowers the branch's debt to central (or raises central's debt to the branch)."""
    return _all_central_expense_exits().filter(location=location)


def _all_central_staff_payments():
    return Expense.objects.filter(employee__location__kind=Location.Kind.KITCHEN)


def central_staff_payments(location):
    """T-049 (owner, D-058): the branch's expenses that pay a CENTRAL employee (مساعده / تسویه حقوق of central-kitchen
    staff, only possible where Location.pays_central_staff). ONE record each: it lowers the card once (it is an
    Expense of the card), shows in the person's salary window, and — read here, never copied — lowers the branch's
    debt to central by the same amount. It stays OUT of the branch's expense totals (branch.services
    central_settlement_total / with_central_used) and can never be used as a «پرداخت به مرکزی» source."""
    return _all_central_staff_payments().filter(location=location)


def paid_central_costs(location, first: date | None = None, last: date | None = None):
    """T-100 (owner): THE ONE list of central expenses a branch paid — the same records that already lower its debt to
    central in `balance` (read, never copied; display only, nothing here changes a balance). Each record once:
      * «خروج مرکزی» exits (central_expense_exits),
      * payments to central staff (central_staff_payments),
      * a «پرداخت به مرکزی» made FROM one of the branch's ordinary expenses — e.g. central's rent or a bill recorded
        under «متفرقه» and then used as a payment to central (CentralPayment, kind expense, no barat). Not counted: the
        direct «پرداخت بدهی به مرکزی» (its expense was made by the payment, or is titled «پرداخت به مرکزی»: money sent to
        central, not a central cost), «پوز X» payments, and barats to a central supplier (central's purchase debt).
    Returns [(date, amount, kind)] of live records dated first … last (None = no limit); kind = "exit" / "staff" /
    "expense"."""
    from .models import CentralPayment

    def span(qs, f):
        if first is not None:
            qs = qs.filter(**{f"{f}__gte": first})
        return qs.filter(**{f"{f}__lte": last}) if last is not None else qs
    out = [(d, v, "exit") for d, v in span(central_expense_exits(location).filter(is_void=False), "exit_date")
           .values_list("exit_date", "amount")]
    out += [(d, v, "staff") for d, v in span(central_staff_payments(location).filter(is_void=False), "expense_date")
            .values_list("expense_date", "amount")]
    pays = (CentralPayment.objects.filter(location=location, is_void=False, source_kind=CentralPayment.SourceKind.EXPENSE,
                                          barat__isnull=True, auto_expense=False, expense__is_void=False)
            .exclude(expense__category=DIRECT_CATEGORY)
            .exclude(expense__employee__location__kind=Location.Kind.KITCHEN))     # a staff payment is counted above
    out += [(d, v, "expense") for d, v in span(pays, "paid_on").values_list("paid_on", "amount")]
    return out


def balances(locations, as_of: date | None = None) -> dict:
    """THE ONE branch–central balance (branch tab, owner pages): {branch id: Balance} for a list of branches on one date,
    read together (T-109: 6 queries whatever the number of branches). Only CONFIRMED invoices count (T-012)."""
    ids = [loc.pk for loc in locations]
    openings = {}
    for op in CentralOpening.objects.filter(location_id__in=ids, superseded_at__isnull=True):     # = current_opening
        openings.setdefault(op.location_id, op)

    def sums(qs, date_field):
        """{branch id: Σ amount} of the live records from the branch's opening on, up to `as_of`."""
        span = Q(pk__in=[])
        for pk in ids:
            one = Q(location_id=pk)
            span |= one & Q(**{f"{date_field}__gte": openings[pk].start_date}) if pk in openings else one
        qs = qs.filter(span, is_void=False)
        if as_of:
            qs = qs.filter(**{f"{date_field}__lte": as_of})
        return dict(qs.order_by().values("location_id").annotate(s=Sum("amount")).values_list("location_id", "s"))

    inv = sums(CentralInvoice.objects.filter(status=CentralInvoice.Status.CONFIRMED), "invoice_date")
    pay = sums(CentralPayment.objects.all(), "paid_on")
    ret = sums(CentralReturn.objects.all(), "return_date")
    cex = sums(_all_central_expense_exits(), "exit_date")
    stf = sums(_all_central_staff_payments(), "expense_date")
    out = {}
    for pk in ids:
        op = openings.get(pk)
        opening = op.signed_amount if op and not (as_of and as_of < op.start_date) else 0
        out[pk] = Balance(inv.get(pk) or 0, pay.get(pk) or 0, as_of, opening, op, ret.get(pk) or 0, cex.get(pk) or 0,
                          stf.get(pk) or 0)
    return out


def balance(location, as_of: date | None = None) -> Balance:
    """One branch: `balances` for a single branch."""
    return balances([location], as_of)[location.pk]


def ledger(location, as_of: date | None = None):
    """Invoices and payments in date order with the running balance after each line (void lines listed, not counted)."""
    rows = []
    # T-109: everything a row shows (describe, location_of, source_label) comes with the row
    inv = hide_deleted(CentralInvoice.objects.filter(location=location)).select_related("location", "created_by")   # T-092
    # T-090: hide_deleted only drops rows from this LIST; a hidden row is always voided, and `running` below never counts
    # a voided row, so the running balance does not depend on DeletedRecord (balance() never uses hide_deleted)
    pay = hide_deleted(CentralPayment.objects.filter(location=location)).select_related(
        "location", "created_by", "person", "closing", "expense__payment_source", "barat")
    if as_of:
        inv, pay = inv.filter(invoice_date__lte=as_of), pay.filter(paid_on__lte=as_of)
    for i in inv:
        rows.append({"kind": "invoice", "date": i.invoice_date, "obj": i, "debit": i.amount, "credit": 0,
                     "order": (i.invoice_date, i.created_at, 0, i.pk)})
    for p in pay:
        rows.append({"kind": "payment", "date": p.paid_on, "obj": p, "debit": 0, "credit": p.amount,
                     "order": (p.paid_on, p.created_at, 1, p.pk)})
    ret = CentralReturn.objects.filter(location=location).select_related("location", "created_by")
    if as_of:
        ret = ret.filter(return_date__lte=as_of)
    for r in ret:
        rows.append({"kind": "return", "date": r.return_date, "obj": r, "debit": 0, "credit": r.amount,
                     "order": (r.return_date, r.created_at, 2, r.pk)})
    cex = hide_deleted(central_expense_exits(location)).select_related("location", "source", "created_by")
    if as_of:
        cex = cex.filter(exit_date__lte=as_of)
    for x in cex:
        rows.append({"kind": "central_expense", "date": x.exit_date, "obj": x, "debit": 0, "credit": x.amount,
                     "order": (x.exit_date, x.created_at, 3, x.pk)})
    stf = hide_deleted(central_staff_payments(location)).select_related("location", "payment_source", "employee", "created_by")
    if as_of:
        stf = stf.filter(expense_date__lte=as_of)
    for x in stf:                                    # T-049 (D-058)
        rows.append({"kind": "central_staff", "date": x.expense_date, "obj": x, "debit": 0, "credit": x.amount,
                     "order": (x.expense_date, x.created_at, 4, x.pk)})
    op = current_opening(location)
    if op and not (as_of and as_of < op.start_date):
        rows.append({"kind": "opening", "date": op.start_date, "obj": op, "debit": max(op.signed_amount, 0),
                     "credit": max(-op.signed_amount, 0), "order": (op.start_date, None, -1, 0)})
    rows.sort(key=lambda r: (r["order"][0], r["order"][2], r["order"][1] or timezone.now(), r["order"][3]))
    running = 0
    for r in rows:
        # Records before the opening's start date are inside the opening amount: listed, not counted again.
        r["before_opening"] = bool(op and r["kind"] != "opening" and r["date"] < op.start_date)
        # T-012: an invoice not (yet) confirmed by the other side is listed but not counted.
        r["unconfirmed"] = r["kind"] == "invoice" and r["obj"].status != CentralInvoice.Status.CONFIRMED
        counted = not r["before_opening"] and not getattr(r["obj"], "is_void", False) and not r["unconfirmed"]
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
        raise BusinessError(named("مانده افتتاحیه فقط از داشبورد مالک ثبت یا اصلاح می‌شود."))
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
             .filter(closing__location=location, closing__business_date=day, superseded_at__isnull=True,
                     closing__is_void=False, closing__covered=False)      # T-024: counted reports only
             .filter(account__isnull=False, account__location__isnull=True)   # T-014a: rows «بابت حساب مرکزی» only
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
    # 2. Recorded (non-void) expenses of the day. T-049: a payment to central staff already lowers the debt — never a
    #    source (it would be counted twice).
    for e in (Expense.objects.filter(location=location, expense_date=day, is_void=False)
              .exclude(employee__location__kind=Location.Kind.KITCHEN).select_related("payment_source")):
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
    if not s.expense_count:
        warnings.append("هیچ هزینه‌ای برای این روز ثبت نشده است. اگر هزینه‌ای مانده، ابتدا آن را ثبت کنید.")
    return warnings


# ------------------------------------------------------------------ writing: payments

@dataclass
class PaymentLine:
    source_key: str
    amount: int
    note: str = ""


@transaction.atomic
def save_payments(request, *, location, day: date, lines: list[PaymentLine]) -> list[CentralPayment]:
    check_edit_day(request.user, location, day)
    if not lines:
        raise BusinessError("حداقل یک ردیف پرداخت با منبع و مبلغ وارد کنید.")
    lock_location(location)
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
        if wanted[src.key] > src.remaining:     # KEPT blocking (T-024): double-use guard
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
        from apps.parties.services import void_barat     # T-101: one document, voided together (never a dead end)
        if b.origin == "closing":
            raise BusinessError("این پرداخت خودکار از ردیف «پوز» گزارش صندوق است؛ همان ردیف را در گزارش صندوق اصلاح کنید.")
        return void_barat(request, b, reason)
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
        raise BusinessError(named("ثبت حواله‌ی مرکزی فعلاً فقط برای مالک مجاز است."))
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
                                        external_ref=ref, origin=CentralInvoice.Origin.TRANSFER, created_by=request.user,
                                        status=CentralInvoice.Status.CONFIRMED, created_side=CentralInvoice.Side.OWNER)
    audit.log(request, "central_invoice.create", obj=inv, location=location, after=inv.snapshot(),
              summary=f"حواله‌ی مرکزی {ref}: {format_amount(amount)} ریال — {inv.description}")
    return inv, True


# ------------------------------------------------------------------ writing: goods returned to central

RETURN_FIELDS = ("return_date", "category", "description", "amount", "external_ref", "note")


def return_figures(user, location, ret, data):
    """T-107b part 7 (D-127): (unit price, total) of a return. Total = the agreed amount when typed, else quantity × unit
    price (warehouse.returns.total). The price: typed by someone who may see it; for everyone else the server's own — the
    one the record already has for that item, else the branch's last confirmed invoice. None = not known (never zero)."""
    from apps.warehouse import returns
    item, qty, price = data.get("stock_item"), data.get("stock_qty"), data.get("unit_price")
    if item is None:
        return None, data.get("amount")
    if not returns.sees_unit_price(user):
        price = (ret.unit_price if ret is not None and ret.stock_item_id == item.pk and ret.unit_price is not None
                 else returns.branch_price(item, location, data.get("return_date")))
    amount = data.get("amount")
    return price, amount if amount is not None else returns.total(qty, price)


@transaction.atomic
def save_return(request, *, location, ret: CentralReturn | None, data: dict) -> CentralReturn:
    """Records / corrects a goods return (reduces the debt, no payment). Same date rules as invoices."""
    check_edit_day(request.user, location, data["return_date"])
    price, amount = return_figures(request.user, location, ret, data)
    data = {**data, "amount": amount}
    if data["amount"] is None:
        raise BusinessError("قیمت قبلی برای این کالا پیدا نشد؛ مبلغ را بنویسید." if data.get("stock_item") else
                            "مبلغ را بنویسید (یا کالا و مقدار را انتخاب کنید).")
    if data["amount"] <= 0:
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
    item, qty = data.get("stock_item"), data.get("stock_qty")     # T-094: optional goods (stock only, never money)
    if item is not None or qty is not None:
        if item is None or not item.is_goods:
            raise BusinessError("کالای برگشتی را از فهرست کالاهای انبار انتخاب کنید.")
        if qty is None or qty <= 0:
            raise BusinessError("مقدار کالای برگشتی را بنویسید (یا کالا را خالی بگذارید).")
        if item.is_piece and qty != qty.to_integral_value():
            raise BusinessError(f"«{item.name}»: تعداد عدد باید عدد صحیح باشد.")
    ret.stock_item, ret.stock_qty, ret.unit_price = item, qty, price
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


# ------------------------------------------------------------------ writing: invoices (T-012: two-sided confirmation)

INVOICE_FIELDS = ("invoice_date", "category", "description", "amount", "note", "external_ref")
CENTRAL_INVOICE_FIELDS = ("invoice_date", "amount", "external_ref", "note")
S = CentralInvoice.Status


def user_side(user):
    if user.is_owner:
        return CentralInvoice.Side.OWNER
    if user.acts_central:               # T-059: a partner on a central-office page = the central side
        return CentralInvoice.Side.CENTRAL
    if user.is_branch_manager or user.is_partner:
        return CentralInvoice.Side.BRANCH
    return None


def can_act_for(user, location) -> bool:
    """Owner; the central manager for every branch; a branch manager for its own branch."""
    return user.is_owner or user.acts_central or user.can_write_location(location)


def can_edit_invoice_day(user, location, day) -> bool:
    """THE ONE edit-window rule for both sides (T-012): the branch manager as always (can_edit_day); the central
    manager by the same window (today + BRANCH_EDIT_WINDOW_DAYS earlier, plus the backfill period); owner unlimited."""
    if user.acts_central:
        from apps.core import pilot
        if not branch_services.future_allowed(user, day):        # T-040 (D-050): future = owner only
            return False
        start = branch_services.edit_window_start(user, location)
        return pilot.soft_rules() or start <= day <= timezone.localdate()     # T-024 pilot: warning only
    return branch_services.can_edit_day(user, location, day)


def _check_day(user, location, day):
    branch_services.check_future_day(user, day)                  # T-040 (D-050)
    if not can_edit_invoice_day(user, location, day):
        raise BusinessError(branch_services.edit_window_message())
    if not user.is_owner and not branch_services.in_edit_window(user, location, day):
        branch_services.soft(branch_services.edit_window_message(), user=user)


def can_modify(user, inv) -> bool:
    """Edit / cancel: the side that recorded it (owner always), within the window, not void."""
    if inv.is_void or not can_act_for(user, inv.location):
        return False
    if user.is_owner:
        return True
    return user_side(user) == inv.created_side and can_edit_invoice_day(user, inv.location, inv.invoice_date)


def can_review(user, inv) -> bool:
    """Confirm / ask for correction: the OTHER side (or the owner) while the invoice is pending."""
    if inv.is_void or inv.status != S.PENDING or not can_act_for(user, inv.location):
        return False
    if user.is_partner and user.pk in (inv.created_by_id, inv.updated_by_id):
        return False        # T-059: a partner (both sides) never confirms an invoice they recorded OR last edited
    return user.is_owner or user_side(user) == inv.confirming_side


ITEMS_ONLY_MSG = "فاکتور کالا فقط با فرم «فروش به شعبه» (کالا، بسته، کیلو) اصلاح می‌شود."


def can_record_plain(user) -> bool:
    """T-107c (owner, D-128) — THE ONE rule of a NEW invoice without goods between central and a branch («فاکتور بدون
    کالا»): the owner only, for exceptions. Branch manager, partner and central manager: refused (button, form, address);
    central records the invoice with its goods («فروش به شعبه»). Invoices already recorded stay visible and counted, and are
    edited, approved, refused and voided by the same rules as before. (T-107b, D-127 closed it for the central side.)"""
    return bool(user.is_active and user.is_owner)


@transaction.atomic
def save_invoice(request, *, location, invoice: CentralInvoice | None, data: dict, fields=INVOICE_FIELDS) -> CentralInvoice:
    """Create / correct an invoice. A NEW one from a page: the owner only (can_record_plain, T-107c — checked by the
    views). Recorded by the central manager or a branch manager (before that) -> «در انتظار تأیید» of the
    other side (an edit sends it back to pending, the previous values stay in the audit log); by the owner ->
    confirmed at once. Never deleted. T-092: an ITEM invoice is never changed here (save_item_invoice)."""
    if invoice is not None and invoice.is_items:
        raise BusinessError(ITEMS_ONLY_MSG)
    invoice, before, action = _apply_invoice(request, location=location, invoice=invoice, data=data, fields=fields)
    audit.log(request, action, obj=invoice, location=location, before=before, after=invoice.snapshot(),
              summary=f"فاکتور مرکزی {format_amount(invoice.amount)} ریال — {invoice.description} ({invoice.status_label})")
    return invoice


def _apply_invoice(request, *, location, invoice, data, fields, origin=None):
    """The shared rules of save_invoice / save_item_invoice (side, access, edit window, status); saves the invoice and
    returns (invoice, before snapshot, audit action) — the caller writes the audit entry (after its lines, T-092)."""
    user = request.user
    side = user_side(user)
    if side is None or not can_act_for(user, location):
        raise BusinessError("دسترسی ثبت فاکتور برای این شعبه را ندارید.")
    _check_day(user, location, data["invoice_date"])
    free = bool(data.get("no_charge"))
    if data.get("amount") is None or data["amount"] < 0 or (data["amount"] == 0 and not free):
        raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
    if free and side != CentralInvoice.Side.OWNER:
        raise BusinessError("«بدون هزینه» را فقط مالک ثبت می‌کند.")
    if invoice is None:
        invoice = CentralInvoice(location=location, created_by=user, created_side=side)
        if origin:
            invoice.origin = origin
        before, action = None, "central_invoice.create"
    else:
        if not can_modify(user, invoice):
            raise BusinessError(named("این فاکتور را فقط طرفی که آن را ثبت کرده (یا مالک) در بازه‌ی مجاز اصلاح می‌کند."))
        if invoice.status == S.CONFIRMED and side != CentralInvoice.Side.OWNER:
            # T-066 (D-084): a confirmed invoice is never sent back to «pending» (it would leave the balance); the
            # branch / central side proposes an edit instead (propose_change), approved by the other side.
            raise BusinessError("فاکتور تأییدشده مستقیم اصلاح نمی‌شود؛ «پیشنهاد اصلاح» بدهید تا طرف مقابل تأیید کند.")
        before, action = invoice.snapshot(), "central_invoice.update"
        invoice.updated_by, invoice.updated_at = user, timezone.now()
        if side == CentralInvoice.Side.OWNER:
            _close_open_change(request, invoice, "مالک فاکتور را مستقیم اصلاح کرد")
    for k in fields:
        setattr(invoice, k, data[k].strip() if isinstance(data[k], str) else data[k])
    if "no_charge" in data:                     # T-095: item invoices only (save_item_invoice)
        invoice.no_charge = free
    if side == CentralInvoice.Side.OWNER:
        invoice.status = S.CONFIRMED
    else:
        invoice.status, invoice.review_note = S.PENDING, ""
    invoice.save()
    return invoice, before, action


def central_description(data):
    ref = (data.get("external_ref") or "").strip()
    return f"فاکتور مرکزی شماره‌ی {ref}" if ref else "فاکتور مرکزی"


def save_central_invoice(request, *, location, invoice=None, data):
    """The central manager's form (date, amount, optional number and note). No categories yet (T-012)."""
    data = {**data, "description": central_description(data), "category": CentralInvoice.Category.OTHER}
    return save_invoice(request, location=location, invoice=invoice, data=data,
                        fields=CENTRAL_INVOICE_FIELDS + ("description", "category"))


@transaction.atomic
def confirm_invoice(request, invoice: CentralInvoice):
    if not can_review(request.user, invoice):
        raise BusinessError("این فاکتور در انتظار تأیید شما نیست.")
    before = invoice.snapshot()
    invoice.status, invoice.review_note = S.CONFIRMED, ""
    invoice.reviewed_by, invoice.reviewed_at = request.user, timezone.now()
    invoice.save()
    audit.log(request, "central_invoice.confirm", obj=invoice, location=invoice.location, before=before,
              after=invoice.snapshot(), summary=f"تأیید فاکتور مرکزی {format_amount(invoice.amount)} ریال")


@transaction.atomic
def reject_invoice(request, invoice: CentralInvoice, reason: str):
    if not can_review(request.user, invoice):
        raise BusinessError("این فاکتور در انتظار تأیید شما نیست.")
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل درخواست اصلاح را بنویسید.")
    before = invoice.snapshot()
    invoice.status, invoice.review_note = S.NEEDS_CORRECTION, reason[:300]
    invoice.reviewed_by, invoice.reviewed_at = request.user, timezone.now()
    invoice.save()
    audit.log(request, "central_invoice.reject", obj=invoice, location=invoice.location, before=before,
              after=invoice.snapshot(), summary=f"درخواست اصلاح فاکتور مرکزی {format_amount(invoice.amount)} ریال. دلیل: {reason}")


@transaction.atomic
def void_invoice(request, invoice: CentralInvoice, reason: str):
    """Cancel with a reason (never deleted): the recording side (or the owner) within the window.
    T-066 (owner, D-084 extended): a CONFIRMED invoice is voided directly only by the owner; the branch / central side
    proposes the void instead (propose_void), approved by the other side like an edit."""
    if invoice.is_void:
        raise BusinessError("این فاکتور قبلاً باطل شده است.")
    if invoice.status == S.CONFIRMED and not request.user.is_owner:
        raise BusinessError("فاکتور تأییدشده مستقیم باطل نمی‌شود؛ «پیشنهاد ابطال» بدهید تا طرف مقابل تأیید کند.")
    if not can_modify(request.user, invoice):
        raise BusinessError(named("این فاکتور را فقط طرفی که آن را ثبت کرده (یا مالک) در بازه‌ی مجاز باطل می‌کند."))
    _do_void(request, invoice, reason)


def _do_void(request, invoice, reason):
    before = invoice.snapshot()
    invoice.is_void, invoice.voided_by, invoice.voided_at, invoice.void_reason = True, request.user, timezone.now(), reason
    invoice.save()
    _close_open_change(request, invoice, "فاکتور باطل شد")                       # T-066 (D-084)
    audit.log(request, "central_invoice.void", obj=invoice, location=invoice.location, before=before,
              after=invoice.snapshot(), summary=f"ابطال فاکتور مرکزی {format_amount(invoice.amount)} ریال. دلیل: {reason}")


# ------------------------------------------------------------------ T-066 (owner, D-084): edit requests of a confirmed invoice
# Either side (branch / central) may propose an edit of a CONFIRMED invoice; the invoice keeps its confirmed values —
# and its place in the balance — until the OTHER side (or the owner) approves. The owner edits directly (save_invoice).

def open_change(invoice):
    return invoice.changes.filter(status=CentralInvoiceChange.Status.PENDING).first()


def can_propose(user, inv) -> bool:
    """Branch or central side (never the owner, who edits directly), invoice confirmed and not void, within the window."""
    if inv.is_void or inv.status != S.CONFIRMED or user.is_owner or not can_act_for(user, inv.location):
        return False
    side = user_side(user)
    return side in (CentralInvoice.Side.BRANCH, CentralInvoice.Side.CENTRAL) and \
        can_edit_invoice_day(user, inv.location, inv.invoice_date)


def can_review_change(user, change) -> bool:
    """The OTHER side or the owner, while the proposal is open; a partner never reviews their own proposal."""
    inv = change.invoice
    if change.status != CentralInvoiceChange.Status.PENDING or inv.is_void or not can_act_for(user, inv.location):
        return False
    if user.is_partner and user.pk == change.created_by_id:
        return False
    return user.is_owner or user_side(user) == change.other_side


def _withdraw_own_open(request, invoice, side):
    """The proposer's own open proposal is replaced by a new one; one from the other side must be answered first."""
    old = open_change(invoice)
    if old is None:
        return
    if old.side != side:
        raise BusinessError("یک پیشنهاد از طرف مقابل منتظر است؛ اول آن را تأیید یا رد کنید.")
    before = old.snapshot()
    old.status, old.reviewed_by, old.reviewed_at = CentralInvoiceChange.Status.WITHDRAWN, request.user, timezone.now()
    old.review_note = "جای آن پیشنهاد تازه ثبت شد"
    old.save()
    audit.log(request, "central_invoice.change_withdraw", obj=old, location=invoice.location, before=before,
              after=old.snapshot(), summary="پیشنهاد قبلی کنار گذاشته شد (پیشنهاد تازه)")


@transaction.atomic
def propose_void(request, invoice, reason: str):
    """T-066 (owner, D-084 extended): the branch / central side asks to void a CONFIRMED invoice. It keeps counting
    with its confirmed values until the OTHER side (or the owner) approves; then it is voided (never deleted)."""
    user = request.user
    invoice = CentralInvoice.objects.select_for_update().get(pk=invoice.pk)
    if not can_propose(user, invoice):
        raise BusinessError("پیشنهاد ابطال فقط برای فاکتور تأییدشده، از طرف شعبه یا مرکزی و در بازه‌ی مجاز ممکن است.")
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل ابطال را بنویسید.")
    side = user_side(user)
    _withdraw_own_open(request, invoice, side)
    ch = CentralInvoiceChange.objects.create(
        invoice=invoice, side=side, created_by=user, kind=CentralInvoiceChange.Kind.VOID, void_reason=reason[:300],
        **{f: getattr(invoice, f) for f in CentralInvoiceChange.FIELDS})
    audit.log(request, "central_invoice.void_request", obj=ch, location=invoice.location, before=invoice.snapshot(),
              after=ch.snapshot(), summary=f"پیشنهاد ابطال فاکتور مرکزی {format_amount(invoice.amount)} ریال — دلیل: "
                                           f"{reason} — منتظر تأیید {CentralInvoice.Side(ch.other_side).label}")
    return ch


@transaction.atomic
def propose_change(request, invoice, data: dict):
    """Store a proposed edit (all fields of the invoice; fields missing from `data` keep the invoice's values)."""
    user = request.user
    invoice = CentralInvoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.is_items:                                     # T-092: lines and amount change together only
        raise BusinessError(ITEMS_ONLY_MSG)
    if not can_propose(user, invoice):
        raise BusinessError("پیشنهاد اصلاح فقط برای فاکتور تأییدشده، از طرف شعبه یا مرکزی و در بازه‌ی مجاز ممکن است.")
    _check_day(user, invoice.location, data.get("invoice_date") or invoice.invoice_date)
    values = {f: (data[f].strip() if isinstance(data.get(f), str) else data[f]) if f in data else getattr(invoice, f)
              for f in CentralInvoiceChange.FIELDS}
    if values["amount"] is None or values["amount"] <= 0:
        raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
    if all(values[f] == getattr(invoice, f) for f in CentralInvoiceChange.FIELDS):
        raise BusinessError("چیزی تغییر نکرده است.")
    side = user_side(user)
    _withdraw_own_open(request, invoice, side)
    ch = CentralInvoiceChange.objects.create(invoice=invoice, side=side, created_by=user, **values)
    audit.log(request, "central_invoice.change_request", obj=ch, location=invoice.location, before=invoice.snapshot(),
              after=ch.snapshot(), summary=f"پیشنهاد اصلاح فاکتور مرکزی {format_amount(invoice.amount)} ← "
                                           f"{format_amount(ch.amount)} ریال — منتظر تأیید {CentralInvoice.Side(ch.other_side).label}")
    return ch


@transaction.atomic
def approve_change(request, change):
    change = CentralInvoiceChange.objects.select_for_update().select_related("invoice").get(pk=change.pk)
    if not can_review_change(request.user, change):
        raise BusinessError("این پیشنهاد اصلاح منتظر تأیید شما نیست.")
    inv = CentralInvoice.objects.select_for_update().get(pk=change.invoice_id)
    if change.is_void_request:                           # T-066 (D-084 extended): approved void request
        change.status, change.reviewed_by, change.reviewed_at = CentralInvoiceChange.Status.APPROVED, request.user, timezone.now()
        change.save()
        audit.log(request, "central_invoice.change_approve", obj=change, location=inv.location, before=inv.snapshot(),
                  after=change.snapshot(), summary=f"تأیید پیشنهاد ابطال فاکتور مرکزی {format_amount(inv.amount)} ریال")
        _do_void(request, inv, f"{change.void_reason} (پیشنهاد {change.get_side_display()}، تأیید طرف مقابل)"[:300])
        return inv
    before = inv.snapshot()
    calcs = None
    if inv.is_items:
        # T-092 (D-108): the proposed lines replace the invoice's lines in THIS transaction, priced with the versions
        # stored in the proposal (never re-priced). After «شروع رسمی» the amount must be exactly the computed one.
        if change.lines_json is None:
            raise BusinessError(ITEMS_ONLY_MSG)
        calcs = _lines_from_json(change.lines_json)
        computed = item_total(calcs)
        if computed != change.computed_amount:
            raise BusinessError("ردیف‌های این پیشنهاد دیگر با مبلغ محاسبه‌شده‌ی آن یکی نیستند؛ پیشنهاد را رد کنید و "
                                "دوباره ثبت کنید.")
        _check_final_amount(computed, change.amount)
    for f in CentralInvoiceChange.FIELDS:
        setattr(inv, f, getattr(change, f))
    if calcs is not None:
        inv.computed_amount = change.computed_amount
    inv.updated_by, inv.updated_at = change.created_by, timezone.now()
    inv.save()                                           # stays CONFIRMED: the new values count from now on
    if calcs is not None:
        _write_lines(request, inv, calcs, user=change.created_by)
    change.status, change.reviewed_by, change.reviewed_at = CentralInvoiceChange.Status.APPROVED, request.user, timezone.now()
    change.save()
    audit.log(request, "central_invoice.change_approve", obj=inv, location=inv.location, before=before,
              after=inv.snapshot(), summary=f"تأیید پیشنهاد اصلاح فاکتور مرکزی: {format_amount(before['amount'])} ← "
                                            f"{format_amount(inv.amount)} ریال")
    return inv


@transaction.atomic
def reject_change(request, change, reason: str):
    change = CentralInvoiceChange.objects.select_for_update().select_related("invoice").get(pk=change.pk)
    if not can_review_change(request.user, change):
        raise BusinessError("این پیشنهاد اصلاح منتظر تأیید شما نیست.")
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل رد پیشنهاد را بنویسید.")
    before = change.snapshot()
    change.status, change.review_note = CentralInvoiceChange.Status.REJECTED, reason[:300]
    change.reviewed_by, change.reviewed_at = request.user, timezone.now()
    change.save()
    audit.log(request, "central_invoice.change_reject", obj=change, location=change.invoice.location, before=before,
              after=change.snapshot(), summary=f"رد پیشنهاد اصلاح فاکتور مرکزی. دلیل: {reason}")


def _close_open_change(request, invoice, why):
    """An owner edit / a void ends an open proposal (kept as history, «کنار گذاشته‌شده»)."""
    ch = open_change(invoice)
    if ch is None:
        return
    before = ch.snapshot()
    ch.status, ch.review_note = CentralInvoiceChange.Status.WITHDRAWN, why
    ch.reviewed_by, ch.reviewed_at = request.user, timezone.now()
    ch.save()
    audit.log(request, "central_invoice.change_withdraw", obj=ch, location=invoice.location, before=before,
              after=ch.snapshot(), summary=f"پیشنهاد اصلاح کنار گذاشته شد: {why}")


def awaiting_changes(user, location):
    """Open proposals of `location` waiting for THIS user's approval."""
    qs = (CentralInvoiceChange.objects.filter(invoice__location=location, status=CentralInvoiceChange.Status.PENDING)
          .select_related("invoice", "created_by"))
    return [c for c in qs if can_review_change(user, c)]


def open_changes(location):
    return list(CentralInvoiceChange.objects.filter(invoice__location=location, status=CentralInvoiceChange.Status.PENDING)
                .select_related("invoice", "created_by"))


def pending_changes():
    """Every open proposal of every active branch (owner dashboard)."""
    return list(CentralInvoiceChange.objects.filter(status=CentralInvoiceChange.Status.PENDING,
                                                    invoice__location__is_active=True)
                .select_related("invoice__location", "created_by"))


def pending_invoices():
    """T-042 (owner): every pending central invoice of every active branch, with its branch (owner dashboard)."""
    return list(CentralInvoice.objects.filter(is_void=False, status=S.PENDING, location__is_active=True)
                .select_related("location", "created_by").order_by("location__sort_order", "location_id",
                                                                    "invoice_date", "id"))


def awaiting(user, location):
    """Invoices of `location` waiting for THIS user's confirmation."""
    qs = CentralInvoice.objects.filter(location=location, is_void=False, status=S.PENDING).select_related("created_by")
    return [i for i in qs if can_review(user, i)]


# ------------------------------------------------------------------ guards used by the branch app

def check_closing_person_amounts(closing):
    """Called by apps/branch/services.save_closing after the «اشخاص» rows of a closing are replaced: a person's
    new total in this closing may not fall below what was already paid to the central office from it.
    T-055 (owner, BACKLOG): only the person's rows «بابت حساب مرکزی» count (the SAME row as sources_for_day and
    check_payment_caps); a row on the branch's own supplier account is not a source of a central payment."""
    totals = {}
    for l in closing.person_lines.filter(superseded_at__isnull=True, account__isnull=False,
                                         account__location__isnull=True):
        totals[l.person_id] = totals.get(l.person_id, 0) + l.amount
    used = (CentralPayment.objects.filter(closing=closing, is_void=False)
            .values("person_id", "person__name").annotate(s=Sum("amount")))
    for u in used:
        if totals.get(u["person_id"], 0) < u["s"]:
            raise BusinessError(f"از «پوز {u['person__name']}» این گزارش {format_amount(u['s'])} ریال بابت پرداخت به "
                                f"مرکزی استفاده شده است؛ مبلغ آن را نمی‌توان کمتر از این عدد کرد. "
                                f"ابتدا پرداخت مربوط را در «حساب با مرکزی» باطل کنید.")


def check_payment_caps(payment):
    """T-043 (finance-reviewer T-042): THE ONE double-use guard for an EDITED central payment (owner ✎), the same cap
    as creating one (save_payments / barats): all live payments of one «پوز X» row of a report may not exceed that row,
    and all live payments from one expense may not exceed the expense (a payment that CREATED its expense follows it —
    sync_auto_expense — and is not capped). Blocking, also for the owner (D-040: double-use guards stay)."""
    if payment.is_void:
        return
    if payment.closing_id and payment.person_id:
        # the SAME row as creation (sources_for_day): current «اشخاص» rows of this person on a CENTRAL account only —
        # rows on the branch's own supplier account are already counted there (finance-reviewer T-043)
        row = (CashClosingPersonLine.objects
               .filter(closing_id=payment.closing_id, person_id=payment.person_id, superseded_at__isnull=True,
                       account__isnull=False, account__location__isnull=True)
               .aggregate(s=Sum("amount"))["s"] or 0)
        used = person_pos_used(payment.closing_id, payment.person_id)
        if used > row:
            raise BusinessError(f"جمع پرداخت‌های به مرکزی از این «پوز» ({format_amount(used)} ریال) از ردیف «بابت حساب "
                                f"مرکزی» همان گزارش ({format_amount(row)} ریال) بیشتر می‌شود؛ یک پول دو بار حساب "
                                "نمی‌شود. چیزی ذخیره نشد.")
        if payment.paid_on != payment.closing.business_date:
            raise BusinessError("تاریخ این پرداخت همان روز گزارش صندوقِ منبع آن است و جدا عوض نمی‌شود. چیزی ذخیره نشد.")
    if payment.expense_id and not payment.auto_expense:
        e = Expense.objects.get(pk=payment.expense_id)
        used = expense_used(e.pk)
        if payment.paid_on != e.expense_date:
            raise BusinessError("تاریخ این پرداخت همان روز هزینه‌ی منبع آن است و جدا عوض نمی‌شود. چیزی ذخیره نشد.")
        if e.is_void or used > e.amount:
            raise BusinessError(f"جمع پرداخت‌های به مرکزی از این هزینه ({format_amount(used)} ریال) از مبلغ خود هزینه "
                                f"({format_amount(e.amount)} ریال) بیشتر می‌شود؛ یک پول دو بار حساب نمی‌شود. "
                                "چیزی ذخیره نشد.")


# ------------------------------------------------------------------ T-101 (owner, D-119): one document, one truth
# An expense and the central payments made FROM it. THE ONE rule of which payments follow the expense (amount, date,
# void — in the same transaction, sync_auto_payment) and which stay as typed (the double-use guard keeps them):
#   follows  a payment that created the expense (auto_expense, T-029);
#            the central payment of a «پرداخت به تأمین‌کننده‌ی مرکزی» (barat origin SUPPLIER: expense + barat + central
#            payment are ONE document) — its part = the expense minus the other live payments from it;
#            a plain payment (with or without a hand-made barat) that is the ONLY live payment and equals the WHOLE
#            expense.
#   fixed    every other live payment (a partial payment stays as typed).

@dataclass
class ExpenseLinks:
    follow: list            # [CentralPayment] that follow the expense
    fixed: list             # [CentralPayment] that stay as typed

    @property
    def fixed_sum(self):
        return sum(p.amount for p in self.fixed)

    def target(self, expense, p):
        """The amount payment `p` (a follower) must have for this expense."""
        return expense.amount if p.auto_expense else expense.amount - self.fixed_sum


def _origin(p):
    b = p.barat_obj
    return b.origin if b is not None else ""


def expense_links(expense, as_amount=None) -> ExpenseLinks:
    """Live central payments from `expense`, split into followers and fixed ones (see above). `as_amount` = the
    expense amount the «whole expense» test compares with (the STORED amount before an edit; default: current)."""
    live = list(CentralPayment.objects.filter(expense_id=expense.pk, is_void=False).select_related("barat")
                .order_by("id"))
    return _split_links(expense, live, as_amount)


def _split_links(expense, live, as_amount=None) -> ExpenseLinks:
    """The pure part of expense_links (also used in bulk by mismatched_documents): `live` = the expense's live
    payments in id order, their barat selected."""
    from apps.parties.models import Barat
    follow, fixed = [], []
    supplier_taken = False
    for p in live:
        if p.auto_expense:
            follow.append(p)
        elif _origin(p) == Barat.Origin.SUPPLIER and not supplier_taken:
            follow.append(p)
            supplier_taken = True
        else:
            fixed.append(p)
    if not follow and len(fixed) == 1 and fixed[0].amount == (expense.amount if as_amount is None else as_amount):
        follow, fixed = fixed, []                       # the whole expense paid by one plain payment
    return ExpenseLinks(follow, fixed)


def doc_mismatch(expense, links=None) -> list:
    """T-101: the followers of a LIVE expense whose amount / date (or their barat's) differ from what the rule says —
    old records written before D-119 (some corrected by hand). Never fixed silently: the owner picks the right figure
    (resolve_doc). Returns [CentralPayment]."""
    if expense.is_void:
        return []
    links = links or expense_links(expense)
    out = []
    for p in links.follow:
        b = p.barat_obj
        if p.auto_expense or _origin(p) == "supplier_payment":
            if (p.amount, p.paid_on) != (links.target(expense, p), expense.expense_date) or (
                    b is not None and (b.amount, b.barat_date, b.is_void) != (p.amount, p.paid_on, False)):
                out.append(p)
    return out


def mismatch_message(user):
    from apps.core.names import OWNER
    if getattr(user, "is_owner", False):
        return ("مبلغ یا تاریخ این هزینه با پرداخت به مرکزیِ همراهش یکی نیست (ثبت قدیمی). اول در صفحه‌ی همین هزینه "
                "مبلغ درست را انتخاب کنید. چیزی ذخیره نشد.")
    return (f"مبلغ این هزینه با پرداخت به مرکزیِ همراهش یکی نیست (ثبت قدیمی)؛ {OWNER} باید مبلغ درست را تأیید کند. "
            "چیزی ذخیره نشد.")


def check_expense_change(expense, new_amount=None, new_date=None, voiding=False, user=None, by_invoice=False):
    """Before an expense (the STORED one) is edited or voided. T-101 (D-119): its followers (expense_links) change with
    it, so they never block; a payment that stays as typed (fixed) keeps the double-use guard: the expense then keeps
    its day, is not voided, and keeps at least that amount — a «پرداخت به تأمین‌کننده‌ی مرکزی» beside such a payment
    keeps more than zero. An old mismatched document is changed only after the owner picked the right figure
    (resolve_doc); the owner may still void it (all three together)."""
    if not by_invoice:            # T-110 (D-130): money made by a branch invoice changes only with it
        from apps.warehouse.bought import refuse_made
        refuse_made(expense)
    links = expense_links(expense)
    # finance-reviewer T-101 BLOCKER: ANY save of a mismatched live expense (also only its note / time / card) would
    # make its followers take the expense's figure — so every save is refused until the owner picked (resolve_doc)
    if doc_mismatch(expense, links) and not (voiding and getattr(user, "is_owner", False)):
        raise BusinessError(mismatch_message(user))
    used = links.fixed_sum
    if not used:
        return
    where = ("«حساب با مرکزی» (یا اگر تسویه‌ی مرکزی است، همان تسویه)")
    if new_date is not None and new_date != expense.expense_date:
        raise BusinessError(f"از این هزینه پرداخت دیگری به مرکزی ({format_amount(used)} ریال) هم ثبت شده است؛ تاریخ آن "
                            f"را نمی‌توان تغییر داد. اول آن پرداخت را در {where} باطل کنید.")
    if voiding:
        raise BusinessError(f"از این هزینه پرداخت دیگری به مرکزی ({format_amount(used)} ریال) هم ثبت شده است. "
                            f"اول آن پرداخت را در {where} باطل کنید.")
    if new_amount is None:
        return
    supplier = any(not p.auto_expense for p in links.follow)
    if supplier and new_amount - used <= 0:
        raise BusinessError(f"از این هزینه {format_amount(used)} ریال پرداخت دیگری به مرکزی هم ثبت شده است؛ مبلغ باید "
                            f"بیشتر از این عدد بماند تا سهم تسویه‌ی مرکزی صفر یا منفی نشود.")
    if new_amount < used:
        raise BusinessError(f"از این هزینه {format_amount(used)} ریال بابت پرداخت به مرکزی استفاده شده است؛ "
                            f"مبلغ آن نمی‌تواند کمتر از این عدد باشد.")


# ------------------------------------------------------------------ T-025 owner card (display only)

@dataclass
class DebtSummary:
    rows: list               # [(Location, Balance)]

    @property
    def total(self):
        """Signed Σ of the branch balances: + = branches owe central (central's receivable)."""
        return sum(b.balance for _, b in self.rows)

    @property
    def missing(self):
        """Branches without a central opening: `balance` takes the opening as 0, so the card says so («ناقص»)."""
        return [loc for loc, b in self.rows if b.opening_obj is None]


def branches_debt(locations, as_of: date | None = None) -> DebtSummary:
    """Every branch's balance with central from THE ONE `balances` above; nothing new is calculated or stored."""
    locations = list(locations)
    figures = balances(locations, as_of)
    return DebtSummary([(loc, figures[loc.pk]) for loc in locations])


# ------------------------------------------------------------------ T-029: payment of the debt, recorded directly

DIRECT_CATEGORY = "پرداخت به مرکزی"
DIRECT_CARD, DIRECT_POS = "card", "pos"
DIRECT_SUPPLIER = "supplier"      # T-101 (D-119): a «پرداخت به تأمین‌کننده‌ی مرکزی» (expense + barat + this payment)


def direct_cards(location):
    """Cards a direct payment may be taken from: the branch's active main sources (POS / deposit / cash)."""
    from apps.branch.models import PaymentSource
    return list(PaymentSource.objects.filter(location=location, is_active=True)
                .exclude(kind=PaymentSource.Kind.OTHER).order_by("sort_order", "id"))


def direct_pos_persons(location):
    """«پوز X» of the branch whose supplier has an active CENTRAL account: an amount on it in the cash report pays the
    branch's debt to central (automatic barat, T-014 / D-032)."""
    from apps.parties.models import PartyAccount
    people = branch_services.active_persons(location)
    central = set(PartyAccount.objects.filter(counterparty__in=[p.counterparty_id for p in people], is_active=True,
                                              location__isnull=True).values_list("counterparty_id", flat=True))
    return [p for p in people if p.counterparty_id in central]


def _live_closing(location, day, shift):
    from apps.branch.models import CashClosing
    return CashClosing.objects.filter(location=location, business_date=day, shift=shift, is_void=False).first()


def _pos_target_shift(location, day, shift):
    """A live «کل شیفت» holds every row of the day (T-024): a POS payment then always goes into it."""
    from apps.branch.models import CashClosing
    if _live_closing(location, day, CashClosing.Shift.FULL):
        return CashClosing.Shift.FULL
    try:
        shift = int(shift)
    except (TypeError, ValueError):
        shift = None
    # finance-reviewer BLOCKER (T-029): a direct payment NEVER creates a «کل شیفت» — a new full report would cover the
    # day's real shift reports and drop their money out of every total. «جمع» is used only when it already exists.
    if shift not in (CashClosing.Shift.FIRST, CashClosing.Shift.SECOND):
        raise BusinessError("ستون گزارش صندوق را انتخاب کنید (ناهار یا شام؛ اگر «کل شیفت» ثبت شده باشد خودکار همان است).")
    return shift


def _closing_lines_with(closing, person_id, new_central_total):
    """The complete new «اشخاص» list of `closing`: every row kept, except this person's rows «بابت حساب مرکزی», which
    become ONE row of `new_central_total` (none when 0)."""
    out = []
    for l in branch_services.current_person_lines(closing):
        central = bool(l.account_id and l.account.is_central)
        if l.person_id == person_id and central:
            continue
        out.append(branch_services.PersonLine(l.person_id, l.amount, "central" if central else "branch"))
    if new_central_total > 0:
        out.append(branch_services.PersonLine(person_id, new_central_total, "central"))
    return out


def _person_central_total(closing, person_id):
    if closing is None:
        return 0
    return sum(l.amount for l in branch_services.current_person_lines(closing)
               if l.person_id == person_id and l.account_id and l.account.is_central)


def _save_pos_row(request, *, location, day, shift, person_id, new_total):
    """Writes the cash-report row through THE ONE save_closing (rows superseded, automatic barat, audit). A day
    without a report of that column gets one with every amount empty (= 0, owner 1405/09/21) and this row only,
    marked auto_created (shown «ناقص», T-029a) until the report itself is saved."""
    from apps.branch.models import CashFieldDef
    closing = _live_closing(location, day, shift)
    manual = {f.code: 0 for f in branch_services.closing_fields(location) if f.kind == CashFieldDef.Kind.MANUAL}
    if closing is not None:
        for v in closing.values.select_related("field"):
            if v.field.code in manual:
                manual[v.field.code] = v.amount
        lines = _closing_lines_with(closing, person_id, new_total)
    else:
        lines = [branch_services.PersonLine(person_id, new_total, "central")] if new_total > 0 else []
    return branch_services.save_closing(request, location=location, closing=closing, business_date=day, shift=shift,
                                        manual_values=manual, new_receivables=[], payments=[],
                                        note=closing.note if closing else "", person_lines=lines, auto_created=True)


def _auto_barat_payment(closing, person_id):
    from apps.parties.models import Barat
    b = (Barat.objects.filter(closing=closing, person_id=person_id, origin=Barat.Origin.CLOSING, is_void=False)
         .select_related("central_payment").first())
    return b.central_payment if b else None


@transaction.atomic
def pay_direct(request, *, location, day, method, amount, note="", source=None, person=None, shift="", client_token=None):
    """T-029 (owner): «پرداخت بدهی به مرکزی» recorded on the central page even when that day's cash report or card
    expense does not exist yet. The system writes the other side itself, on the same day, as ONE record:
      card -> an expense on the chosen card (category «پرداخت به مرکزی») + a central payment linked to it
              (auto_expense): the card goes down once, the debt goes down once;
      pos  -> the counterparty's «پوز X» row «بابت حساب مرکزی» in that day's cash report; the automatic barat
              (parties.sync_closing_barats) is the central payment.
    The double-use guards stay (an expense / a «پوز X» row is never used twice). Returns the CentralPayment.
    T-029a: a resubmitted form (same client_token) returns the payment already recorded; nothing is written again."""
    from apps.branch import review
    note = (note or "").strip()[:300]
    if not amount or amount <= 0:
        raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
    if not can_act_for(request.user, location) or request.user.acts_central:
        raise BusinessError(named("ثبت پرداخت به مرکزی فقط برای مدیر همین شعبه یا مالک مجاز است."))
    check_edit_day(request.user, location, day)
    lock_location(location)          # serialises two submits of the same form: the second one finds the token below
    client_token = (client_token or "").strip()[:64] or None
    if client_token:
        done = CentralPayment.objects.filter(client_token=client_token, location=location).first()
        if done is not None:
            if done.is_void:
                raise BusinessError("این فرم قبلاً ثبت شده است؛ صفحه را دوباره باز کنید.")
            return done
        if CentralPayment.objects.filter(client_token=client_token).exists():
            raise BusinessError("فرم نامعتبر است؛ صفحه را دوباره باز کنید.")
    if method == DIRECT_CARD:
        if source is None or source.location_id != location.pk:
            raise BusinessError("کارت را از کارت‌های همین شعبه انتخاب کنید.")
        if not source.is_active:
            soft("این کارت غیرفعال است.", user=request.user)
        e = Expense.objects.create(
            location=location, expense_date=day, expense_time=timezone.localtime().time().replace(second=0, microsecond=0),
            amount=amount, description=("پرداخت بدهی به مرکزی" + (f" — {note}" if note else ""))[:300],
            category=DIRECT_CATEGORY, payment_source=source, created_by=request.user)
        audit.log(request, "expense.create", obj=e, location=location, after=e.snapshot(),
                  summary=f"هزینه {format_amount(e.amount)} ریال — {e.description} (ساخته‌شده با پرداخت به مرکزی)")
        review.on_expense_saved(request, e)
        p = CentralPayment.objects.create(location=location, paid_on=day, amount=amount, note=note,
                                          source_kind=PK.EXPENSE, expense=e, auto_expense=True, created_by=request.user,
                                          client_token=client_token)
        audit.log(request, "central_payment.create", obj=p, location=location, after=p.snapshot(),
                  summary=f"پرداخت به مرکزی {format_amount(amount)} ریال از «{source.card_label}» (هزینه‌ی همان روز ساخته شد)")
        return p
    if method == DIRECT_POS:
        if person is None or person.location_id != location.pk or person.pk not in {p.pk for p in direct_pos_persons(location)}:
            raise BusinessError("«پوز» طرف‌حسابی را انتخاب کنید که حساب مرکزی دارد.")
        shift = _pos_target_shift(location, day, shift)
        closing = _live_closing(location, day, shift)
        total = _person_central_total(closing, person.pk) + amount
        closing = _save_pos_row(request, location=location, day=day, shift=shift, person_id=person.pk, new_total=total)
        p = _auto_barat_payment(closing, person.pk)
        if p is None:
            raise BusinessError("ردیف «پوز» در گزارش صندوق ثبت شد اما پرداخت به مرکزی ساخته نشد؛ گزارش صندوق را بررسی کنید.")
        if client_token:       # the row's one automatic payment carries the latest submit's token
            CentralPayment.objects.filter(pk=p.pk).update(client_token=client_token)
        return p
    raise BusinessError("روش پرداخت را انتخاب کنید (پوز طرف‌حساب در گزارش صندوق یا هزینه از کارت).")


def direct_kind(payment):
    """"card" / "pos" when the payment can be edited from the central page (T-029 two-way), else ""."""
    if payment.is_void:
        return ""
    if payment.auto_expense and payment.expense_id:
        return DIRECT_CARD
    b = payment.barat_obj
    from apps.parties.models import Barat
    if b is not None and b.origin == Barat.Origin.CLOSING and b.closing_id:
        return DIRECT_POS
    if b is not None and b.origin == Barat.Origin.SUPPLIER and payment.expense_id:
        return DIRECT_SUPPLIER
    return ""


@transaction.atomic
def edit_direct(request, payment, *, amount, day=None, note=None):
    """Edit from the central page; the other side follows in the same transaction (one record)."""
    if not amount or amount <= 0:
        raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
    kind = direct_kind(payment)
    loc = payment.location
    lock_location(loc)
    if kind == DIRECT_SUPPLIER:          # T-101: the expense leads; its barat and this payment follow
        e = payment.expense
        day = day or e.expense_date
        check_edit_day(request.user, loc, e.expense_date)
        check_edit_day(request.user, loc, day)
        others = expense_links(e).fixed_sum
        check_expense_change(e, new_amount=amount + others, new_date=day, user=request.user)
        eb = e.snapshot()
        e.amount, e.expense_date, e.updated_by, e.updated_at = amount + others, day, request.user, timezone.now()
        e.save()
        audit.log(request, "expense.update", obj=e, location=loc, before=eb, after=e.snapshot(),
                  summary=f"ویرایش پرداخت به تأمین‌کننده‌ی مرکزی (هزینه + تسویه + پرداخت با هم) — "
                          f"{format_amount(amount)} ریال")
        sync_auto_payment(request, e, old_amount=eb["amount"])
        payment.refresh_from_db()
        return payment
    if kind == DIRECT_CARD:
        e = payment.expense
        day = day or e.expense_date
        check_edit_day(request.user, loc, e.expense_date)
        check_edit_day(request.user, loc, day)
        # T-102 part 5: the same guard as DIRECT_SUPPLIER — an old mismatched document is refused (resolve_doc first)
        check_expense_change(e, new_amount=amount, new_date=day, user=request.user)
        eb = e.snapshot()
        e.amount, e.expense_date, e.updated_by, e.updated_at = amount, day, request.user, timezone.now()
        if note is not None:
            e.description = ("پرداخت بدهی به مرکزی" + (f" — {note.strip()}" if note.strip() else ""))[:300]
        e.save()
        audit.log(request, "expense.update", obj=e, location=loc, before=eb, after=e.snapshot(),
                  summary=f"ویرایش هزینه‌ی پرداخت به مرکزی (همراه با پرداخت) — {format_amount(amount)} ریال")
        sync_auto_payment(request, e, note=note)
        payment.refresh_from_db()
        return payment
    if kind == DIRECT_POS:
        b = payment.barat_obj
        closing = b.closing
        check_edit_day(request.user, loc, closing.business_date)
        total = _person_central_total(closing, b.person_id) - payment.amount + amount
        closing = _save_pos_row(request, location=loc, day=closing.business_date, shift=closing.shift,
                                person_id=b.person_id, new_total=max(total, 0))
        return _auto_barat_payment(closing, b.person_id)
    raise BusinessError("این پرداخت از صفحه‌ی خودش (هزینه، کارت یا گزارش صندوق) اصلاح می‌شود.")


@transaction.atomic
def void_direct(request, payment, reason):
    """Void from the central page. card: the payment AND its expense; pos: the «پوز» row leaves the cash report (its
    automatic barat and payment are voided by sync_closing_barats). Other payments: the existing void_payment."""
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل ابطال را بنویسید.")
    kind = direct_kind(payment)
    loc = payment.location
    b = payment.barat_obj
    if b is not None and b.origin != "closing" and not payment.is_void:
        # T-101: a barat and its payment are one document (a supplier payment also with its expense): void_barat
        # voids them together — never a dead end «void it elsewhere»
        from apps.parties.services import void_barat
        void_barat(request, b, reason)
        return
    if kind == DIRECT_CARD:
        e = payment.expense
        check_edit_day(request.user, loc, e.expense_date)
        eb = e.snapshot()
        e.is_void, e.voided_by, e.voided_at, e.void_reason = True, request.user, timezone.now(), reason[:300]
        e.save()
        audit.log(request, "expense.void", obj=e, location=loc, before=eb, after=e.snapshot(),
                  summary=f"ابطال هزینه {format_amount(e.amount)} ریال همراه با پرداخت به مرکزی. دلیل: {reason}")
        sync_auto_payment(request, e)
        return
    if kind == DIRECT_POS:
        b = payment.barat_obj
        closing = b.closing
        check_edit_day(request.user, loc, closing.business_date)
        lock_location(loc)
        audit.log(request, "central_payment.void", obj=payment, location=loc, before=payment.snapshot(),
                  summary=f"ابطال پرداخت به مرکزی {format_amount(payment.amount)} ریال از صفحه‌ی حساب با مرکزی "
                          f"(ردیف «پوز» گزارش صندوق برداشته شد). دلیل: {reason}")
        total = _person_central_total(closing, b.person_id) - payment.amount
        _save_pos_row(request, location=loc, day=closing.business_date, shift=closing.shift,
                      person_id=b.person_id, new_total=max(total, 0))
        return
    void_payment(request, payment, reason)


def _follow_barat(request, p, why):
    """The barat of a follower payment takes the payment's amount, date and void state (same transaction)."""
    from apps.parties.models import Barat
    b = Barat.objects.filter(central_payment=p).first()
    if b is None:
        return
    before = b.snapshot()
    if p.is_void and not b.is_void:
        b.is_void, b.voided_by, b.voided_at, b.void_reason = True, request.user, timezone.now(), p.void_reason[:300]
        action = "barat.void"
    elif not p.is_void:
        b.amount, b.barat_date = p.amount, p.paid_on
        if b.is_void:
            b.is_void, b.voided_by, b.voided_at, b.void_reason = False, None, None, ""
        b.updated_by, b.updated_at = request.user, timezone.now()
        action = "barat.update"
    else:
        return
    if b.snapshot() == before:
        return
    b.save()
    audit.log(request, action, obj=b, location=b.location, before=before, after=b.snapshot(),
              summary=f"تسویه مرکزی {b.number} هم‌گام با {why} — {format_amount(b.amount)} ریال")


def sync_auto_payment(request, expense, note=None, old_amount=None):
    """T-029 two-way: after an expense is edited / voided (cards page, expense page, owner pencil, central page), the
    payments that follow it (expense_links: auto payment, the supplier payment's central payment and barat, a plain
    payment of the whole expense) take the same day and their amount, or are voided with it — in the same transaction,
    under the branch lock. `old_amount` = the expense amount BEFORE the edit (the «whole expense» test). Payments
    that stay as typed are not touched (check_expense_change guarded them before the save)."""
    lock_location(expense.location)
    links = expense_links(expense, as_amount=old_amount)
    for p in links.follow:
        before = p.snapshot()
        if expense.is_void:
            p.is_void, p.voided_by, p.voided_at = True, request.user, timezone.now()
            p.void_reason = f"ابطال هزینه‌ی همراه: {expense.void_reason}"[:300]
            action, what = "central_payment.void", "ابطال"
        else:
            target = links.target(expense, p)
            if target <= 0:
                raise BusinessError("سهم این پرداخت از هزینه صفر یا منفی می‌شود (پرداخت دیگری هم از همین هزینه هست). "
                                    "چیزی ذخیره نشد.")
            p.amount, p.paid_on = target, expense.expense_date
            if note is not None and p.auto_expense:
                p.note = note.strip()[:300]
            action, what = "central_payment.update", "اصلاح"
        if p.snapshot() != before:
            p.save()
            audit.log(request, action, obj=p, location=p.location, before=before, after=p.snapshot(),
                      summary=f"{what} پرداخت به مرکزی همراه با هزینه‌ی «{expense.description}» — "
                              f"{format_amount(p.amount)} ریال")
        _follow_barat(request, p, f"هزینه‌ی «{expense.description}»")


def payment_follows_expense(payment, old_amount=None) -> bool:
    """T-101: does the expense follow an edit of this payment (owner ✎ on the payment or its barat)? Yes for the auto
    payment, the supplier payment's central payment, and a plain payment that was the whole expense (`old_amount` =
    the payment's amount BEFORE the edit)."""
    if not payment.expense_id or payment.is_void:
        return False
    e = Expense.objects.get(pk=payment.expense_id)
    if payment.auto_expense or _origin(payment) == "supplier_payment":
        # the same rule as _split_links (only the FIRST supplier payment of an expense follows it)
        return payment.pk in {p.pk for p in expense_links(e).follow}
    others = CentralPayment.objects.filter(expense_id=e.pk, is_void=False).exclude(pk=payment.pk)
    return not others.exists() and (payment.amount if old_amount is None else old_amount) == e.amount


def sync_auto_expense(request, payment, old_amount=None):
    """T-029 / T-101 (D-119) reverse direction: the owner's ✎ on a payment (or its barat) that follows its expense —
    the expense takes the payment's day and amount (+ the other live payments from it, which stay as typed), and the
    barat follows the payment. Never more than one real payment counted (check_payment_caps runs after this)."""
    if not payment_follows_expense(payment, old_amount):
        return
    lock_location(payment.location)
    e = Expense.objects.get(pk=payment.expense_id)
    others = (CentralPayment.objects.filter(expense_id=e.pk, is_void=False).exclude(pk=payment.pk)
              .aggregate(s=Sum("amount"))["s"] or 0) if not payment.auto_expense else 0
    if others and payment.paid_on != e.expense_date:     # finance-reviewer T-101: a fixed payment keeps its day
        raise BusinessError(f"از این هزینه پرداخت دیگری به مرکزی ({format_amount(others)} ریال) هم ثبت شده است؛ تاریخ "
                            "را نمی‌توان تغییر داد. چیزی ذخیره نشد.")
    _follow_barat(request, payment, f"پرداخت به مرکزی #{payment.pk}")
    if (e.amount, e.expense_date) == (payment.amount + others, payment.paid_on):
        return
    before = e.snapshot()
    e.amount, e.expense_date = payment.amount + others, payment.paid_on
    e.updated_by, e.updated_at = request.user, timezone.now()
    e.save()
    audit.log(request, "expense.update", obj=e, location=e.location, before=before, after=e.snapshot(),
              summary=f"اصلاح هزینه همراه با پرداخت به مرکزی — {format_amount(e.amount)} ریال")


def resolve_options(expense):
    """T-101: the distinct (amount, date) figures of an old mismatched document — the expense's own and each
    follower's — for the owner to pick from. [(key, amount, date, label)]."""
    out = [("expense", expense.amount, expense.expense_date, "مبلغ هزینه (کارت)")]
    for p in doc_mismatch(expense):
        out.append((f"p{p.pk}", p.amount, p.paid_on, "مبلغ پرداخت به مرکزی"))
        b = p.barat_obj
        if b is not None and (b.amount, b.barat_date) != (p.amount, p.paid_on):
            out.append((f"b{b.pk}", b.amount, b.barat_date, "مبلغ تسویه‌ی مرکزی (بدهی مرکزی به تأمین‌کننده)"))
    seen, uniq = set(), []
    for o in out:
        if (o[1], o[2]) not in seen:
            seen.add((o[1], o[2]))
            uniq.append(o)
    return uniq


@transaction.atomic
def resolve_doc(request, expense, key):
    """T-101 (owner only): the owner picks the right figure of an old mismatched document; the expense, its central
    payment and barat then all take it (audited). Nothing else changes."""
    if not request.user.is_owner:
        raise BusinessError(named("فقط مالک مبلغ درست را انتخاب می‌کند."))
    lock_location(expense.location)
    expense = Expense.objects.select_for_update().get(pk=expense.pk)
    opts = {o[0]: o for o in resolve_options(expense)}
    if not doc_mismatch(expense) or key not in opts:
        raise BusinessError("این مورد دیگر اختلافی ندارد یا گزینه نامعتبر است.")
    _, amount, day, _ = opts[key]
    links = expense_links(expense)
    follower = doc_mismatch(expense, links)[0]
    new_expense = amount if (key == "expense" or follower.auto_expense) else amount + links.fixed_sum
    if links.fixed and day != expense.expense_date:     # finance-reviewer T-101: a fixed payment keeps its day
        raise BusinessError("از این هزینه پرداخت دیگری به مرکزی هم ثبت شده است؛ تاریخ آن عوض نمی‌شود. گزینه‌ای با "
                            "تاریخ خود هزینه انتخاب کنید.")
    before = expense.snapshot()
    expense.amount, expense.expense_date = new_expense, day
    expense.updated_by, expense.updated_at = request.user, timezone.now()
    expense.save()
    audit.log(request, "expense.update", obj=expense, location=expense.location, before=before,
              after=expense.snapshot(), summary=f"انتخاب مبلغ درست توسط مالک برای سند قدیمی ناهمسان — "
                                                f"{format_amount(expense.amount)} ریال")
    sync_auto_payment(request, expense, old_amount=new_expense)
    if doc_mismatch(expense):
        raise BusinessError("هم‌گام‌سازی کامل نشد؛ چیزی ذخیره نشد.")


def mismatched_documents(location=None) -> list:
    """T-101: live expenses whose document is mismatched (owner's short list, check_central_links). Read only."""
    from apps.parties.models import Barat
    ids = set(CentralPayment.objects.filter(is_void=False, auto_expense=True).values_list("expense_id", flat=True))
    ids |= set(Barat.objects.filter(origin=Barat.Origin.SUPPLIER, expense__isnull=False)
               .values_list("expense_id", flat=True))
    qs = Expense.objects.filter(pk__in=ids, is_void=False).select_related("location", "payment_source")
    if location is not None:
        qs = qs.filter(location=location)
    expenses = list(qs.order_by("expense_date", "id"))
    by_expense = {}
    for p in (CentralPayment.objects.filter(expense_id__in=[e.pk for e in expenses], is_void=False)
              .select_related("barat").order_by("id")):
        by_expense.setdefault(p.expense_id, []).append(p)
    return [e for e in expenses if doc_mismatch(e, _split_links(e, by_expense.get(e.pk, [])))]


# ------------------------------------------------------------------ T-089 (owner, D-105): bulk clear of unconfirmed invoices
# Owner dashboard only. Unconfirmed central <-> branch invoices («در انتظار تأیید» / «نیاز به اصلاح») of ONE branch in a
# date range are VOIDED together (never deleted), each with its own audit entry plus one batch entry
# `central_invoice.bulk_clear`; undo restores exactly the invoices of that batch that are still voided by it.
# Confirmed invoices are never touched, so no balance / debt changes (unconfirmed invoices never counted, balance()).

BULK_CLEAR_REASON = "پاک‌سازی گروهی فاکتورهای تأییدنشده (مالک)"


def unconfirmed_invoices(location, start=None, end=None):
    qs = (CentralInvoice.objects.filter(location=location, is_void=False).exclude(status=S.CONFIRMED)
          .select_related("created_by").order_by("invoice_date", "id"))
    if start:
        qs = qs.filter(invoice_date__gte=start)
    if end:
        qs = qs.filter(invoice_date__lte=end)
    return qs


@transaction.atomic
def bulk_clear(request, *, location, ids, start=None, end=None):
    """Void the ticked unconfirmed invoices (owner only). Returns (batch log, [invoices])."""
    import uuid
    if not request.user.is_owner:
        raise BusinessError(named("این کار فقط از داشبورد مالک مجاز است."))
    ids = {int(i) for i in ids if str(i).isdigit()}
    if not ids:
        raise BusinessError("هیچ فاکتوری انتخاب نشده است.")
    rows = list(unconfirmed_invoices(location, start, end).select_for_update().filter(pk__in=ids))
    if len(rows) != len(ids):
        raise BusinessError("بعضی فاکتورهای انتخاب‌شده دیگر «تأییدنشده» نیستند؛ فهرست را دوباره باز کنید.")
    token = uuid.uuid4().hex[:10]
    reason = f"{BULK_CLEAR_REASON} [{token}]"
    for inv in rows:
        _do_void(request, inv, reason)
    log = audit.log(request, "central_invoice.bulk_clear", location=location,
                    after={"token": token, "ids": [i.pk for i in rows], "total": sum(i.amount for i in rows),
                           "start": start.isoformat() if start else None, "end": end.isoformat() if end else None},
                    summary=f"پاک‌سازی گروهی {len(rows)} فاکتور تأییدنشده‌ی شعبه {location.name}: "
                            f"{format_amount(sum(i.amount for i in rows))} ریال")
    return log, rows


def bulk_clear_batches(location=None, limit=20):
    from apps.core.models import AuditLog
    qs = AuditLog.objects.filter(action="central_invoice.bulk_clear").select_related("actor", "location")
    if location is not None:
        qs = qs.filter(location=location)
    undone = set(AuditLog.objects.filter(action="central_invoice.bulk_clear_undo")
                 .values_list("object_id", flat=True))
    return [(log, str(log.pk) in undone) for log in qs.order_by("-id")[:limit]]


@transaction.atomic
def undo_bulk_clear(request, log_id):
    """Restore the invoices of one batch still voided by it (owner only); each gets its own audit entry."""
    from apps.core.models import AuditLog
    if not request.user.is_owner:
        raise BusinessError(named("این کار فقط از داشبورد مالک مجاز است."))
    log = AuditLog.objects.filter(pk=log_id, action="central_invoice.bulk_clear").first()
    if log is None:
        raise BusinessError("این پاک‌سازی پیدا نشد.")
    if AuditLog.objects.filter(action="central_invoice.bulk_clear_undo", object_id=str(log.pk)).exists():
        raise BusinessError("این پاک‌سازی قبلاً برگشت داده شده است.")
    token = (log.after or {}).get("token", "")
    restored = []
    for inv in CentralInvoice.objects.select_for_update().filter(pk__in=(log.after or {}).get("ids", []), is_void=True,
                                                                 void_reason__endswith=f"[{token}]"):
        before = inv.snapshot()
        inv.is_void, inv.voided_by, inv.voided_at, inv.void_reason = False, None, None, ""
        inv.save()
        audit.log(request, "central_invoice.unvoid", obj=inv, location=inv.location, before=before,
                  after=inv.snapshot(), summary=f"برگشت فاکتور مرکزی {format_amount(inv.amount)} ریال از پاک‌سازی گروهی")
        restored.append(inv)
    # the batch entry is the object of the undo entry (object_id = its pk), so a batch is undone only once
    audit.log(request, "central_invoice.bulk_clear_undo", obj=log, location=log.location,
              after={"batch": log.pk, "ids": [i.pk for i in restored]},
              summary=f"برگشت پاک‌سازی گروهی: {len(restored)} فاکتور دوباره «تأییدنشده» شد.")
    return restored


# ------------------------------------------------------------------ T-092 (owner, D-108): item invoices «فروش به شعبه»
# An ITEM invoice is an ordinary CentralInvoice (origin «items») — still THE ONLY record of the debt — plus its item
# lines (CentralInvoiceLine). Both amounts are stored: `computed_amount` (Σ of the lines, warehouse.pricing) and the
# FINAL `amount` (the debt uses only this one; balance() is unchanged). Before «شروع رسمی» the central side may type a
# different final amount (or must, when an item has no price); after it nobody types an amount — not even the owner:
# a mistake is corrected only by item / packs / partial. Lines and amount are ALWAYS written in one transaction:
# create, edit, two-side edit (propose_item_change → approve_change), void, owner delete / restore (the lines follow
# the invoice), bulk clear. The branch confirms / sends back exactly as for any invoice.

@dataclass
class LineInput:
    item_id: int
    full_packs: int = 0
    partial: object = None              # Decimal kg (kg item) or pieces (piece item), or None
    version_id: int | None = None       # with fixed=True: the stored version of a proposal (None = had no version)
    fixed: bool = False
    purchase: object = None             # with fixed=True (T-093a): the stored purchase price / additives cost of a
    additives: object = None            # proposal line; `stored=False` = an old proposal (use the version's values)
    stored: bool = False


def official_start() -> bool:
    from apps.warehouse.services import official_start as on
    return on()


def item_total(calcs):
    from apps.warehouse.pricing import total_of
    return total_of(calcs)


def _check_final_amount(computed, final):
    """After «شروع رسمی» the final amount IS the computed amount (also for the owner)."""
    if not official_start():
        return
    if computed is None:
        raise BusinessError(named("بعد از «شروع رسمی» مبلغ دستی نوشته نمی‌شود؛ کالایی که قیمت ندارد را مالک اول قیمت‌گذاری کند."))
    if final != computed:
        raise BusinessError("بعد از «شروع رسمی» مبلغ فاکتور کالا دستی تغییر نمی‌کند؛ کالا، تعداد بسته یا کیلو را "
                            "اصلاح کنید.")


def final_amount(computed, typed):
    """The final amount of an item invoice: the computed one, or the typed one before «شروع رسمی»."""
    if official_start():
        _check_final_amount(computed, computed if typed is None else typed)
        return computed
    if typed is None:
        if computed is None:
            raise BusinessError("یکی از کالاها هنوز قیمت ندارد؛ مبلغ نهایی فاکتور را بنویسید.")
        return computed
    if typed <= 0:
        raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
    return typed


def price_lines(invoice_date, inputs, invoice=None):
    """Count and price the lines (warehouse.pricing). A line of an item that the invoice already had keeps the version
    it was priced with (a correction of packs / kg never changes the price); a new item takes the version in force on
    the invoice date. Returns [LineCalc].
    T-093a (owner): a kept line also keeps the purchase price and additives cost it STORED (an old invoice never
    changes, also when it is edited); a new line takes them from warehouse.pricing.inputs_for on the invoice date — the
    same calculation as the live price on the page. Only cold-storage items (never an additive)."""
    from apps.warehouse import pricing
    from apps.warehouse.models import Item, ItemVersion
    if not inputs:
        raise BusinessError("حداقل یک کالا با تعداد بسته یا مقدار وارد کنید.")
    had = {}
    if invoice is not None and invoice.pk:
        had = {l.item_id: l for l in invoice.current_lines().select_related("version")}
    seen, out = set(), []
    for n, li in enumerate(inputs, start=1):
        item = Item.objects.filter(pk=li.item_id).select_related("group").first()
        # T-093g: every goods group may be sold (never an additive); a switched-off group takes no new line
        if item is None or (not item.is_active and item.pk not in had and not li.fixed) or (
                not (item.is_goods and item.group.is_active) and item.pk not in had):   # a stored proposal keeps its items
            raise BusinessError(f"ردیف {jalali.to_fa_digits(n)}: کالا را از فهرست انتخاب کنید.")
        if item.pk in seen:
            raise BusinessError(f"«{item.name}» دو بار آمده است؛ هر کالا یک ردیف (بسته‌ها را با هم بنویسید).")
        seen.add(item.pk)
        over = {}
        if li.fixed:
            version = ItemVersion.objects.filter(pk=li.version_id, item=item).first() if li.version_id else None
            if li.stored:
                over = {"purchase": li.purchase, "additives": li.additives}
        elif item.pk in had:
            version = had[item.pk].version
            over = {"purchase": had[item.pk].purchase_price_used, "additives": had[item.pk].additives_cost_used}
        else:
            version = pricing.version_for(item, invoice_date)
            inp = pricing.inputs_for(item, version, invoice_date)
            over = {"purchase": inp.purchase, "additives": inp.additives}
        try:
            out.append(pricing.compute_line(item, version, int(li.full_packs or 0), li.partial, **over))
        except pricing.LineError as e:
            raise BusinessError(f"ردیف {jalali.to_fa_digits(n)}: {e}")
    return out


def _lines_from_json(rows):
    from decimal import Decimal
    return price_lines(None, [LineInput(item_id=r["item"], full_packs=r["full_packs"],
                                        partial=Decimal(r["partial"]) if r.get("partial") else None,
                                        version_id=r.get("version"), fixed=True, purchase=r.get("purchase"),
                                        additives=r.get("additives"), stored="purchase" in r) for r in rows])


def item_description(calcs) -> str:
    """«فروش کالا: سینه ۲ بسته + ۱٫۵ کیلو، ...» (the invoice's شرح; no price in it)."""
    from apps.warehouse.models import Item
    parts = []
    for c in calcs:
        bits = []
        if c.full_packs:
            bits.append(f"{jalali.to_fa_digits(c.full_packs)} بسته")
        if c.partial:
            unit = "عدد" if c.unit == Item.Unit.PIECE else "کیلو"
            bits.append(f"{jalali.to_fa_digits(format(c.partial.normalize(), 'f')).replace('.', '٫')} {unit}")
        parts.append(f"{c.item.name} {' + '.join(bits)}")
    return ("فروش کالا: " + "، ".join(parts))[:300]


def _write_lines(request, invoice, calcs, user=None):
    """Replace the invoice's current lines (old ones superseded, never deleted)."""
    from .models import CentralInvoiceLine
    now, user = timezone.now(), user or request.user
    CentralInvoiceLine.objects.filter(invoice=invoice, superseded_at__isnull=True).update(
        superseded_at=now, superseded_by=request.user)
    for n, c in enumerate(calcs):
        CentralInvoiceLine.objects.create(
            invoice=invoice, item=c.item, version=c.version, unit=c.unit, full_packs=c.full_packs, partial=c.partial,
            pack_size=c.pack_size, piece_kg=c.piece_kg, qty_kg=c.qty_kg, pieces=c.pieces, unit_price=c.unit_price,
            pack_amount=c.pack_amount, computed_amount=c.amount, purchase_price_used=c.purchase_price,
            additives_cost_used=c.additives_cost, sort_order=n, created_by=user)


def _check_item_writer(user, location):
    from apps.warehouse import parts
    if not parts.is_on("sale"):
        raise BusinessError("«فروش به شعبه» هنوز روشن نشده است.")
    if user_side(user) not in (CentralInvoice.Side.CENTRAL, CentralInvoice.Side.OWNER) or not can_act_for(user, location):
        raise BusinessError(named("فاکتور کالا را فقط مدیر مرکزی (یا مالک) ثبت می‌کند."))


@transaction.atomic
def save_item_invoice(request, *, location, invoice=None, invoice_date, lines, typed_amount=None, external_ref="",
                      note="", no_charge=None) -> CentralInvoice:
    """Create / correct an item invoice (central side or owner): lines + computed + final amount in ONE transaction.
    Same side / window / status rules as save_invoice (_apply_invoice): central → «در انتظار تأیید شعبه», owner →
    confirmed; a CONFIRMED one is changed by the central side only through propose_item_change."""
    _check_item_writer(request.user, location)
    if invoice is not None:
        invoice = CentralInvoice.objects.select_for_update().get(pk=invoice.pk)
        if not invoice.is_items:
            raise BusinessError("این فاکتور کالا ندارد؛ با فرم معمولی اصلاح می‌شود.")
    lock_location(location)
    # T-095 (owner): «بدون هزینه» — only the owner sets or clears it; anyone else keeps the invoice's own flag
    if no_charge is None or not request.user.is_owner:
        if no_charge and not request.user.is_owner:
            raise BusinessError("«بدون هزینه» را فقط مالک ثبت می‌کند.")
        no_charge = bool(invoice.no_charge) if invoice is not None else False
    calcs = price_lines(invoice_date, lines, invoice)
    computed = item_total(calcs)
    final = 0 if no_charge else final_amount(computed, typed_amount)
    data = {"invoice_date": invoice_date, "category": CentralInvoice.Category.STORE, "description": item_description(calcs),
            "amount": final, "note": (note or "").strip()[:500], "external_ref": (external_ref or "").strip()[:64],
            "no_charge": bool(no_charge)}
    invoice, before, action = _apply_invoice(request, location=location, invoice=invoice, data=data,
                                             fields=INVOICE_FIELDS, origin=CentralInvoice.Origin.ITEMS)
    invoice.computed_amount, invoice.no_charge = computed, bool(no_charge)
    invoice.save(update_fields=["computed_amount", "no_charge"])
    _write_lines(request, invoice, calcs)
    changed = " — بدون هزینه (مالک)" if no_charge else "" if computed == final else (
        f" (محاسبه‌شده {format_amount(computed)} ریال، تغییر دستی)" if computed is not None else " (بدون قیمت، مبلغ دستی)")
    audit.log(request, action, obj=invoice, location=location, before=before, after=invoice.snapshot(),
              summary=f"فاکتور کالا {format_amount(final)} ریال{changed} — {invoice.description} ({invoice.status_label})")
    return invoice


@transaction.atomic
def propose_item_change(request, invoice, *, invoice_date, lines, typed_amount=None, external_ref=None, note=None):
    """T-066 two-side edit for an ITEM invoice (central side): the proposal carries the proposed lines and both
    amounts; the invoice keeps counting as it is until the branch (or the owner) approves (approve_change)."""
    user = request.user
    invoice = CentralInvoice.objects.select_for_update().get(pk=invoice.pk)
    if not invoice.is_items:
        raise BusinessError("این فاکتور کالا ندارد.")
    _check_item_writer(user, invoice.location)
    if invoice.no_charge:
        raise BusinessError("فاکتور «بدون هزینه» را فقط مالک اصلاح می‌کند.")
    if not can_propose(user, invoice):
        raise BusinessError("پیشنهاد اصلاح فقط برای فاکتور تأییدشده، از طرف مرکزی و در بازه‌ی مجاز ممکن است.")
    _check_day(user, invoice.location, invoice_date)
    calcs = price_lines(invoice_date, lines, invoice)
    computed = item_total(calcs)
    final = final_amount(computed, typed_amount)
    values = {"invoice_date": invoice_date, "category": invoice.category, "description": item_description(calcs),
              "amount": final, "note": invoice.note if note is None else note.strip()[:500],
              "external_ref": invoice.external_ref if external_ref is None else external_ref.strip()[:64]}
    rows = [c.as_json() for c in calcs]
    if all(values[f] == getattr(invoice, f) for f in CentralInvoiceChange.FIELDS) and \
            [_line_key(c.item.pk, c.full_packs, c.partial) for c in calcs] == \
            [_line_key(l.item_id, l.full_packs, l.partial) for l in invoice.current_lines()]:
        raise BusinessError("چیزی تغییر نکرده است.")
    side = user_side(user)
    _withdraw_own_open(request, invoice, side)
    ch = CentralInvoiceChange.objects.create(invoice=invoice, side=side, created_by=user, lines_json=rows,
                                             computed_amount=computed, **values)
    audit.log(request, "central_invoice.change_request", obj=ch, location=invoice.location, before=invoice.snapshot(),
              after=ch.snapshot(), summary=f"پیشنهاد اصلاح فاکتور کالا {format_amount(invoice.amount)} ← "
                                           f"{format_amount(ch.amount)} ریال — منتظر تأیید {CentralInvoice.Side(ch.other_side).label}")
    return ch


def _line_key(item_id, full_packs, partial):
    return (item_id, full_packs, None if not partial else partial.normalize())


def check_item_record_edit(old, new, user=None):
    """T-092: the ✎ editor on an ITEM invoice. Its lines are never edited there; only the owner may use it at all; after
    «شروع رسمی» its amount is never changed there either (also not by the owner) — only through the item form."""
    if getattr(new, "no_charge", False) != getattr(old, "no_charge", False):
        raise BusinessError("«بدون هزینه» فقط از فرم «فروش به شعبه» و فقط به دست مالک عوض می‌شود.")   # T-095
    if getattr(new, "no_charge", False) and new.amount != 0:
        raise BusinessError("فاکتور «بدون هزینه» مبلغ ندارد؛ برای مبلغ، «بدون هزینه» را در فرم کالا بردارید.")
    if not old.is_items:
        return
    if user is not None and not user.is_owner:
        raise BusinessError(ITEMS_ONLY_MSG)
    if official_start() and new.amount != old.amount:
        raise BusinessError("بعد از «شروع رسمی» مبلغ فاکتور کالا دستی تغییر نمی‌کند؛ از «فروش به شعبه» کالا، بسته یا "
                            "کیلو را اصلاح کنید.")


def line_rows(invoice, user, lines=None):
    """THE ONE visibility rule of item lines (server side): every viewer sees item, packs, partial, amount per pack and
    the line total; ONLY the owner and the central side see the price per kg / per piece; the purchase price only the
    owner and the central side; the screw only the owner (on «کالاها و قیمت‌ها», never here)."""
    from apps.warehouse.models import Item
    sees_price = bool(user.is_owner or user.acts_central)
    out = []
    for l in (lines if lines is not None else invoice.current_lines()):
        row = {"name": l.item.name, "piece": l.unit == Item.Unit.PIECE, "full_packs": l.full_packs, "partial": l.partial,
               "pack_size": l.pack_size, "qty_kg": l.qty_kg, "pieces": l.pieces, "pack_amount": l.pack_amount,
               "amount": l.computed_amount}
        if sees_price:
            row["unit_price"] = l.unit_price
            row["purchase"] = l.purchase_price_used        # T-093a: the price this line was priced with (stored)
        out.append(row)
    return out


def proposed_line_rows(change, user):
    """The proposal's lines with the same visibility as line_rows (nothing stored: priced from the stored versions)."""
    if change.lines_json is None:
        return []

    class _L:                                   # the attributes line_rows reads
        def __init__(self, c):
            self.item, self.unit, self.full_packs, self.partial = c.item, c.unit, c.full_packs, c.partial
            self.pack_size, self.qty_kg, self.pieces, self.pack_amount = c.pack_size, c.qty_kg, c.pieces, c.pack_amount
            self.computed_amount, self.unit_price, self.version = c.amount, c.unit_price, c.version
            self.version_id = c.version.pk if c.version else None
            self.purchase_price_used = c.purchase_price
    try:
        calcs = _lines_from_json(change.lines_json)
    except BusinessError:
        return []
    return line_rows(change.invoice, user, [_L(c) for c in calcs])


def with_proposed(changes, user):
    """T-092: set `.proposed` (the proposed item lines, visibility of line_rows) on each change of an item invoice."""
    for ch in changes:
        if ch is not None and ch.lines_json is not None:
            ch.proposed = proposed_line_rows(ch, user)
    return changes
