"""T-110 part A (owner, D-130) — «فاکتور خرید شعبه»: goods a branch buys itself (soft drinks …). SEPARATE records on
purpose: warehouse.Purchase / PurchaseLine are central's (its stock, prices, yields and lists read ALL of those rows), so a
branch invoice never touches them. Rules and every reader: warehouse.bought.

* BranchInvoice        one paper invoice of one branch: supplier (its account at THIS branch, or a typed name), the real date,
                       number, discount / delivery, total. Money state (never stored as a word, read live by bought.state_of):
                       `expense` / `entry` = the ONE money record; `made` = the invoice made it (one document), else it was
                       only linked (never touched).
* BranchInvoiceLine    one row; an edit replaces the rows (old ones superseded, never deleted).
* BranchInvoiceSetting one row per branch: who may enter (owner), and «فاکتورها تا تاریخ … کامل است» (accountant)."""
from django.conf import settings
from django.db import models
from django.db.models import Q

USER = settings.AUTH_USER_MODEL


class BranchInvoice(models.Model):
    location = models.ForeignKey("core.Location", on_delete=models.PROTECT, related_name="+")
    account = models.ForeignKey("parties.PartyAccount", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                verbose_name="تأمین‌کننده")
    typed_name = models.CharField("نام فروشنده", max_length=100, blank=True)      # paid on the spot, no account
    invoice_date = models.DateField("تاریخ فاکتور", db_index=True)
    number = models.CharField("شماره فاکتور", max_length=60, blank=True)
    number_key = models.CharField(max_length=60, blank=True, db_index=True, editable=False)     # bought.number_key(number)
    discount = models.BigIntegerField("تخفیف (ریال)", default=0)
    delivery = models.BigIntegerField("کرایه (ریال)", default=0)
    total = models.BigIntegerField("جمع فاکتور (ریال)")                  # Σ rows − discount + delivery (bought.total_of)
    expense = models.ForeignKey("branch.Expense", null=True, blank=True, on_delete=models.PROTECT, related_name="goods_invoices")
    entry = models.ForeignKey("parties.CounterpartyEntry", null=True, blank=True, on_delete=models.PROTECT,
                              related_name="goods_invoices")
    made = models.BooleanField(default=False)
    paid_on = models.DateField("تاریخ پرداخت", null=True, blank=True)      # empty = the invoice date (a made expense only)
    money_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    money_at = models.DateTimeField(null=True, blank=True)
    paper_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    paper_at = models.DateTimeField("کاغذ رسید", null=True, blank=True)
    fix_note = models.CharField("نیاز به اصلاح", max_length=200, blank=True)
    fix_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    fix_at = models.DateTimeField(null=True, blank=True)
    client_token = models.CharField(max_length=64, null=True, blank=True, unique=True, editable=False)
    form_hash = models.CharField(max_length=40, blank=True, default="", editable=False)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)
    is_void = models.BooleanField(default=False, db_index=True)
    voided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)
    void_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-invoice_date", "-id"]
        constraints = [
            models.CheckConstraint(name="wh_binv_total_positive", condition=Q(total__gt=0)),
            models.CheckConstraint(name="wh_binv_extras_not_negative", condition=Q(discount__gte=0) & Q(delivery__gte=0)),
            models.CheckConstraint(name="wh_binv_supplier", condition=Q(account__isnull=False) | ~Q(typed_name="")),
            models.CheckConstraint(name="wh_binv_one_money", condition=Q(expense__isnull=True) | Q(entry__isnull=True)),
            models.CheckConstraint(name="wh_binv_made_has_money",
                                   condition=Q(made=False) | Q(expense__isnull=False) | Q(entry__isnull=False)),
            # one supplier entry = one live invoice; one expense may cover several (up to its amount, bought.link)
            models.UniqueConstraint(fields=["entry"], condition=Q(is_void=False, entry__isnull=False), name="wh_binv_entry_once"),
            models.UniqueConstraint(fields=["expense"], condition=Q(is_void=False, made=True, expense__isnull=False),
                                    name="wh_binv_made_expense_once"),
        ]

    @property
    def supplier(self):
        return self.account.counterparty.name if self.account_id else self.typed_name

    @property
    def amount(self):                       # what «حذف مالک» and the lists call the figure of a record
        return self.total

    def current_lines(self):
        return self.lines.filter(superseded_at__isnull=True).select_related("item").order_by("sort_order", "id")

    def snapshot(self):
        return {"account": self.account_id, "typed_name": self.typed_name, "date": self.invoice_date.isoformat(),
                "number": self.number, "discount": self.discount, "delivery": self.delivery, "total": self.total,
                "expense": self.expense_id, "entry": self.entry_id, "made": self.made,
                "paid_on": self.paid_on.isoformat() if self.paid_on else None, "fix_note": self.fix_note,
                "paper": bool(self.paper_at), "is_void": self.is_void, "void_reason": self.void_reason}


