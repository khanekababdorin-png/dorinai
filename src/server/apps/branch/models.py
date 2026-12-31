"""
Branch operations: expenses, two-shift cash closing reports and customer receivables (وجه مانده).

Design notes
- Every record belongs to exactly one Location; every query in the views is filtered by it.
- Amounts are integers in rial (BigIntegerField). No floating point.
- Cash-closing fields are configuration rows (CashFieldDef) per branch, so other branches can
  have their own field list (e.g. the four personal accounts exist only for Shahin).
- Records are never deleted: they are voided with a reason, and every change is in the audit log.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q, Sum

from apps.core.models import Location

USER = settings.AUTH_USER_MODEL


class VoidableModel(models.Model):
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField("زمان ثبت", auto_now_add=True)
    is_void = models.BooleanField("باطل‌شده", default=False, db_index=True)
    voided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)
    void_reason = models.CharField("دلیل ابطال", max_length=300, blank=True)

    class Meta:
        abstract = True


class PaymentSource(models.Model):
    """A MAIN financial source of one branch (منبع اصلی): e.g. پوز EO، پوز PM، واریزی آقا امید، منبع نقدی.
    It is the payment source of expenses and exits, and (through CashFieldDef.source) receives the amount entered
    for it in the cash closing. Managed by the owner per branch (apps/finance). «پوزهای X» are NOT sources."""

    class Kind(models.TextChoices):
        POS = "pos", "پوز"
        DEPOSIT = "deposit", "واریزی"
        CASH = "cash", "نقدی"
        OTHER = "other", "سایر"          # legacy expense source without a cash-closing field

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="payment_sources")
    code = models.SlugField(max_length=32)
    name = models.CharField("منبع پرداخت", max_length=100)
    kind = models.CharField("نوع منبع", max_length=16, choices=Kind.choices, default=Kind.OTHER)
    requires_note = models.BooleanField(default=False)   # "سایر": the user must say what it is
    # Partners allowed to withdraw («خروج شرکا») from THIS source, as letters of finance.SourceExit.Title (owner
    # 1405/09/23). Only letters also configured for the branch (Location.exit_titles) count. Managed by the owner.
    exit_titles = models.CharField("افراد مجاز خروج", max_length=16, blank=True, default="")
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [models.UniqueConstraint(fields=["location", "code"], name="uniq_payment_source")]

    def __str__(self):
        return self.name

    # T-029 (owner): ONE source in accounting, two labels. The cash report says «پوز GF» / «واریزی BH» / «نقدی»;
    # the cards pages say «کارت GF» / «کارت BH» / «کارت نقدی». Display only.
    _KIND_WORDS = ("پوز ", "واریزی ", "منبع ", "نقدی ")

    @property
    def cash_label(self):
        return "نقدی" if self.kind == self.Kind.CASH and self.name.strip() in ("منبع نقدی", "نقدی") else self.name

    @property
    def card_label(self):
        rest = self.name.strip()
        for w in self._KIND_WORDS:
            if rest.startswith(w):
                rest = rest[len(w):].strip()
                break
        return f"کارت {rest}" if rest else f"کارت {self.name}"


class Expense(VoidableModel):
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="expenses")
    expense_date = models.DateField("تاریخ", db_index=True)
    expense_time = models.TimeField("ساعت")
    amount = models.BigIntegerField("مبلغ (ریال)")
    description = models.CharField("شرح هزینه", max_length=300)
    payment_source = models.ForeignKey(PaymentSource, on_delete=models.PROTECT, verbose_name="منبع پرداخت")
    source_note = models.CharField("توضیح منبع", max_length=150, blank=True)
    # T-029 (owner, ui-redesign-v2 §1): every expense has a category (free text, suggested while typing). Required on
    # the cards page; older expenses keep "" (shown «بدون دسته», never guessed).
    category = models.CharField("دسته‌ی هزینه", max_length=80, blank=True, default="")
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    # T-011 (owner 1405/09/23): «مساعده {نام}» / «تسویه حقوق {نام}» link the expense to that employee of the same
    # branch (set from the description by apps.personnel.services.link_expense). Everything else is unchanged:
    # same source deduction, same owner review.
    class EmployeeKind(models.TextChoices):
        ADVANCE = "advance", "مساعده"
        SETTLEMENT = "settlement", "تسویه حقوق"

    employee = models.ForeignKey("personnel.Employee", null=True, blank=True, on_delete=models.PROTECT,
                                 related_name="expenses", verbose_name="کارمند")
    employee_kind = models.CharField("نوع پرداخت به کارمند", max_length=16, choices=EmployeeKind.choices, blank=True)
    # T-011a: the salary month a «تسویه حقوق» belongs to (Jalali; chosen by the manager, default previous month).
    salary_jyear = models.PositiveSmallIntegerField("سال ماه حقوق", null=True, blank=True)
    salary_jmonth = models.PositiveSmallIntegerField("ماه حقوق", null=True, blank=True)
    # T-042 (owner, D-051): «تسویه حقوق کامل» = paid the whole remaining of its salary month and marks it settled (set
    # from the description «تسویه حقوق کامل {نام}» by link_expense); staff_split = the same token on the two rows of ONE
    # payment split into «تسویه حقوق» of last month + «مساعده» of this month (shown together in the person's window).
    salary_full = models.BooleanField("تسویه حقوق کامل", default=False)
    staff_split = models.CharField("پرداخت دوبخشی", max_length=32, blank=True, default="")
    # T-107a part 3 (D-126): one form = one record (apps/core/once.py); of a split staff payment the first row holds it
    client_token = models.CharField(max_length=64, null=True, blank=True, unique=True, editable=False)
    form_hash = models.CharField(max_length=40, blank=True, default="", editable=False)      # once.digest of that form

    class Meta:
        ordering = ["-expense_date", "-expense_time", "-id"]
        constraints = [models.CheckConstraint(name="expense_amount_positive", condition=Q(amount__gt=0))]

    def snapshot(self):
        return {"date": self.expense_date.isoformat(), "time": self.expense_time.strftime("%H:%M"),
                "amount": self.amount, "description": self.description, "category": self.category,
                "payment_source": self.payment_source.name, "source_note": self.source_note,
                "is_void": self.is_void, "void_reason": self.void_reason,
                "employee": self.employee_id, "employee_kind": self.employee_kind,
                "salary_month": f"{self.salary_jyear}/{self.salary_jmonth:02d}" if self.salary_jyear else None,
                "salary_full": self.salary_full, "staff_split": self.staff_split}

    @property
    def staff_kind_label(self):
        """T-042: «مساعده» / «تسویه حقوق» / «تسویه حقوق کامل» ("" when the expense is not a staff payment)."""
        if self.employee_kind == self.EmployeeKind.SETTLEMENT and self.salary_full:
            return "تسویه حقوق کامل"
        return self.get_employee_kind_display() if self.employee_kind else ""


class CashFieldDef(models.Model):
    """One line of a branch's cash-closing form, in display order."""

    class Kind(models.TextChoices):
        MANUAL = "manual", "ورود دستی"
        RECEIVABLE_CREATED = "receivable_created", "جمع طلب‌های ایجادشده در شیفت"
        RECEIVABLE_PAID = "receivable_paid", "جمع وصول طلب‌های قبلی در شیفت"
        COMPUTED = "computed", "محاسبه‌ی خودکار"
        PERSON_LINES = "person_lines", "جمع ردیف‌های اشخاص"

    class Role(models.TextChoices):
        """The field's part in the shared cash-closing formulas (apps/branch/services.py).
        Formulas use roles, never field codes, so every branch can have its own field list."""
        POS = "pos", "پوز"
        DEPOSIT = "deposit", "واریزی"
        CASH = "cash", "دریافتی نقدی"
        RECEIVABLE_CREATED = "receivable_created", "وجه مانده"
        RECEIVABLE_PAID = "receivable_paid", "پرداختی وجه مانده"
        RETURNED = "returned", "فیش مرجوعی"
        TOTAL_SLIPS = "total_slips", "کل فیش"
        TOTAL_REGISTER = "total_register", "کل صندوق (محاسبه‌ای)"
        TOTAL_AFTER_RETURNS = "total_after_returns", "کل صندوق بعد از مرجوعی (محاسبه‌ای)"
        OVER_SHORT = "over_short", "کسر و اضافه (محاسبه‌ای)"
        INFO = "info", "فقط ثبت، خارج از محاسبات"

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="cash_fields")
    code = models.SlugField(max_length=40)
    label = models.CharField(max_length=100)
    sort_order = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=24, choices=Kind.choices, default=Kind.MANUAL)
    role = models.CharField(max_length=24, choices=Role.choices, default=Role.INFO)
    allow_negative = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    # The main source this amount belongs to (its inflow). Only for pos / deposit / cash fields.
    source = models.ForeignKey(PaymentSource, null=True, blank=True, on_delete=models.PROTECT, related_name="cash_fields")

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [models.UniqueConstraint(fields=["location", "code"], name="uniq_cash_field")]

    def __str__(self):
        return self.label


