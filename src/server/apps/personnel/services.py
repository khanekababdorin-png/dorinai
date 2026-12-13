"""
Personnel: THE ONE place for employee validation, expense linking, attendance rules and the monthly salary
calculation (T-011, owner decision 1405/09/23). Shared by all three branches; nothing branch-specific in code.

MONTHLY SALARY (display only — nothing is posted, nothing is stored):
    روزانه        = حقوق ماهانه ÷ ۳۰            (integer rial, rounded DOWN: salary // 30)
    پایه‌ی ماه     = حقوق ماهانه                  (full month)
                  = روزانه × روزهای کارکرد       (first month when hired after the 1st: days from the hire date to the
                                                 end of that Jalali month, inclusive; never above the monthly salary)
    قابل پرداخت    = پایه + max(2 − مرخصی اختیاری, 0) × روزانه − غیبت × روزانه − Σ مساعده‌های ماه
    پرداخت‌شده     = Σ «تسویه حقوق» of the month;   مانده = قابل پرداخت − پرداخت‌شده
  - Advances / settlements count in the Jalali month of the EXPENSE DATE; void expenses are excluded.
  - No attendance row for the month -> «ناقص — حضور و غیاب ثبت نشده» (never treated as zero).
  - Off days used ≠ 2 -> warning only (never blocks).
"""
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.branch.models import Expense
from apps.branch.services import BusinessError, can_edit_day, edit_window_message
from apps.core import audit, jalali
from apps.core.money import format_amount
from apps.core.suggest import normalize
from .models import Attendance, Employee

REQUIRED_OFF_DAYS = 2
LEAVE_ALLOWANCE = 2
DAYS_FOR_DAILY = 30
ADVANCE_PREFIX = "مساعده"
SETTLEMENT_PREFIX = "تسویه حقوق"


# ------------------------------------------------------------------ validation helpers

