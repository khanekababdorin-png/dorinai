"""T-107a (owner, D-126): a staff payment AFTER saving — change its amount, source, date or note, or void it.

ONE payment = one expense, or the two rows of a split payment («تسویه حقوق» + «مساعده», one staff_split token). Every
figure that depends on it (cards / cash, the person's remaining and status, the branch's debt to central for central
staff, expense totals, home) reads the expense live, so nothing else is written here. Real balances typed by people are
never touched. Who may: the edit-window rule of the paying branch (branch.services.check_edit_day), as every expense."""
from django.db import transaction
from django.utils import timezone

from apps.branch import services as branch_services
from apps.branch.models import Expense
from apps.branch.services import BusinessError
from apps.central import services as central_services
from apps.core import audit
from apps.core.db import lock_location
from apps.core.money import format_amount

from . import services as ps
from .models import Employee

STAFF = (Expense.EmployeeKind.ADVANCE, Expense.EmployeeKind.SETTLEMENT)


def is_staff_payment(expense) -> bool:
    """THE ONE test: an expense that is on a person's salary account."""
    return bool(expense.employee_id and expense.employee_kind in STAFF)


def payment_rows(expense, lock=False) -> list:
    """The live rows of the ONE payment `expense` belongs to (settlement first): itself, and its split partner."""
    qs = Expense.objects.select_for_update() if lock else Expense.objects.all()
    if expense.staff_split:
        qs = qs.filter(staff_split=expense.staff_split, location_id=expense.location_id)
    else:
        qs = qs.filter(pk=expense.pk)
    return list(qs.filter(is_void=False).order_by("pk"))


def _locked(request, expense):
    """Branch lock → person lock → the stored rows; BusinessError when it is gone or not this user's day."""
    lock_location(expense.location)
    Employee.objects.select_for_update().get(pk=expense.employee_id)
    rows = payment_rows(expense, lock=True)
    if expense.pk not in {r.pk for r in rows}:
        raise BusinessError("این پرداخت قبلاً باطل شده است.")
    for r in rows:
        if not branch_services.can_edit_day(request.user, r.location, r.expense_date):
            raise BusinessError(branch_services.edit_window_message())
    return rows


@transaction.atomic
def edit_payment(request, expense, *, amount, source, day, note=""):
    """Changes ONE staff payment. `amount` belongs to the row `expense`; source, date and note are the same for both rows
    of a split payment. The full / not full rule after a changed amount: services._full_after_edit (inside link_expense).
    Returns (expense, [warnings])."""
    from apps.branch import review
    if not amount or amount <= 0:
        raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
    note = (note or "").strip()[:150]
    rows = _locked(request, expense)
    branch_services.check_edit_day(request.user, expense.location, day)
    this = next(r for r in rows if r.pk == expense.pk)
    if source.location_id != this.location_id:
        raise BusinessError("منبع پرداخت متعلق به این شعبه نیست.")
    if source.pk != this.payment_source_id and not source.is_active:
        raise BusinessError("این کارت غیرفعال است؛ یک منبع فعال انتخاب کنید.")
    if source.requires_note and not note:
        raise BusinessError("برای این کارت، توضیح را بنویسید.")
    msgs, was_full = [], this.salary_full
    for row in rows:
        stored = Expense.objects.select_related("employee").get(pk=row.pk)
        new_amount = amount if row.pk == this.pk else row.amount
        central_services.check_expense_change(stored, new_amount=new_amount, new_date=day, user=request.user)
        before = row.snapshot()
        row.amount, row.expense_date, row.payment_source, row.source_note = new_amount, day, source, note
        month = (row.salary_jyear, row.salary_jmonth) if row.salary_jyear else None
        ps.link_expense(row, month, stored=stored)
        row.updated_by, row.updated_at = request.user, timezone.now()
        row.save()
        audit.log(request, "expense.update", obj=row, location=row.location, before=before, after=row.snapshot(),
                  summary=f"ویرایش پرداخت پرسنل — {row.description}")
        review.on_expense_saved(request, row)
        central_services.sync_auto_payment(request, row, old_amount=stored.amount)
    if was_full and not this.salary_full:
        msgs.append(f"مبلغ کمتر از کل مانده است: «تسویه حقوق» معمولی شد و حقوق "
                    f"{ps.month_label(this.salary_jyear, this.salary_jmonth)} دوباره باز است.")
    left = ps.departed_period(this.employee) if not this.employee.is_active else None
    msgs += [w for w in (ps.overpay_warning(this.employee, this, left),
                         ps.low_advance_warning(this.employee, day)
                         if this.employee_kind == Expense.EmployeeKind.ADVANCE else "") if w]
    return this, msgs


@transaction.atomic
def void_payment(request, expense, reason) -> list:
    """Voids ONE staff payment (kept with its reason, never deleted); a split payment: both rows together."""
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل ابطال را بنویسید.")
    rows = _locked(request, expense)
    for row in rows:
        central_services.check_expense_change(row, voiding=True, user=request.user)
        before = row.snapshot()
        row.is_void, row.voided_by, row.voided_at, row.void_reason = True, request.user, timezone.now(), reason[:300]
        row.save()
        audit.log(request, "expense.void", obj=row, location=row.location, before=before, after=row.snapshot(),
                  summary=f"ابطال هزینه {format_amount(row.amount)} ریال. دلیل: {reason}")
        central_services.sync_auto_payment(request, row)
    return rows