class CashClosing(models.Model):
    class Shift(models.IntegerChoices):
        FIRST = 1, "شیفت اول"
        SECOND = 2, "شیفت دوم"
        FULL = 3, "کل شیفت"       # the whole day; T-024: beside it a shift is «inside» it (covered), never counted twice

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="cash_closings")
    business_date = models.DateField("تاریخ", db_index=True)
    shift = models.PositiveSmallIntegerField("شیفت", choices=Shift.choices)
    note = models.CharField("توضیحات", max_length=500, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField("زمان ثبت", auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)
    # T-014 (owner 1405/09/23, D-032): «اشخاص» rows on a CENTRAL supplier's «پوز X» create their barat automatically.
    # Only closings created after T-014 (True); historic closings (False by migration) are never auto-converted.
    auto_barat = models.BooleanField(default=True, editable=False)
    # T-024 (owner): soft delete of a whole report by the owner (restorable, audited). A deleted report counts nowhere.
    is_void = models.BooleanField("حذف‌شده", default=False, db_index=True)
    voided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)
    void_reason = models.CharField("دلیل حذف", max_length=300, blank=True)
    # T-024 decision (1): a shift-1/shift-2 report on a day that also has a live «کل شیفت». Its rows are cumulative
    # inside the full report, so NONE of its money is counted (maintained by services.refresh_day, never typed).
    covered = models.BooleanField(default=False, editable=False, db_index=True)
    # T-029a (owner): created automatically by a «پرداخت با پوز طرف‌حساب» on the central page (every amount 0, only the
    # «پوز» row). Shown «ناقص», never «ثبت‌شده», until someone saves the report itself (save_closing clears it).
    auto_created = models.BooleanField(default=False, editable=False)

    @property
    def counted(self):
        return not self.is_void and not self.covered

    class Meta:
        ordering = ["-business_date", "-shift"]
        constraints = [
            # Shift 1 and shift 2 of the same day are two separate records and can never overwrite each other.
            # T-024: only among live reports, so a soft-deleted report can be entered again.
            models.UniqueConstraint(fields=["location", "business_date", "shift"], name="uniq_live_closing_per_shift",
                                    condition=models.Q(is_void=False)),
        ]


