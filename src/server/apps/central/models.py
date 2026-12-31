"""
«حساب با مرکزی»: the running account between one branch and the central office (owner request 1405/09/21).

    مانده بدهی شعبه = Σ فاکتورهای ورودی از مرکزی − Σ پرداخت‌های شعبه به مرکزی − Σ برگشت کالا به مرکزی
    (positive = شعبه بدهکار، zero = تسویه، negative = مرکزی بدهکار)

Design notes
- Every record belongs to exactly one branch (Location). A future central-manager dashboard, the central
  warehouse or Sepidar can read the same tables; `external_ref` keeps the other system's document number.
- Amounts are integers in rial. Records are never deleted: they are voided with a reason, and every change
  is written to the audit log.
- A payment always points to the money it came from (a «پوز X» line of a cash closing, or a recorded expense),
  so the owner can trace it. The amount used from one source can never exceed that source's amount
  (apps/central/services.py checks it inside a locked transaction).
"""
from django.db import models
from django.db.models import Q

from apps.branch.models import CashClosing, Expense, PersonAccount, VoidableModel, USER
from apps.core.models import Location


class CentralInvoice(VoidableModel):
    """A delivery invoice from the central office to the branch (a sale of the central office to the branch).
    It increases the branch's debt. Entered by hand for now."""

    class Category(models.TextChoices):
        RAW = "raw", "مواد اولیه"
        COLD = "cold", "سردخانه"
        STORE = "store", "انبار"
        OTHER = "other", "سایر اقلام"

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="central_invoices")
    invoice_date = models.DateField("تاریخ فاکتور", db_index=True)
    category = models.CharField("نوع", max_length=16, choices=Category.choices, default=Category.RAW)
    description = models.CharField("شرح", max_length=300)
    amount = models.BigIntegerField("مبلغ (ریال)")
    note = models.CharField("توضیحات", max_length=500, blank=True)
    # Document number in the central warehouse / Sepidar, for a future connection. Optional.
    external_ref = models.CharField("شماره‌ی فاکتور مرکزی", max_length=64, blank=True)

    class Origin(models.TextChoices):
        MANUAL = "manual", "ثبت دستی"
        TRANSFER = "transfer", "حواله‌ی انبار مرکزی (اتصال آینده)"
        ITEMS = "items", "فروش کالا به شعبه"         # T-092 (D-108): an invoice made of item lines (CentralInvoiceLine)

    # Where the debt event came from. Future warehouse transfers (حواله: سردخانه، برنج، ...) are recorded through
    # services.record_transfer_invoice with origin=transfer; one transfer document = at most one invoice per branch.
    origin = models.CharField("منشأ", max_length=16, choices=Origin.choices, default=Origin.MANUAL)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)
    # T-092 (owner, D-108): item invoices store BOTH amounts — `computed_amount` = Σ of the lines' computed amounts
    # (None: an item had no price, the amount was typed), `amount` = the FINAL amount. The debt uses `amount` only
    # (balance() is unchanged). Null for every other invoice.
    computed_amount = models.BigIntegerField("مبلغ محاسبه‌شده (ریال)", null=True, blank=True)
    # T-095 (owner) part F: «بدون هزینه» — OWNER ONLY, item invoices only: the goods move (stock), the amount is 0, no
    # debt; marked on both sides, logged, undone by the owner's own correction (the flag off = the normal amount again).
    no_charge = models.BooleanField("بدون هزینه", default=False)

    # T-012 (owner 1405/09/23): two-sided confirmation. The side that records an invoice is `created_side`; the
    # OTHER side confirms it (central -> the branch manager; branch -> the central manager). Owner-recorded invoices
    # are confirmed at once. ONLY confirmed invoices count in the balance (services.balance / ledger).
    # Invoices recorded before T-012 were migrated as confirmed (no historic balance changes).
    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار تأیید"
        CONFIRMED = "confirmed", "تأییدشده"
        NEEDS_CORRECTION = "needs_correction", "نیاز به اصلاح"

    class Side(models.TextChoices):
        BRANCH = "branch", "شعبه"
        CENTRAL = "central", "مرکزی"
        OWNER = "owner", "مالک"

    status = models.CharField("وضعیت", max_length=20, choices=Status.choices, default=Status.CONFIRMED, db_index=True)
    created_side = models.CharField("ثبت‌شده توسط", max_length=10, choices=Side.choices, default=Side.BRANCH)
    review_note = models.CharField("دلیل درخواست اصلاح", max_length=300, blank=True)
    reviewed_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-invoice_date", "-id"]
        constraints = [
            models.CheckConstraint(name="central_invoice_amount_positive_or_free",      # T-095: 0 only «بدون هزینه»
                                   condition=Q(amount__gt=0) | (Q(no_charge=True) & Q(amount=0))),
            models.UniqueConstraint(fields=["location", "external_ref"], condition=Q(origin="transfer"),
                                    name="uniq_central_transfer_ref"),
        ]

    def snapshot(self):
        out = {"date": self.invoice_date.isoformat(), "category": self.category, "origin": self.origin, "description": self.description,
               "amount": self.amount, "note": self.note, "external_ref": self.external_ref,
               "is_void": self.is_void, "void_reason": self.void_reason, "status": self.status,
               "created_side": self.created_side, "review_note": self.review_note}
        if self.is_items and self.pk:          # T-092: the lines belong to the invoice's history
            out["computed_amount"] = self.computed_amount
            if self.no_charge:
                out["no_charge"] = True             # T-095
            out["lines"] = [l.snapshot() for l in self.current_lines()]
        return out

    @property
    def is_items(self):
        return self.origin == self.Origin.ITEMS

    @property
    def amount_changed(self):
        """T-092: the final amount differs from the computed one (or there was no computed amount)."""
        return self.is_items and not self.no_charge and self.computed_amount != self.amount

    def current_lines(self):
        return self.lines.filter(superseded_at__isnull=True).select_related("item").order_by("sort_order", "id")

    @property
    def confirming_side(self):
        """Who must confirm: the other side (None for owner-recorded invoices)."""
        return {self.Side.CENTRAL: self.Side.BRANCH, self.Side.BRANCH: self.Side.CENTRAL}.get(self.created_side)

    @property
    def status_label(self):
        if self.status == self.Status.PENDING and self.confirming_side:
            return f"در انتظار تأیید {self.Side(self.confirming_side).label}"
        return self.get_status_display()


