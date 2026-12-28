"""T-076 (owner, D-096): «قرض کالا» — goods lent between any two of the 4 places (3 branches + Central).

GOODS AND QUANTITY ONLY. There is NO amount field anywhere in this app, and nothing here is read by any money,
balance, card, cash or debt calculation (central.services.balance, finance, branch, parties never import it).

The rule is always: THE GIVER RECORDS, THE RECEIVER APPROVES.
- A loan is recorded by the LENDING place (it gives the goods) and approved / rejected by the RECEIVING place.
- A return is recorded by the place giving the goods back (the borrower) and approved by the original lender.
- Nothing counts before approval. An edit / cancel after approval is requested by the recording side and approved
  by the other side (GoodsLoanChange). The owner only views. Records are never deleted (cancelled with a reason);
  every action is in the AuditLog with before / after.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.core import jalali
from apps.core.models import Location

USER = settings.AUTH_USER_MODEL


def format_qty(q) -> str:
    """«۲» / «۲٫۵» — a quantity without trailing zeros, Persian digits."""
    if q is None:
        return ""
    q = Decimal(q).normalize()
    s = format(q, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return jalali.to_fa_digits(s.replace(".", "٫"))


class Status(models.TextChoices):
    PENDING = "pending", "منتظر تأیید"
    APPROVED = "approved", "تأییدشده"
    REJECTED = "rejected", "ردشده"
    CANCELLED = "cancelled", "لغوشده"


class _Record(models.Model):
    status = models.CharField("وضعیت", max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    note = models.CharField("توضیحات", max_length=300, blank=True)
    review_note = models.CharField("دلیل رد", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField("زمان ثبت", auto_now_add=True)
    updated_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+", null=True, blank=True)
    updated_at = models.DateTimeField("زمان اصلاح", null=True, blank=True)
    reviewed_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+", null=True, blank=True)
    reviewed_at = models.DateTimeField("زمان تأیید / رد", null=True, blank=True)
    cancel_reason = models.CharField("دلیل لغو", max_length=300, blank=True)
    client_token = models.CharField(max_length=64, null=True, blank=True, unique=True)   # one record per form (double click)

    class Meta:
        abstract = True

    @property
    def qty_label(self):
        return format_qty(self.quantity)


class GoodsLoan(_Record):
    lender = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="goods_lent",
                               verbose_name="دهنده (ثبت می‌کند)")
    borrower = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="goods_borrowed",
                                 verbose_name="گیرنده (تأیید می‌کند)")
    loan_date = models.DateField("تاریخ", db_index=True)
    goods = models.CharField("نام کالا", max_length=120)
    quantity = models.DecimalField("مقدار", max_digits=12, decimal_places=3)
    unit = models.CharField("واحد", max_length=30)
    # T-101 (owner, D-119): OPTIONAL warehouse item. With one, `quantity` is in the item's unit (kg / piece) and an
    # APPROVED loan moves stock (lender −, borrower +; an approved return the opposite), read live in
    # warehouse.stock._loan_moves. Quantity only — no money, no debt. Old loans without an item stay as they are.
    stock_item = models.ForeignKey("warehouse.Item", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                   verbose_name="کالای انبار")

    FIELDS = ("loan_date", "stock_item", "goods", "quantity", "unit", "note")

    class Meta:
        ordering = ["-loan_date", "-id"]
        verbose_name = "قرض کالا"

    def __str__(self):
        return f"{self.goods} {self.quantity} {self.unit}"

    # the giver records, the receiver approves
    @property
    def recorder_place(self):
        return self.lender

    @property
    def approver_place(self):
        return self.borrower

    def snapshot(self):
        return {"lender": self.lender.name, "borrower": self.borrower.name, "date": self.loan_date.isoformat(),
                "goods": self.goods, "quantity": str(self.quantity), "unit": self.unit, "note": self.note,
                "stock_item": self.stock_item_id, "status": self.status, "review_note": self.review_note, "cancel_reason": self.cancel_reason}


class GoodsLoanReturn(_Record):
    """Goods given back (all or part). Recorded by the borrower (the giver now), approved by the original lender."""
    loan = models.ForeignKey(GoodsLoan, on_delete=models.PROTECT, related_name="returns")
    return_date = models.DateField("تاریخ برگشت")
    quantity = models.DecimalField("مقدار برگشتی", max_digits=12, decimal_places=3)

    FIELDS = ("return_date", "quantity", "note")

    class Meta:
        ordering = ["-return_date", "-id"]
        verbose_name = "برگشت قرض کالا"

    @property
    def recorder_place(self):
        return self.loan.borrower

    @property
    def approver_place(self):
        return self.loan.lender

    @property
    def unit(self):
        return self.loan.unit

    def snapshot(self):
        return {"loan": self.loan_id, "date": self.return_date.isoformat(), "quantity": str(self.quantity),
                "note": self.note, "status": self.status, "review_note": self.review_note,
                "cancel_reason": self.cancel_reason}


class GoodsLoanChange(models.Model):
    """An edit or cancel of an APPROVED loan / return: requested by the recording side, approved by the other side.
    Until approved the record keeps counting as it is."""

    class Kind(models.TextChoices):
        EDIT = "edit", "اصلاح"
        CANCEL = "cancel", "لغو"

    class CStatus(models.TextChoices):
        PENDING = "pending", "منتظر تأیید"
        APPROVED = "approved", "تأییدشده"
        REJECTED = "rejected", "ردشده"

    loan = models.ForeignKey(GoodsLoan, on_delete=models.PROTECT, related_name="changes")
    loan_return = models.ForeignKey(GoodsLoanReturn, on_delete=models.PROTECT, related_name="changes", null=True, blank=True)
    kind = models.CharField("نوع", max_length=8, choices=Kind.choices)
    data = models.JSONField("مقادیر پیشنهادی", default=dict, blank=True)
    reason = models.CharField("دلیل", max_length=300, blank=True)
    status = models.CharField("وضعیت", max_length=16, choices=CStatus.choices, default=CStatus.PENDING, db_index=True)
    review_note = models.CharField("دلیل رد", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField("زمان ثبت", auto_now_add=True)
    reviewed_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+", null=True, blank=True)
    reviewed_at = models.DateTimeField("زمان تأیید / رد", null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "درخواست اصلاح / لغو قرض کالا"
        constraints = [   # one open request per loan / per return, enforced by the database
            models.UniqueConstraint(fields=["loan"], condition=models.Q(status="pending", loan_return__isnull=True),
                                    name="uniq_open_loan_change"),
            models.UniqueConstraint(fields=["loan_return"], condition=models.Q(status="pending", loan_return__isnull=False),
                                    name="uniq_open_return_change"),
        ]

    @property
    def target(self):
        return self.loan_return if self.loan_return_id else self.loan

    def snapshot(self):
        return {"kind": self.kind, "data": self.data, "reason": self.reason, "status": self.status,
                "review_note": self.review_note}