class ClosingOverride(models.Model):
    """T-024 decision (2): the OWNER's manual value for a calculated figure of one cash report (کل صندوق، کسر و اضافه،
    وجه مانده، ...). The calculated value is kept beside it; earlier overrides are superseded, never deleted."""
    closing = models.ForeignKey(CashClosing, on_delete=models.PROTECT, related_name="overrides")
    field = models.ForeignKey(CashFieldDef, on_delete=models.PROTECT, related_name="+")
    amount = models.BigIntegerField("مقدار مالک")
    calculated = models.BigIntegerField("مقدار محاسبه‌ای در زمان ثبت", null=True, blank=True)
    reason = models.CharField("توضیح", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")


class CashClosingValue(models.Model):
    closing = models.ForeignKey(CashClosing, on_delete=models.PROTECT, related_name="values")
    field = models.ForeignKey(CashFieldDef, on_delete=models.PROTECT, related_name="+")
    amount = models.BigIntegerField()
    # T-105 (owner, D-121): who wrote the figure. T-107c (D-128): «کل فیش» from a sales file is READ LIVE
    # (branch.cash.day_total), never stored here, so "file" is not written; a row with it is still never proof of a date.
    origin = models.CharField("منشأ", max_length=8, default="person",
                              choices=[("person", "تایپ شخص"), ("file", "از فایل فروش")])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["closing", "field"], name="uniq_closing_value")]