class CentralInvoiceChange(models.Model):
    """T-066 (owner, D-084): a proposed edit of a CONFIRMED central invoice, by either side (branch or central). The
    invoice keeps its confirmed values — and its place in the balance — until the OTHER side (or the owner) approves;
    then the proposed values are written to the invoice (audited). Rejected / withdrawn proposals stay as history.
    At most one open proposal per invoice. Never deleted."""

    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار تأیید"
        APPROVED = "approved", "تأییدشده"
        REJECTED = "rejected", "ردشده"
        WITHDRAWN = "withdrawn", "کنار گذاشته‌شده"

    class Kind(models.TextChoices):
        EDIT = "edit", "اصلاح"
        VOID = "void", "ابطال"            # T-066 (owner, D-084 extended): void of a confirmed invoice = a proposal too

    invoice = models.ForeignKey(CentralInvoice, on_delete=models.PROTECT, related_name="changes")
    kind = models.CharField("نوع پیشنهاد", max_length=8, choices=Kind.choices, default=Kind.EDIT)
    void_reason = models.CharField("دلیل ابطال", max_length=300, blank=True)
    side = models.CharField("پیشنهاددهنده", max_length=10, choices=CentralInvoice.Side.choices)
    invoice_date = models.DateField("تاریخ فاکتور")
    category = models.CharField("نوع", max_length=16, choices=CentralInvoice.Category.choices)
    description = models.CharField("شرح", max_length=300)
    amount = models.BigIntegerField("مبلغ (ریال)")
    note = models.CharField("توضیحات", max_length=500, blank=True)
    external_ref = models.CharField("شماره‌ی فاکتور مرکزی", max_length=64, blank=True)
    status = models.CharField("وضعیت", max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    review_note = models.CharField("دلیل", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    # T-092 (owner, D-108): a proposed edit of an ITEM invoice carries its proposed lines (item, version, packs, partial)
    # and the computed amount; on approval the invoice's lines are replaced in the same transaction (approve_change).
    lines_json = models.JSONField("ردیف‌های پیشنهادی", null=True, blank=True)
    computed_amount = models.BigIntegerField("مبلغ محاسبه‌شده (ریال)", null=True, blank=True)

    FIELDS = ("invoice_date", "category", "description", "amount", "note", "external_ref")
    LABELS = {"invoice_date": "تاریخ", "category": "نوع اقلام", "description": "شرح", "amount": "مبلغ",
              "note": "توضیحات", "external_ref": "شماره‌ی فاکتور"}

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(name="central_invoice_change_amount_positive", condition=Q(amount__gt=0)),
            models.UniqueConstraint(fields=["invoice"], condition=Q(status="pending"), name="uniq_open_invoice_change"),
        ]

    def snapshot(self):
        out = {"invoice": self.invoice_id, "side": self.side, "date": self.invoice_date.isoformat(),
               "category": self.category, "description": self.description, "amount": self.amount, "note": self.note,
               "external_ref": self.external_ref, "status": self.status, "review_note": self.review_note,
               "kind": self.kind, "void_reason": self.void_reason}
        if self.lines_json is not None:
            # T-093a: the additives cost of a line is OWNER ONLY — never written into a log
            out["lines"] = [{k: v for k, v in r.items() if k != "additives"} for r in self.lines_json]
            out["computed_amount"] = self.computed_amount
        return out

    @property
    def is_void_request(self):
        return self.kind == self.Kind.VOID

    @property
    def other_side(self):
        return {CentralInvoice.Side.CENTRAL: CentralInvoice.Side.BRANCH,
                CentralInvoice.Side.BRANCH: CentralInvoice.Side.CENTRAL}.get(self.side)

    def diffs(self):
        """[(label, before, after)] of the fields this proposal changes, for «قبل ← بعد» (none for a void request)."""
        out = []
        if self.is_void_request:
            return out
        for f in self.FIELDS:
            old, new = getattr(self.invoice, f), getattr(self, f)
            if old != new:
                if f == "category":
                    old, new = CentralInvoice.Category(old).label, CentralInvoice.Category(new).label
                out.append((self.LABELS[f], old, new, f))
        return out


class CentralInvoiceLine(models.Model):
    """T-092 (owner, D-108): one item line of an ITEM invoice («فروش به شعبه»). It belongs to its CentralInvoice, which
    stays THE ONLY record of the debt (the line has no money effect of its own): void / delete / restore of the invoice
    covers its lines. An edit replaces the lines: the old ones are kept, superseded (never deleted). Each line keeps the
    item version, pack size and prices it was priced with, so a later price or pack change never changes it.
    Stages 2 and 3 (central purchase and stock; branch stock, count, waste) read the LIVE lines: current lines of a
    confirmed, not-void invoice (`live()`)."""
    invoice = models.ForeignKey(CentralInvoice, on_delete=models.PROTECT, related_name="lines")
    item = models.ForeignKey("warehouse.Item", on_delete=models.PROTECT, related_name="invoice_lines")
    version = models.ForeignKey("warehouse.ItemVersion", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    unit = models.CharField("واحد", max_length=8)
    full_packs = models.PositiveIntegerField("بستهٔ کامل", default=0)
    partial = models.DecimalField("بستهٔ ناقص (کیلو یا عدد)", max_digits=12, decimal_places=3, null=True, blank=True)
    pack_size = models.DecimalField("اندازهٔ بسته (کیلو یا عدد)", max_digits=12, decimal_places=3, null=True, blank=True)
    piece_kg = models.DecimalField("وزن یک عدد (کیلو)", max_digits=8, decimal_places=3, null=True, blank=True)
    qty_kg = models.DecimalField("جمع کیلو", max_digits=14, decimal_places=3, null=True, blank=True)
    pieces = models.PositiveIntegerField("جمع عدد", null=True, blank=True)
    unit_price = models.BigIntegerField("قیمت هر کیلو / هر عدد (ریال)", null=True, blank=True)
    pack_amount = models.BigIntegerField("مبلغ هر بسته (ریال)", null=True, blank=True)
    computed_amount = models.BigIntegerField("مبلغ محاسبه‌شده (ریال)", null=True, blank=True)
    # T-093a (owner): the purchase price and the additives cost (for 100 kg bought) this line was priced with — kept so
    # an old invoice never changes, also when it is edited (warehouse.pricing.inputs_for is the one calculation).
    # The additives cost is OWNER ONLY (never shown to anyone else).
    purchase_price_used = models.BigIntegerField(null=True, blank=True)
    additives_cost_used = models.BigIntegerField(null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["invoice", "sort_order", "id"]
        constraints = [models.CheckConstraint(name="central_line_amount_not_negative",
                                              condition=Q(computed_amount__isnull=True) | Q(computed_amount__gte=0))]

    @classmethod
    def live(cls):
        return cls.objects.filter(superseded_at__isnull=True, invoice__is_void=False,
                                  invoice__status=CentralInvoice.Status.CONFIRMED)

    def snapshot(self):
        s = lambda x: None if x is None else str(x)     # noqa: E731
        return {"item": self.item_id, "item_name": self.item.name, "version": self.version_id, "unit": self.unit,
                "full_packs": self.full_packs, "partial": s(self.partial), "pack_size": s(self.pack_size),
                "qty_kg": s(self.qty_kg), "pieces": self.pieces, "unit_price": self.unit_price,
                "pack_amount": self.pack_amount, "computed_amount": self.computed_amount}


class CentralReturn(VoidableModel):
    """«برگشت کالا به مرکزی» (owner decision 1405/09/23): goods sent back from the branch to the central office.
    It reduces the branch's debt WITHOUT any payment: no money source, never a payment or a barat. Entered by the branch
    (within the edit window) or the owner; edited with audit, voided with a reason, never deleted."""
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="central_returns")
    return_date = models.DateField("تاریخ برگشت", db_index=True)
    category = models.CharField("نوع اقلام", max_length=16, choices=CentralInvoice.Category.choices,
                                default=CentralInvoice.Category.RAW)
    description = models.CharField("شرح اقلام برگشتی", max_length=300)
    amount = models.BigIntegerField("مبلغ (ریال)")
    external_ref = models.CharField("شماره‌ی سند برگشت / فاکتور مرجع", max_length=64, blank=True)
    note = models.CharField("توضیحات", max_length=500, blank=True)
    # T-094 (owner): OPTIONAL item + amount (in the item's unit: kg or pieces) of the goods sent back. Set = the goods
    # leave the branch's stock and come back into central's stock (warehouse.stock reads it). The debt effect is exactly
    # as before and never depends on it.
    stock_item = models.ForeignKey("warehouse.Item", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                   verbose_name="کالا (اختیاری)")
    stock_qty = models.DecimalField("مقدار (کیلو یا عدد)", max_digits=12, decimal_places=3, null=True, blank=True)
    # T-107b (D-127): the unit price (one kg / piece) the total was made with; empty = only a total was typed (all old
    # returns). Seen only where a unit price may be seen (warehouse.returns.sees_unit_price); never re-calculates `amount`.
    unit_price = models.BigIntegerField("قیمت واحد (ریال)", null=True, blank=True, editable=False)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-return_date", "-id"]
        constraints = [models.CheckConstraint(name="central_return_amount_positive", condition=Q(amount__gt=0))]

    @property
    def number(self):
        return f"R-{self.pk:05d}"

    def snapshot(self):
        return {"number": self.number, "date": self.return_date.isoformat(), "category": self.category,
                "description": self.description, "amount": self.amount, "external_ref": self.external_ref,
                "note": self.note, "is_void": self.is_void, "void_reason": self.void_reason,
                "stock_item": self.stock_item_id, "stock_qty": None if self.stock_qty is None else str(self.stock_qty),
                **({"unit_price": self.unit_price} if self.unit_price is not None else {})}


class CentralPayment(VoidableModel):
    """One payment row from the branch to the central office. It reduces the branch's debt."""

    class SourceKind(models.TextChoices):
        PERSON_POS = "person_pos", "پوز (ردیف اشخاص گزارش صندوق)"
        EXPENSE = "expense", "هزینه‌ی ثبت‌شده"

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="central_payments")
    paid_on = models.DateField("تاریخ پرداخت", db_index=True)
    amount = models.BigIntegerField("مبلغ (ریال)")
    note = models.CharField("توضیحات", max_length=300, blank=True)
    source_kind = models.CharField("نوع منبع", max_length=16, choices=SourceKind.choices)
    # «پوز X»: the person's rows of ONE cash closing (linked by closing + person, so editing the closing's rows
    # keeps the link; the closing cannot be edited below the amount already used).
    closing = models.ForeignKey(CashClosing, null=True, blank=True, on_delete=models.PROTECT,
                                related_name="central_payments")
    person = models.ForeignKey(PersonAccount, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    expense = models.ForeignKey(Expense, null=True, blank=True, on_delete=models.PROTECT,
                                related_name="central_payments")
    # T-029 (owner): the expense was created BY this payment («پرداخت بدهی به مرکزی» → «هزینه از کارت»). The two are
    # ONE document: editing or voiding either side changes both (central.services.sync_auto_payment); counted once.
    auto_expense = models.BooleanField("هزینه‌ی ساخته‌شده با همین پرداخت", default=False)
    # T-029a: one-time token of the «پرداخت بدهی به مرکزی» form — a double submit returns this payment, never a second one.
    client_token = models.CharField(max_length=64, null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["-paid_on", "-id"]
        constraints = [
            models.CheckConstraint(name="central_payment_amount_positive", condition=Q(amount__gt=0)),
            models.CheckConstraint(name="central_payment_one_source", condition=(
                Q(source_kind="person_pos", closing__isnull=False, person__isnull=False, expense__isnull=True) |
                Q(source_kind="expense", expense__isnull=False, closing__isnull=True, person__isnull=True))),
        ]

    @property
    def barat_obj(self):
        """The barat document this payment belongs to (apps/parties), or None."""
        try:
            return self.barat
        except models.ObjectDoesNotExist:
            return None

    @property
    def source_label(self):
        if self.source_kind == self.SourceKind.PERSON_POS:
            label = f"{self.person.pos_label} — {self.closing.get_shift_display()}"
        else:
            label = f"هزینه: {self.expense.description} ({self.expense.payment_source.name})"
        b = self.barat_obj
        return f"تسویه با تأمین‌کننده‌ی مرکزی: {label}" if b else label   # T-038: no «برات» in the UI

    def snapshot(self):
        return {"paid_on": self.paid_on.isoformat(), "amount": self.amount, "note": self.note,
                "source_kind": self.source_kind, "closing_id": self.closing_id, "person_id": self.person_id,
                "expense_id": self.expense_id, "is_void": self.is_void, "void_reason": self.void_reason}


class CentralOpening(models.Model):
    """Opening balance of the central account of one branch. Set and corrected ONLY by the owner. A correction adds a
    new version (the old one is kept, superseded); invoices and payments are never touched."""

    class Direction(models.TextChoices):
        BRANCH_OWES = "branch_owes", "شعبه به مرکزی بدهکار است"
        CENTRAL_OWES = "central_owes", "مرکزی به شعبه بدهکار است"
        SETTLED = "settled", "حساب تسویه است"

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="central_openings")
    direction = models.CharField("وضعیت", max_length=16, choices=Direction.choices)
    amount = models.BigIntegerField("مبلغ (ریال)")
    start_date = models.DateField("تاریخ شروع")
    note = models.CharField("توضیحات", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.CheckConstraint(name="central_opening_not_negative", condition=Q(amount__gte=0))]

    @property
    def signed_amount(self):
        """+ = branch owes central, − = central owes branch."""
        if self.direction == self.Direction.SETTLED:
            return 0
        return self.amount if self.direction == self.Direction.BRANCH_OWES else -self.amount

    def snapshot(self):
        return {"direction": self.direction, "amount": self.amount, "start_date": self.start_date.isoformat(), "note": self.note}