def digits(value) -> str:
    """Persian/Arabic digits -> Latin; spaces, dashes and dots removed."""
    return re.sub(r"[\s\-\.]", "", jalali.to_ascii_digits(str(value or "")).translate(
        str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")))


def valid_national_id(code: str) -> bool:
    """Iranian national ID: 10 digits, not all the same digit, with the official check digit."""
    if not re.fullmatch(r"\d{10}", code or "") or len(set(code)) == 1:
        return False
    check = int(code[9])
    s = sum(int(code[i]) * (10 - i) for i in range(9)) % 11
    return check == s if s < 2 else check == 11 - s


def mask(value: str) -> str:
    """Lists show only the last 4 characters (card, Sheba, national ID)."""
    value = value or ""
    return f"•••• {value[-4:]}" if len(value) > 4 else value


def clean_employee_data(data: dict) -> dict:
    """Normalises and validates EVERY field (all required). Raises BusinessError listing what is wrong."""
    d = {k: (v.strip() if isinstance(v, str) else v) for k, v in data.items()}
    errors = {}
    for k, label in (("first_name", "نام"), ("last_name", "نام خانوادگی"), ("address", "نشانی")):
        d[k] = " ".join((d.get(k) or "").split())
        if not d[k]:
            errors[k] = f"{label} را بنویسید."
    d["national_id"] = digits(d.get("national_id"))
    if not valid_national_id(d["national_id"]):
        errors["national_id"] = "کد ملی باید ۱۰ رقم و معتبر باشد."
    for k, label in (("phone", "تلفن همراه"), ("relative_phone", "تلفن یکی از بستگان")):
        d[k] = digits(d.get(k))
        if not re.fullmatch(r"0\d{10}", d[k]):
            errors[k] = f"{label} باید ۱۱ رقم و با ۰ شروع شود (مثل ۰۹۱۲۱۲۳۴۵۶۷ یا ۰۲۱۱۲۳۴۵۶۷۸)."
    d["card_number"] = digits(d.get("card_number"))
    if not re.fullmatch(r"\d{16}", d["card_number"]):
        errors["card_number"] = "شماره کارت باید ۱۶ رقم باشد."
    sheba = digits(d.get("sheba")).upper()
    if re.fullmatch(r"\d{24}", sheba):
        sheba = "IR" + sheba
    d["sheba"] = sheba
    if not re.fullmatch(r"IR\d{24}", sheba):
        errors["sheba"] = "شماره شبا باید IR و ۲۴ رقم باشد."
    hire = d.get("hire_date")
    if not hire:
        errors["hire_date"] = "تاریخ شروع به کار را انتخاب کنید."
    elif hire > timezone.localdate():
        errors["hire_date"] = "تاریخ شروع به کار نمی‌تواند در آینده باشد."
    salary = d.get("monthly_salary")
    if not salary or salary <= 0:
        errors["monthly_salary"] = "حقوق ماهانه را وارد کنید (بیشتر از صفر)."
    if errors:
        err = BusinessError(" ".join(errors.values()))
        err.fields = errors
        raise err
    return d


FIELDS = ("first_name", "last_name", "national_id", "address", "relative_phone", "phone", "card_number", "sheba",
          "hire_date", "monthly_salary")


def _check_unique_name(location, first, last, exclude=None):
    """Active employees of one branch have distinct full names, so «مساعده {نام}» always means one person."""
    target = normalize(f"{first} {last}")
    for e in Employee.objects.filter(location=location, is_active=True).exclude(pk=getattr(exclude, "pk", None)):
        if normalize(e.full_name) == target:
            err = BusinessError("کارمند فعال دیگری با همین نام در این شعبه هست؛ نام را کامل‌تر بنویسید.")
            err.fields = {"last_name": str(err)}
            raise err


def _check_write(user, location):
    if not user.can_write_location(location):
        raise BusinessError("دسترسی ثبت در این شعبه را ندارید.")


# ------------------------------------------------------------------ employee: create / edit / deactivate

@transaction.atomic
def create_employee(request, *, location, data):
    _check_write(request.user, location)
    d = clean_employee_data(data)
    _check_unique_name(location, d["first_name"], d["last_name"])
    e = Employee.objects.create(location=location, created_by=request.user, **{k: d[k] for k in FIELDS})
    audit.log(request, "employee.create", obj=e, location=location, after=e.snapshot(),
              summary=f"ثبت کارمند «{e.full_name}»")
    return e


@transaction.atomic
def update_employee(request, *, employee, data):
    _check_write(request.user, employee.location)
    d = clean_employee_data(data)
    if employee.is_active:
        _check_unique_name(employee.location, d["first_name"], d["last_name"], exclude=employee)
    before = employee.snapshot()
    for k in FIELDS:
        setattr(employee, k, d[k])
    employee.updated_by, employee.updated_at = request.user, timezone.now()
    employee.save()
    audit.log(request, "employee.update", obj=employee, location=employee.location, before=before,
              after=employee.snapshot(), summary=f"ویرایش کارمند «{employee.full_name}»")
    return employee


@transaction.atomic
def deactivate_employee(request, *, employee, day, reason):
    _check_write(request.user, employee.location)
    if not employee.is_active:
        raise BusinessError("این کارمند قبلاً غیرفعال شده است.")
    reason = (reason or "").strip()
    if not day or not reason:
        raise BusinessError("تاریخ و دلیل غیرفعال‌سازی را وارد کنید.")
    if day > timezone.localdate():
        raise BusinessError("تاریخ غیرفعال‌سازی نمی‌تواند در آینده باشد.")
    if day < employee.hire_date:
        raise BusinessError("تاریخ غیرفعال‌سازی نمی‌تواند پیش از تاریخ شروع به کار باشد.")
    before = employee.snapshot()
    employee.is_active, employee.deactivated_on, employee.deactivation_reason = False, day, reason[:300]
    employee.deactivated_by = request.user
    employee.save(update_fields=["is_active", "deactivated_on", "deactivation_reason", "deactivated_by"])
    audit.log(request, "employee.deactivate", obj=employee, location=employee.location, before=before,
              after=employee.snapshot(), summary=f"غیرفعال‌سازی کارمند «{employee.full_name}». دلیل: {reason}")


# ------------------------------------------------------------------ expenses: suggestions and link

def expense_suggestions(location) -> list[str]:
    """«مساعده {نام}» and «تسویه حقوق {نام}» for every ACTIVE employee of THIS branch (never another branch)."""
    if location is None:
        return []
    out = []
    for e in Employee.objects.filter(location=location, is_active=True):
        out += [f"{ADVANCE_PREFIX} {e.full_name}", f"{SETTLEMENT_PREFIX} {e.full_name}"]
    return out


def match_expense(location, description, current=None):
    """(employee, kind) when the description is exactly «مساعده {نام}» / «تسویه حقوق {نام}» of an employee of the
    same branch (Persian-normalised), else (None, ""). New links: active employees only; an expense already linked
    keeps its (possibly deactivated) employee while its description still names them."""
    text = normalize(description)
    for prefix, kind in ((ADVANCE_PREFIX, Expense.EmployeeKind.ADVANCE),
                         (SETTLEMENT_PREFIX, Expense.EmployeeKind.SETTLEMENT)):
        p = normalize(prefix) + " "
        if not text.startswith(p):
            continue
        name = text[len(p):]
        if current is not None and normalize(current.full_name) == name and current.location_id == location.pk:
            return current, kind
        for e in Employee.objects.filter(location=location, is_active=True):
            if normalize(e.full_name) == name:
                return e, kind
    return None, ""


def link_expense(expense):
    """Sets expense.employee / employee_kind from its description (called before save on create and edit)."""
    expense.employee, expense.employee_kind = match_expense(expense.location, expense.description,
                                                            current=expense.employee)
    return expense


# ------------------------------------------------------------------ Jalali months

def month_bounds(jy, jm):
    start = date(*jalali.jalali_to_gregorian(jy, jm, 1))
    ny, nm = (jy + 1, 1) if jm == 12 else (jy, jm + 1)
    end = date(*jalali.jalali_to_gregorian(ny, nm, 1)) - timedelta(days=1)
    return start, end


def month_of(day):
    jy, jm, _ = jalali.to_jalali(day)
    return jy, jm


def shift_month(jy, jm, n):
    k = jy * 12 + (jm - 1) + n
    return k // 12, k % 12 + 1


def month_label(jy, jm):
    return f"{jalali.MONTHS[jm - 1]} {jalali.to_fa_digits(jy)}"


def can_edit_month(user, location, jy, jm) -> bool:
    """Attendance follows THE ONE edit-window rule: a month can be entered/edited while at least one of its days is
    inside the user's window (= its last non-future day is). Future months: never. Owner: any past/current month."""
    start, end = month_bounds(jy, jm)
    today = timezone.localdate()
    if start > today:
        return False
    return can_edit_day(user, location, min(end, today))


# ------------------------------------------------------------------ attendance

@transaction.atomic
def save_attendance(request, *, employee, jy, jm, off_days, leave_days, absence_days, note=""):
    if not can_edit_month(request.user, employee.location, jy, jm):
        raise BusinessError(edit_window_message())
    start, end = month_bounds(jy, jm)
    if end < employee.hire_date:
        raise BusinessError("این ماه پیش از تاریخ شروع به کار کارمند است.")
    vals = (off_days, leave_days, absence_days)
    if any(v is None or v < 0 for v in vals):
        raise BusinessError("تعداد روزها را وارد کنید (صفر یا بیشتر).")
    if sum(vals) > (end - start).days + 1:
        raise BusinessError("جمع روزهای off، مرخصی و غیبت از تعداد روزهای ماه بیشتر است.")
    att = Attendance.objects.filter(employee=employee, jyear=jy, jmonth=jm).first()
    before = att.snapshot() if att else None
    if att is None:
        att = Attendance(employee=employee, jyear=jy, jmonth=jm, created_by=request.user)
    else:
        att.updated_by, att.updated_at = request.user, timezone.now()
    att.off_days, att.leave_days, att.absence_days, att.note = off_days, leave_days, absence_days, (note or "").strip()[:300]
    att.save()
    audit.log(request, "attendance.update" if before else "attendance.create", obj=att, location=employee.location,
              before=before, after=att.snapshot(),
              summary=f"حضور و غیاب {employee.full_name} — {month_label(jy, jm)}")
    return att


# ------------------------------------------------------------------ monthly salary (display only)

@dataclass
class MonthSalary:
    employee: Employee
    jy: int
    jm: int
    start: date
    end: date
    before_hire: bool = False
    attendance: Attendance | None = None
    daily: int = 0
    worked_days: int = 0              # days counted in the base (full month = all days)
    partial: bool = False
    base: int = 0
    leave_bonus_days: int = 0
    leave_bonus: int = 0
    absence_deduction: int = 0
    advances: int = 0
    settlements: int = 0
    payable: int | None = None        # None = incomplete (no attendance)
    warnings: list = field(default_factory=list)
    expenses: list = field(default_factory=list)

    @property
    def remaining(self):
        return None if self.payable is None else self.payable - self.settlements

    @property
    def label(self):
        return month_label(self.jy, self.jm)


def month_salary(employee, jy, jm) -> MonthSalary:
    start, end = month_bounds(jy, jm)
    r = MonthSalary(employee, jy, jm, start, end)
    if end < employee.hire_date:
        r.before_hire = True
        return r
    r.daily = employee.monthly_salary // DAYS_FOR_DAILY
    if employee.hire_date > start:                               # first month: pro-rated by days
        r.partial = True
        r.worked_days = (end - employee.hire_date).days + 1
        r.base = min(employee.monthly_salary, r.daily * r.worked_days)
    else:
        r.worked_days = (end - start).days + 1
        r.base = employee.monthly_salary
    qs = (Expense.objects.filter(employee=employee, expense_date__gte=start, expense_date__lte=end)
          .select_related("payment_source").order_by("expense_date", "expense_time", "id"))
    r.expenses = list(qs)
    live = qs.filter(is_void=False)
    r.advances = live.filter(employee_kind=Expense.EmployeeKind.ADVANCE).aggregate(s=Sum("amount"))["s"] or 0
    r.settlements = live.filter(employee_kind=Expense.EmployeeKind.SETTLEMENT).aggregate(s=Sum("amount"))["s"] or 0
    r.attendance = Attendance.objects.filter(employee=employee, jyear=jy, jmonth=jm).first()
    if r.attendance is None:
        r.warnings.append("حضور و غیاب این ماه ثبت نشده است؛ مبلغ قابل پرداخت ناقص است.")
        return r
    a = r.attendance
    r.leave_bonus_days = max(LEAVE_ALLOWANCE - a.leave_days, 0)
    r.leave_bonus = r.leave_bonus_days * r.daily
    r.absence_deduction = a.absence_days * r.daily
    r.payable = r.base + r.leave_bonus - r.absence_deduction - r.advances
    if a.off_days != REQUIRED_OFF_DAYS:
        r.warnings.append(f"روز off استفاده‌شده {jalali.to_fa_digits(a.off_days)} روز است؛ باید "
                          f"{jalali.to_fa_digits(REQUIRED_OFF_DAYS)} روز باشد.")
    return r


def describe(r: MonthSalary) -> str:
    """One-line explanation of the calculation (shown under the figures)."""
    return (f"روزانه = {format_amount(r.employee.monthly_salary)} ÷ ۳۰ = {format_amount(r.daily)} ریال (گرد به پایین).")