class PersonAccount(models.Model):
    """A person whose personal account receives branch money (اشخاص), defined per branch.
    In the cash-closing form the manager adds one row per deposit and picks the person from this list."""
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="person_accounts")
    name = models.CharField("نام شخص", max_length=100)
    pos_name = models.CharField("نام پوز", max_length=100, blank=True)   # empty -> «پوز <نام شخص>»
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    # The shared central account of this person (apps/parties, owner 1405/09/22). Every «اشخاص» row of a cash closing
    # for this «پوز X» is a payment on that account. `name` mirrors the counterparty's name.
    counterparty = models.ForeignKey("parties.Counterparty", null=True, blank=True, on_delete=models.PROTECT,
                                     related_name="pos_accounts", verbose_name="طرف‌حساب")
    # The ledger this POS pays into (owner 1405/09/23): the counterparty's CENTRAL account (central supplier) or its
    # account with THIS branch (branch supplier). `counterparty` always equals account.counterparty.
    account = models.ForeignKey("parties.PartyAccount", null=True, blank=True, on_delete=models.PROTECT,
                                related_name="pos_accounts", verbose_name="حساب")

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [models.UniqueConstraint(fields=["location", "name"], name="uniq_person_account")]

    def __str__(self):
        return self.name

    @property
    def pos_label(self):
        """«پوز X» label: the POS name, or «پوز <person>»."""
        return self.pos_name or f"پوز {self.name}"

    def snapshot(self):
        return {"name": self.name, "pos_name": self.pos_name, "is_active": self.is_active,
                "counterparty_id": self.counterparty_id, "account_id": self.account_id}


class CashClosingPersonLine(models.Model):
    """One «اشخاص» row of a cash closing. Rows are never deleted: when a report is edited, the previous
    rows are marked superseded and the new rows are added, so every earlier version stays in the database."""
    closing = models.ForeignKey(CashClosing, on_delete=models.PROTECT, related_name="person_lines")
    person = models.ForeignKey(PersonAccount, on_delete=models.PROTECT, related_name="+")
    amount = models.BigIntegerField("مبلغ (ریال)")
    # T-014a (owner 1405/09/23, D-033): the supplier ACCOUNT this row pays: the branch's own account with the
    # supplier («بابت حساب شعبه») or its central account («بابت حساب مرکزی»). Existing rows got their POS's account
    # (migration branch/0019); the row keeps it even if the POS's default account changes later.
    account = models.ForeignKey("parties.PartyAccount", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    position = models.PositiveSmallIntegerField(default=0)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["position", "id"]
        constraints = [models.CheckConstraint(name="person_line_amount_positive", condition=Q(amount__gt=0))]


class Receivable(VoidableModel):
    """A customer debt (وجه مانده). Customer identity is optional by design."""

    class Origin(models.TextChoices):
        CLOSING = "closing", "ثبت در گزارش صندوق"
        LEGACY = "legacy", "طلب قبلی (پیش از سیستم)"

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="receivables")
    customer_name = models.CharField("نام مشتری", max_length=120, blank=True)
    customer_phone = models.CharField("شماره تماس", max_length=30, blank=True)
    amount = models.BigIntegerField("مبلغ طلب (ریال)")
    created_on = models.DateField("تاریخ ایجاد", db_index=True)
    origin = models.CharField(max_length=16, choices=Origin.choices)
    closing = models.ForeignKey(CashClosing, null=True, blank=True, on_delete=models.PROTECT,
                                related_name="receivables_created")
    note = models.CharField("توضیحات", max_length=300, blank=True)
    # T-040 (owner, D-050): made automatically for a «پرداختی وجه مانده» that had no earlier «وجه مانده» — a «طلب قبلی»
    # of exactly the paid amount; never listed as an open debt (it never was one), so nothing is counted twice.
    auto_from_payment = models.BooleanField("ساخته‌شده برای پرداختی بدون وجه مانده", default=False)

    class Meta:
        ordering = ["-created_on", "-id"]
        constraints = [models.CheckConstraint(name="receivable_amount_positive", condition=Q(amount__gt=0))]

    @property
    def paid_total(self):
        from django.db.models import Q      # T-024: payments in a deleted / covered report do not count
        live = Q(closing__isnull=True) | Q(closing__is_void=False, closing__covered=False)
        return self.payments.filter(live, is_void=False).aggregate(s=Sum("amount"))["s"] or 0

    @property
    def remaining(self):
        if self.auto_from_payment:     # T-040 (D-050): never a debt — also when its payment's report is voided / covered
            return 0
        return self.amount - self.paid_total

    @property
    def customer_label(self):
        parts = [p for p in (self.customer_name, self.customer_phone) if p]
        return " — ".join(parts) if parts else "بدون نام"

    def snapshot(self):
        return {"customer_name": self.customer_name, "customer_phone": self.customer_phone,
                "amount": self.amount, "created_on": self.created_on.isoformat(), "origin": self.origin,
                "closing_id": self.closing_id, "is_void": self.is_void, "void_reason": self.void_reason,
                "auto_from_payment": self.auto_from_payment}


