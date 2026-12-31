"""
Counterparties, supplier accounts and barats (owner requests 1405/09/22 and 1405/09/23).

IDENTITY vs ACCOUNT
- Counterparty = the person / supplier (identity only, one row per person).
- PartyAccount  = ONE ledger of that identity: `location IS NULL` -> its CENTRAL account (central kitchen / warehouse
  supplier, owner only); `location = <branch>` -> its account WITH THAT BRANCH (branch supplier, e.g. تره‌بار).
  One identity may have a central account and any number of branch accounts; they are NEVER merged.

LEDGER of one account (services.py is the only calculation):
    مانده = افتتاحیه + Σ فاکتورها − Σ پرداخت‌ها   (= بدهی دُرین به تأمین‌کننده; negative = تأمین‌کننده بدهکار)
  - payments read from the cash closings: CURRENT «اشخاص» rows of every «پوز X» linked to the account
    (PersonAccount.account) — never copied, so a closing edit never counts twice;
  - CounterpartyEntry rows of the account: invoices (+) and manual payments (−);
  - barats paid from an expense (central accounts only): the barat row itself is the payment (−).

BARAT (برات / تسویه سه‌طرفه): the branch pays a CENTRAL supplier directly. One real payment, two effects:
  1. central -> supplier debt decreases: the «پوز X» row of the supplier's POS (already the real payment), or the barat
     row when the money came from a recorded expense;
  2. branch -> central debt decreases: the CentralPayment created with the barat (Barat.central_payment).
  Voiding the barat voids its central payment; the source can never be used beyond its amount.

Nothing is deleted or overwritten: openings are versioned, entries/barats are voided with a reason, identities and
accounts with history are deactivated, and every change is in the audit log.
"""
from django.db import models
from django.db.models import Q

from apps.branch.models import VoidableModel, USER
from apps.core.models import Location


