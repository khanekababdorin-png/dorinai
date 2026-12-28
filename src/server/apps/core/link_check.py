"""T-101 PART B (owner, D-119): READ-ONLY list of old records of the other linked places (check_links).

Nothing here writes or "fixes" anything; the owner picks the right one in the app. Each problem is a dict like
central.link_check: branch, date, kind, why, amounts, difference, dates, last change. Names only where the record
already shows one (a staff payment's person); never a salary, never another personal detail."""
from django.db.models import F

from apps.central.link_check import last_change
from apps.core import jalali
from apps.core.money import format_amount


def _row(branch, day, kind, why, amount=None, last="—", supplier=""):
    return {"branch": branch, "date": day, "kind": kind, "why": why, "supplier": supplier,
            "amounts": format_amount(amount) if amount is not None else "—", "difference": 0,
            "dates": jalali.format_input(day) if day else "—", "others": "", "last": last, "before_start": False}


def staff_problems(location) -> list:
    """Staff payments whose text names a person but no person is linked, or another active person than the linked one
    (a renamed person linked by id is correct since T-101 and not listed)."""
    from apps.branch.models import Expense
    from apps.personnel.services import (ADVANCE_PREFIX, SETTLEMENT_PREFIX, match_expense)
    from apps.core.suggest import normalize
    out = []
    prefixes = tuple(normalize(p) + " " for p in (ADVANCE_PREFIX, SETTLEMENT_PREFIX))
    for e in (Expense.objects.filter(location=location, is_void=False).select_related("employee")
              .order_by("expense_date", "id")):
        if not normalize(e.description).startswith(prefixes):
            continue
        named, _ = match_expense(location, e.description)
        if e.employee_id is None:
            why = "متن نام شخص دارد ولی پرداخت به هیچ شخصی وصل نیست"
        elif named is not None and named.pk != e.employee_id:
            why = f"متن نام «{named.full_name}» است ولی پرداخت به «{e.employee.full_name}» وصل است"
        else:
            continue
        out.append(_row(location.name, e.expense_date, "پرداخت پرسنل", why, None, last_change(e)))   # never a salary
    return out


def employee_problems(location) -> list:
    """Inactive employees with an employment period still open (the following months would get a full salary)."""
    from apps.personnel.models import Employee
    out = []
    for emp in Employee.objects.filter(location=location, is_active=False, periods__end_date__isnull=True).distinct():
        out.append(_row(location.name, emp.deactivated_on, "پرسنل",
                        f"«{emp.full_name}» غیرفعال است ولی دوره‌ی کارش باز مانده", None, last_change(emp)))
    return out


def proposal_problems(location) -> list:
    """Open proposals older than the last edit of their invoice; open purchase requests older than their purchase."""
    from apps.central.models import CentralInvoiceChange
    from apps.core.models import AuditLog
    out = []
    for ch in (CentralInvoiceChange.objects.filter(invoice__location=location, status=CentralInvoiceChange.Status.PENDING)
               .select_related("invoice")):
        later = AuditLog.objects.filter(object_type="CentralInvoice", object_id=str(ch.invoice_id),
                                        created_at__gt=ch.created_at,
                                        action__in=("central_invoice.update", "owner.record_edit")).exists()
        if later or ch.invoice.is_void:
            out.append(_row(location.name, ch.invoice.invoice_date, "پیشنهاد اصلاح فاکتور مرکزی",
                            "پیشنهاد باز از نسخه‌ی قدیمی‌تر فاکتور است", ch.invoice.amount, last_change(ch.invoice, ch)))
    return out


def draft_problems() -> list:
    from apps.warehouse.models import PurchaseDraft
    from apps.warehouse.purchases import draft_is_stale
    out = []
    for d in (PurchaseDraft.objects.filter(status=PurchaseDraft.Status.PENDING, edit_of__isnull=False)
              .select_related("edit_of__entry", "account__counterparty")):
        if draft_is_stale(d):
            out.append(_row("مرکزی", d.purchase_date, "درخواست قیمت ویژه‌ی خرید",
                            "درخواست باز از نسخه‌ی قدیمی‌تر خرید است", d.edit_of.entry.amount,
                            last_change(d.edit_of, d), supplier=d.account.counterparty.name))
    return out


def invoice_status_problems(location) -> list:
    """Invoices that went from confirmed to pending through the ✎ editor (T-042 before D-084 / T-101)."""
    from apps.central.models import CentralInvoice
    from apps.core.models import AuditLog
    out = []
    for log in AuditLog.objects.filter(action="owner.record_edit", object_type="CentralInvoice", location=location):
        if (log.before or {}).get("status") == "confirmed" and (log.after or {}).get("status") == "pending":
            inv = CentralInvoice.objects.filter(pk=log.object_id).first()
            if inv is not None and not inv.is_void and inv.status != CentralInvoice.Status.CONFIRMED:
                out.append(_row(location.name, inv.invoice_date, "فاکتور مرکزی",
                                "با ✎ از «تأییدشده» به «در انتظار تأیید» رفته و از بدهی بیرون مانده", inv.amount,
                                last_change(inv)))
    return out


def receivable_problems(location) -> list:
    """Customer debts / payments of a cash report whose date is not the report's date."""
    from apps.branch.models import Receivable, ReceivablePayment
    out = []
    for r in (Receivable.objects.filter(location=location, closing__isnull=False, is_void=False)
              .exclude(created_on=F("closing__business_date")).select_related("closing")):
        out.append(_row(location.name, r.closing.business_date, "وجه مانده‌ی گزارش صندوق",
                        f"تاریخ طلب {jalali.format_input(r.created_on)} با تاریخ گزارش یکی نیست", r.amount,
                        last_change(r, r.closing)))
    for p in (ReceivablePayment.objects.filter(receivable__location=location, closing__isnull=False, is_void=False)
              .exclude(paid_on=F("closing__business_date")).select_related("closing")):
        out.append(_row(location.name, p.closing.business_date, "پرداختی وجه مانده‌ی گزارش صندوق",
                        f"تاریخ پرداخت {jalali.format_input(p.paid_on)} با تاریخ گزارش یکی نیست", p.amount,
                        last_change(p, p.closing)))
    return out


def other_problems(location) -> list:
    return (staff_problems(location) + employee_problems(location) + proposal_problems(location)
            + invoice_status_problems(location) + receivable_problems(location))