class ReceivablePayment(VoidableModel):
    receivable = models.ForeignKey(Receivable, on_delete=models.PROTECT, related_name="payments")
    amount = models.BigIntegerField("مبلغ پرداختی (ریال)")
    paid_on = models.DateField("تاریخ پرداخت", db_index=True)
    closing = models.ForeignKey(CashClosing, null=True, blank=True, on_delete=models.PROTECT,
                                related_name="receivable_payments")

    class Meta:
        ordering = ["-paid_on", "-id"]
        constraints = [models.CheckConstraint(name="payment_amount_positive", condition=Q(amount__gt=0))]

    def snapshot(self):
        return {"receivable_id": self.receivable_id, "amount": self.amount, "paid_on": self.paid_on.isoformat(),
                "closing_id": self.closing_id, "is_void": self.is_void, "void_reason": self.void_reason}


class ExpenseReview(models.Model):
    """Owner oversight of an expense (owner request 1405/09/21). A CONTROL AND NOTIFICATION layer only: it never blocks,
    changes or removes an expense, and no calculation reads it. One row per expense.

    An expense of a branch-manager is sent for review unless its description (normalised, per branch) has an active
    StandingApproval («فعلاً مورد تأیید هست»)."""

    class Status(models.TextChoices):
        PENDING = "pending", "بررسی‌نشده"        # T-087 (D-102): no owner approval; kept for a later AI review
        APPROVED = "approved", "تأیید"
        REJECTED = "rejected", "عدم تأیید"
        STANDING = "standing", "فعلاً مورد تأیید هست"
        COVERED = "covered", "مشمول تأیید موقت (بدون نیاز به بررسی)"
        NOT_REQUIRED = "not_required", "ثبت مالک (بدون نیاز به بررسی)"

    expense = models.OneToOneField(Expense, on_delete=models.PROTECT, related_name="review")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="expense_reviews")
    key = models.CharField("شرح نرمال‌شده", max_length=300, db_index=True)
    status = models.CharField("وضعیت بررسی", max_length=16, choices=Status.choices, db_index=True)
    is_first = models.BooleanField("اولین ثبت این شرح در شعبه", default=False)
    decided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField("توضیح مالک", max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["location", "key"])]

    def snapshot(self):
        return {"expense_id": self.expense_id, "key": self.key, "status": self.status, "note": self.note}


class ExpenseFlagSeen(models.Model):
    """T-087 (owner, D-102): «دیدم» on an item of «خرج‌های نیاز به بررسی» (apps/branch/expense_flags.py) — hides it for
    THAT user only. A view preference, not a decision: it never changes the expense or any total."""
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="+")
    seen_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "expense"], name="uniq_expense_flag_seen")]


class StandingApproval(models.Model):
    """«فعلاً مورد تأیید هست» for one description in ONE branch. Revoking it (kept, not deleted) sends later expenses
    with that description for review again."""
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="standing_approvals")
    key = models.CharField(max_length=300, db_index=True)
    label = models.CharField("شرح", max_length=300)
    granted_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    granted_at = models.DateTimeField(auto_now_add=True)
    revoked_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    revoked_at = models.DateTimeField(null=True, blank=True, db_index=True)
    revoke_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-granted_at", "-id"]

    def snapshot(self):
        return {"location": self.location.code, "key": self.key, "label": self.label,
                "revoked": bool(self.revoked_at), "revoke_reason": self.revoke_reason}