class Counterparty(models.Model):
    name = models.CharField("نام طرف‌حساب", max_length=100, unique=True)
    note = models.CharField("توضیحات", max_length=300, blank=True)
    is_active = models.BooleanField("فعال", default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")  # null = data migration
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_active", "sort_order", "id"]

    def __str__(self):
        return self.name

    def snapshot(self):
        return {"name": self.name, "note": self.note, "is_active": self.is_active}


class PartyAccount(models.Model):
    """One ledger of a counterparty: central (location NULL) or with one branch."""
    counterparty = models.ForeignKey(Counterparty, on_delete=models.PROTECT, related_name="accounts")
    location = models.ForeignKey(Location, null=True, blank=True, on_delete=models.PROTECT, related_name="party_accounts")
    is_active = models.BooleanField("فعال", default=True)
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")  # null = migration
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["counterparty__sort_order", "counterparty_id", "location_id"]
        constraints = [
            models.UniqueConstraint(fields=["counterparty", "location"], name="uniq_party_branch_account"),
            models.UniqueConstraint(fields=["counterparty"], condition=Q(location__isnull=True),
                                    name="uniq_party_central_account"),
        ]

    @property
    def is_central(self):
        return self.location_id is None

    @property
    def scope_label(self):
        return "حساب مرکزی" if self.is_central else f"حساب شعبه {self.location.name}"

    @property
    def side_name(self):
        """T-075 (owner): the real name of DORIN's side of this account — «مرکزی» or the branch name."""
        return "مرکزی" if self.is_central else self.location.name

    def direction_label(self, direction):
        """T-075 (owner): opening / balance wording with the real names (labels only; sign and amounts unchanged)."""
        name = self.counterparty.name
        return {"we_owe": f"{self.side_name} به {name} بدهکار است",
                "party_owes": f"{self.side_name} از {name} طلبکار است",
                "settled": "حساب تسویه است"}[direction]

    @property
    def direction_choices(self):
        return [(v, self.direction_label(v)) for v in CounterpartyOpening.Direction.values]

    def __str__(self):
        return f"{self.counterparty.name} — {self.scope_label}"

    def snapshot(self):
        return {"counterparty": self.counterparty.name, "location": self.location_id, "is_active": self.is_active}


class CounterpartyOpening(models.Model):
    """Opening balance of a counterparty's account. Owner only. A correction adds a new version; the previous one is
    kept (superseded) and no payment or entry is touched."""

    class Direction(models.TextChoices):
        WE_OWE = "we_owe", "دُرین به تأمین‌کننده / طرف‌حساب بدهکار است"
        PARTY_OWES = "party_owes", "تأمین‌کننده / طرف‌حساب به دُرین بدهکار است"
        SETTLED = "settled", "حساب تسویه است"

    counterparty = models.ForeignKey(Counterparty, on_delete=models.PROTECT, related_name="openings")
    account = models.ForeignKey(PartyAccount, on_delete=models.PROTECT, related_name="openings")
    direction = models.CharField("وضعیت", max_length=16, choices=Direction.choices)
    amount = models.BigIntegerField("مبلغ افتتاحیه (ریال)")
    start_date = models.DateField("تاریخ شروع")
    note = models.CharField("توضیح / دلیل", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.CheckConstraint(name="counterparty_opening_not_negative", condition=Q(amount__gte=0))]

    @property
    def signed_amount(self):
        """+ = DORIN owes the counterparty, − = the counterparty owes DORIN."""
        if self.direction == self.Direction.SETTLED:
            return 0
        return self.amount if self.direction == self.Direction.WE_OWE else -self.amount

    @property
    def direction_label(self):
        """T-075: «فاطمی به X بدهکار است» … (display only)."""
        return self.account.direction_label(self.direction)

    def snapshot(self):
        return {"account": self.account_id, "counterparty": self.counterparty.name, "direction": self.direction, "amount": self.amount,
                "start_date": self.start_date.isoformat(), "note": self.note}


class CounterpartyEntry(VoidableModel):
    """An invoice or manual payment recorded on ONE account at its real date. Payments from cash closings are NOT
    stored here (they are read from CashClosingPersonLine). `location` = the branch that recorded it (for a branch
    account always that branch). Edited only within the edit window (owner: any time), with audit; voided, never deleted."""

    class Kind(models.TextChoices):
        INVOICE = "invoice", "فاکتور خرید / بدهی"
        PAYMENT = "payment", "پرداخت"
        # T-075 (owner): OWNER ONLY — a small leftover difference written off before deactivating (no money moves,
        # no source, never an expense). DOWN lowers what DORIN owes, UP lowers what the counterparty owes DORIN.
        WRITEOFF_DOWN = "writeoff_down", "حذف اختلاف جزئی (کم‌شدن بدهی ما)"
        WRITEOFF_UP = "writeoff_up", "حذف اختلاف جزئی (کم‌شدن طلب ما)"
        # T-088 (owner): goods CENTRAL hands back to its SUPPLIER (waste / bad goods). CENTRAL accounts only. Lowers
        # central's debt to that supplier once; it is NOT a payment (no source, no card, no cash). Not the branch →
        # central «برگشت کالا به مرکزی» (apps.central CentralReturn), which is a different record.
        SUPPLIER_RETURN = "supplier_return", "مرجوعی بار"

    # Effect on the balance (+ = increases what DORIN owes the counterparty). Every new kind must be listed here.
    SIGN = {Kind.INVOICE: +1, Kind.PAYMENT: -1, Kind.WRITEOFF_DOWN: -1, Kind.WRITEOFF_UP: +1, Kind.SUPPLIER_RETURN: -1}
    WRITEOFFS = (Kind.WRITEOFF_DOWN, Kind.WRITEOFF_UP)

    @property
    def is_writeoff(self):
        return self.kind in self.WRITEOFFS

    @property
    def kind_name(self):
        """The name shown to people: a soft settlement is «تسویه نرم», never «حذف اختلاف» (T-107b)."""
        return "تسویه نرم" if self.soft else self.get_kind_display()

    @property
    def is_return(self):
        return self.kind == self.Kind.SUPPLIER_RETURN

    counterparty = models.ForeignKey(Counterparty, on_delete=models.PROTECT, related_name="entries")
    account = models.ForeignKey(PartyAccount, on_delete=models.PROTECT, related_name="entries")
    kind = models.CharField("نوع", max_length=16, choices=Kind.choices)
    location = models.ForeignKey(Location, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    entry_date = models.DateField("تاریخ", db_index=True)
    amount = models.BigIntegerField("مبلغ (ریال)")
    description = models.CharField("شرح", max_length=300, blank=True)
    external_ref = models.CharField("شماره سند / فاکتور", max_length=60, blank=True)
    # PAYMENT: the branch's main source the money left (owner decision 1405/09/23; required for new payments, checked in
    # services.save_entry). apps/finance deducts it from that source's computed balance. NULL for invoices.
    payment_source = models.ForeignKey("branch.PaymentSource", null=True, blank=True, on_delete=models.PROTECT,
                                       related_name="supplier_payments", verbose_name="منبع پرداخت")
    # T-016: one submitted form = at most one payment (double click / resubmit of «پرداخت به تأمین‌کننده»)
    client_token = models.CharField(max_length=64, null=True, blank=True, unique=True, editable=False)
    # T-107b (D-127): a WRITEOFF_DOWN made by «تسویه کامل نرم» (parties.soft): our debt closed, the account stays active
    soft = models.BooleanField("تسویه نرم", default=False, editable=False)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)
    # T-088 «مرجوعی بار» only (both optional, information only — never in a calculation): the weight handed back and
    # the earlier purchase invoice (delivery) of the SAME account it belongs to.
    weight_kg = models.DecimalField("وزن (کیلوگرم)", max_digits=9, decimal_places=2, null=True, blank=True)
    return_of = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="returns",
                                  verbose_name="مربوط به بار")
    # T-093b (owner, D-112): «مرجوعی بار» with an item — the same kg also leaves central's stock (warehouse.stock). Both
    # empty = exactly as before (debt only). `stock_qty` = in the item's unit, fixed when saved (pieces from the usual
    # piece weight); null with an item = the piece weight is not known. The debt never reads these fields.
    stock_item = models.ForeignKey("warehouse.Item", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                   verbose_name="کالا")
    stock_qty = models.DecimalField("مقدار کم‌شده از موجودی", max_digits=12, decimal_places=3, null=True, blank=True)
    # T-107b (D-127): the unit price (one kg / piece) the total was made with; empty = only a total was typed (all old
    # returns). Seen only where a unit price may be seen (warehouse.returns.sees_unit_price); never re-calculates `amount`.
    unit_price = models.BigIntegerField("قیمت واحد (ریال)", null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-entry_date", "-id"]
        constraints = [models.CheckConstraint(name="counterparty_entry_amount_positive", condition=Q(amount__gt=0)),
                       models.CheckConstraint(name="counterparty_entry_soft_only_our_debt",
                                              condition=Q(soft=False) | Q(kind="writeoff_down"))]

    @property
    def signed_amount(self):
        return self.SIGN[self.kind] * self.amount

    def snapshot(self):
        return {"account": self.account_id, "counterparty": self.counterparty.name, "kind": self.kind, "location": self.location_id,
                "date": self.entry_date.isoformat(), "amount": self.amount, "description": self.description,
                "external_ref": self.external_ref, "payment_source": self.payment_source_id, "is_void": self.is_void, "void_reason": self.void_reason,
                "weight_kg": str(self.weight_kg) if self.weight_kg is not None else None, "return_of": self.return_of_id,
                "stock_item": self.stock_item_id, "stock_qty": str(self.stock_qty) if self.stock_qty is not None else None,
                **({"soft": True} if self.soft else {}),
                **({"unit_price": self.unit_price} if self.unit_price is not None else {})}


class Barat(VoidableModel):
    """«برات / تسویه سه‌طرفه»: a branch pays a CENTRAL supplier directly. See the module docstring for its two effects."""

    class SourceKind(models.TextChoices):
        PERSON_POS = "person_pos", "پوز X تأمین‌کننده (ردیف اشخاص گزارش صندوق)"
        EXPENSE = "expense", "هزینه‌ی ثبت‌شده‌ی همان روز"

    class Origin(models.TextChoices):            # T-014 (owner 1405/09/23, D-032)
        MANUAL = "manual", "برات دستی"
        CLOSING = "closing", "خودکار از گزارش صندوق"          # kept in step with the closing's «اشخاص» rows
        SUPPLIER = "supplier_payment", "پرداخت به تأمین‌کننده‌ی مرکزی"   # one form: expense + barat (counted as expense)

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="barats")      # paying branch
    account = models.ForeignKey(PartyAccount, on_delete=models.PROTECT, related_name="barats")   # central account
    barat_date = models.DateField("تاریخ", db_index=True)
    amount = models.BigIntegerField("مبلغ (ریال)")
    description = models.CharField("شرح", max_length=300, blank=True)
    source_kind = models.CharField("منبع پرداخت واقعی", max_length=16, choices=SourceKind.choices)
    closing = models.ForeignKey("branch.CashClosing", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    person = models.ForeignKey("branch.PersonAccount", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    expense = models.ForeignKey("branch.Expense", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    # effect 2: branch -> central debt decreases (created and voided together with the barat)
    central_payment = models.OneToOneField("central.CentralPayment", on_delete=models.PROTECT, related_name="barat")
    # one submitted form = at most one document (double click / resubmit cannot create a second barat)
    client_token = models.CharField(max_length=64, unique=True)
    origin = models.CharField("نوع ثبت", max_length=20, choices=Origin.choices, default=Origin.MANUAL)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-barat_date", "-id"]
        constraints = [
            models.CheckConstraint(name="barat_amount_positive", condition=Q(amount__gt=0)),
            models.CheckConstraint(name="barat_one_source", condition=(
                Q(source_kind="person_pos", closing__isnull=False, person__isnull=False, expense__isnull=True) |
                Q(source_kind="expense", expense__isnull=False, closing__isnull=True, person__isnull=True))),
        ]

    @property
    def number(self):
        return f"B-{self.pk:05d}"

    def snapshot(self):
        return {"number": self.number, "location": self.location_id, "account": self.account_id,
                "date": self.barat_date.isoformat(), "amount": self.amount, "description": self.description,
                "source_kind": self.source_kind, "closing_id": self.closing_id, "person_id": self.person_id,
                "expense_id": self.expense_id, "central_payment_id": self.central_payment_id, "origin": self.origin,
                "is_void": self.is_void, "void_reason": self.void_reason}