class BranchInvoiceLine(models.Model):
    class Per(models.TextChoices):
        PACK = "pack", "هر بسته"
        UNIT = "unit", "هر واحد"

    invoice = models.ForeignKey(BranchInvoice, on_delete=models.PROTECT, related_name="lines")
    item = models.ForeignKey("warehouse.Item", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    typed_name = models.CharField("نام کالای تازه", max_length=100, blank=True)      # stays after the owner connects it
    unit = models.CharField("واحد", max_length=8, blank=True)               # the item's unit when saved ("" = not connected)
    pack_name = models.CharField("بسته", max_length=20, blank=True)
    pack_content = models.DecimalField("محتوای هر بسته", max_digits=12, decimal_places=3, null=True, blank=True)
    packs = models.PositiveIntegerField("تعداد بسته", null=True, blank=True)
    loose = models.DecimalField("تکی", max_digits=12, decimal_places=3, null=True, blank=True)
    qty = models.DecimalField("مقدار", max_digits=12, decimal_places=3)       # packs × content + loose
    price = models.BigIntegerField("قیمت (ریال)")
    price_per = models.CharField("قیمت برای", max_length=4, choices=Per.choices, default=Per.UNIT)
    amount = models.BigIntegerField("مبلغ ردیف (ریال)")
    sort_order = models.PositiveIntegerField(default=0)
    resolved_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["invoice", "sort_order", "id"]
        constraints = [
            models.CheckConstraint(name="wh_bline_qty_positive", condition=Q(qty__gt=0)),
            models.CheckConstraint(name="wh_bline_money_not_negative", condition=Q(price__gte=0) & Q(amount__gte=0)),
            models.CheckConstraint(name="wh_bline_item_or_name", condition=Q(item__isnull=False) | ~Q(typed_name="")),
            models.CheckConstraint(name="wh_bline_content_positive",
                                   condition=Q(pack_content__isnull=True) | Q(pack_content__gt=0)),
        ]

    @classmethod
    def live(cls):
        return cls.objects.filter(superseded_at__isnull=True, invoice__is_void=False)

    @property
    def name(self):
        return self.typed_name or self.item.name

    def snapshot(self):
        s = lambda x: None if x is None else str(x)      # noqa: E731
        return {"item": self.item_id, "typed_name": self.typed_name, "qty": s(self.qty), "packs": self.packs,
                "content": s(self.pack_content), "loose": s(self.loose), "price": self.price, "per": self.price_per,
                "amount": self.amount}


class BranchInvoiceSetting(models.Model):
    class Who(models.TextChoices):
        BOTH = "both", "مدیر و حسابدار"
        MANAGER = "manager", "فقط مدیر"
        ACCOUNTANT = "accountant", "فقط حسابدار"

    location = models.OneToOneField("core.Location", on_delete=models.PROTECT, related_name="goods_invoice_setting")
    who = models.CharField("ثبت فاکتور کالا", max_length=10, choices=Who.choices, default=Who.BOTH)
    who_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    who_at = models.DateTimeField(null=True, blank=True)
    complete_upto = models.DateField("فاکتورها تا این تاریخ کامل است", null=True, blank=True)
    upto_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    upto_at = models.DateTimeField(null=True, blank=True)

    def snapshot(self):
        return {"location": self.location_id, "who": self.who,
                "complete_upto": self.complete_upto.isoformat() if self.complete_upto else None}