class CashShortageAlert(models.Model):
    """T-054 (owner, D-065): one branch day whose cash shortage is above settings.CASH_SHORTAGE_ALERT_RIAL. `amount` is
    kept in step with the day's figures by branch.services.refresh_shortage_alert (called after every report save,
    delete / restore, owner override and receivable void); it is never typed. The owner's «دیدم» stores the amount
    seen; a later different amount shows the alert again. Never deleted."""
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="shortage_alerts")
    business_date = models.DateField()
    # T-055 (owner): empty = the cash report; a card = that card's shortage (real − system balance), same threshold
    source = models.ForeignKey(PaymentSource, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    amount = models.BigIntegerField(default=0)          # current shortage (rial); 0 = no shortage any more
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    seen_amount = models.BigIntegerField(null=True, blank=True)
    seen_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-business_date", "location_id"]
        constraints = [
            models.UniqueConstraint(fields=["location", "business_date"], condition=Q(source__isnull=True),
                                    name="uniq_shortage_alert_cash_day"),
            models.UniqueConstraint(fields=["source", "business_date"], condition=Q(source__isnull=False),
                                    name="uniq_shortage_alert_card_day")]

    def snapshot(self):
        return {"location": self.location_id, "source": self.source_id, "date": self.business_date.isoformat(),
                "amount": self.amount,
                "seen_amount": self.seen_amount}



class ShortageAllowance(models.Model):
    """T-060 (owner, D-074): the DAILY shortage ALERT LIMIT (rial) of one card / POS (`source` set) or of a branch's cash
    report (`source` empty) — it only says when the alert comes, never that a shortage is acceptable (T-093c, D-111).
    Set only by the owner on «حد هشدار کسری» (branch.services.set_allowance, audited with
    old / new). No row = settings.CASH_SHORTAGE_ALERT_RIAL. One live row per card / per branch cash; a change updates
    the row in place (the history is the AuditLog). Never deleted."""
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="shortage_allowances")
    source = models.ForeignKey(PaymentSource, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    amount = models.BigIntegerField()                    # rial per day (entered in toman, × 10)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["location"], condition=Q(source__isnull=True),
                                    name="uniq_allowance_cash"),
            models.UniqueConstraint(fields=["source"], condition=Q(source__isnull=False),
                                    name="uniq_allowance_card")]

    def snapshot(self):
        return {"location": self.location_id, "source": self.source_id, "amount": self.amount}


class CharcoalUsage(models.Model):
    """T-068 (owner, D-089): «مصرف ذغال» of one branch on one day, in kilograms — ناهار / شام / جمع کل like the cash
    report. Stored only (for the future warehouse module); NEVER part of any money calculation. When two of the three
    are entered the third is calculated (branch.services.charcoal_complete). Saved with the cash report, audited
    (`charcoal.save`, before / after), never deleted (emptied fields = None)."""
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="charcoal_days")
    business_date = models.DateField("تاریخ", db_index=True)
    lunch_kg = models.DecimalField("ذغال ناهار (کیلو)", max_digits=7, decimal_places=2, null=True, blank=True)
    dinner_kg = models.DecimalField("ذغال شام (کیلو)", max_digits=7, decimal_places=2, null=True, blank=True)
    total_kg = models.DecimalField("ذغال جمع کل (کیلو)", max_digits=7, decimal_places=2, null=True, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["location", "business_date"], name="uniq_charcoal_per_day")]

    def values(self):
        return (self.lunch_kg, self.dinner_kg, self.total_kg)

    def snapshot(self):
        return {"lunch_kg": _kg(self.lunch_kg), "dinner_kg": _kg(self.dinner_kg), "total_kg": _kg(self.total_kg)}


def _kg(v):
    return None if v is None else format(v.normalize(), "f")


class CashDayNote(models.Model):
    """T-100 (owner): the optional «توضیحات» of one night's cash report (one branch, one day). Free text only: never
    required, never read by any calculation. A change adds a new version and keeps the old one (superseded); emptying
    it is a version with empty text. Audited (`cash_note.save`). Seen by the branch, the owner and the partners."""
    TEXT_MAX = 1000
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="cash_notes")
    business_date = models.DateField("تاریخ", db_index=True)
    text = models.TextField("توضیحات", max_length=TEXT_MAX, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["location", "business_date"],
                                               condition=models.Q(superseded_at__isnull=True),
                                               name="uniq_live_cash_note")]

    def snapshot(self):
        return {"location": self.location_id, "day": self.business_date.isoformat(), "text": self.text}
