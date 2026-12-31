"""
Personnel: THE ONE place for employee validation, employment periods, expense linking, attendance rules and the
monthly salary calculation (T-011 / T-011a, owner decisions 1405/09/23). Shared by all three branches.

MONTHLY SALARY (display only — nothing is posted, nothing is stored):
    T-048 (owner, D-057): REAL Jalali month lengths (months 1–6 = 31 days, 7–11 = 30, Esfand 29 / 30 in a leap
    year) — replaces «every month = 30 pay days, روزانه = حقوق ÷ ۳۰» of T-011a.
    روزهای ماه      = days of THAT Jalali month (month_days)
    روزانه          = حقوق ماهانه ÷ روزهای ماه        (integer rial, rounded DOWN) — used for partial months, half days,
                                                        leave above the allowance, absence and the unused-leave bonus
    روزهای کارکرد   = from max(start of period, 1st) to min(last working day, month end), inclusive, real calendar
                      days; summed over the employment periods in the month, at most روزهای ماه
    پایه            = a FULL month (روزهای کارکرد = روزهای ماه) = the fixed monthly salary, always (the rounding
                      remainder is never lost); a partial month = half_day_pay(روزهای کارکرد, روزانه)
    سهم off = سهم مرخصی = قاعده‌ی ارفاقی (T-047, owner D-056; replaces ⌊روزهای کارکرد ÷ ۱۵⌋):
                      کمتر از ۱۱ روز -> 0، ۱۱ تا ۲۵ روز -> 1، ۲۶ روز و بیشتر -> 2 (نیم‌روز = ۰٫۵؛ ۲۵٫۵ -> 1)
    T-047 (owner, D-056): a period may START in the «بعدازظهر» or END in the «صبح» of a date; that date then counts
    0.5 day in روزهای کارکرد (so in پایه, the allowance and the final settlement); پایه of a partial month =
    half_day_pay(روزهای کارکرد, روزانه).
    پاداش مرخصی     = max(0, سهم مرخصی − مرخصی استفاده‌شده) × روزانه
    کسر مرخصی       = max(0, مرخصی استفاده‌شده − سهم مرخصی) × روزانه      (T-042: no monthly leave cap)
    قابل پرداخت     = پایه + پاداش مرخصی − کسر مرخصی − غیبت × روزانه − Σ مساعده‌های ماه (by payment date)
                      + Σ پاداش + اضافه‌کاری − Σ جریمه   (T-057, owner D-068 / D-069: SalaryAdjustment of THIS salary
                      month; اضافه‌کاری = half_day_pay(۰٫۵ × تعداد نیم‌روزها, روزانه), only role «صندوقدار»)
    T-042 (owner, D-051): off / leave in half days (0.5); money of a half day = ⌊روزانه ÷ ۲⌋ per half (rounded
    down). Off never changes the pay (warning only above the allowance). No attendance row = a full month with no
    off / leave / absence (managers enter only exceptions) — never «ناقص» any more.
    پرداخت‌شده      = Σ «تسویه حقوق» whose SALARY MONTH is this month (chosen when saving; older ones without a
                      salary month count in the month of their date);  مانده = قابل پرداخت − پرداخت‌شده
    سررسید          = 10th of the next Jalali month; «سررسید گذشته» when unpaid after it
  - (Superseded 1405/09/25 (2026-12-16), T-042: no attendance row = full month, no leave/absence.) Off above allowance -> warning.
SALARY CYCLE (T-042, owner D-051): a month is SETTLED when a «تسویه حقوق کامل» is recorded for it or its remaining
is ≤ 0. A «مساعده» paid while LAST month is not settled is not an advance: it is saved as «تسویه حقوق» of last month;
a part above last month's remaining becomes a second record «مساعده» of this month (split, same source, same
staff_split token, counted once). See record_staff_payment.
  - «ترک کار» (final_settlement): final month by the rules above − all unsettled advances (negative balances of
    earlier months of the period + advances paid in months after the final month).
"""
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.branch.models import Expense
from apps.branch.services import (BusinessError, soft, can_edit_day, check_future_day, edit_window_message,
                                  future_allowed)
from apps.core import appsettings, audit, jalali, once
from apps.core.db import lock_location
from apps.core.deleted import hide_deleted
from apps.core.models import Location
from apps.core.money import format_amount
from apps.core.names import OWNER, named
from apps.core.suggest import normalize
from .models import (Attendance, AttendanceDay, Employee, EmploymentPeriod, Half, RoleChange, SalaryAdjustment,
                     SalaryRate, half_date_label)

# (Superseded 1405/09/26 (2026-12-17), T-048 / D-057: DAYS_FOR_DAILY = 30 — every month now uses its real length.)
GRACE_ONE = 11                # T-047 (owner, D-056): 11–25 worked days -> 1 off day and 1 leave day
GRACE_TWO = 26                # 26+ worked days -> 2 each; under 11 -> 0
DUE_DAY = 10                  # salary due on the 10th of the next Jalali month
ADVANCE_PREFIX = "مساعده"
SETTLEMENT_PREFIX = "تسویه حقوق"
FULL_PREFIX = "تسویه حقوق کامل"       # T-042: pays the whole remaining of its salary month and marks it settled
LOW_ADVANCE_DAYS = 5          # T-042: an advance leaving less than 5 days' pay of the month = warning (pilot)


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
    """Lists show only the last 4 characters (card, Sheba, national ID, foreign document number)."""
    value = value or ""
    return f"•••• {value[-4:]}" if len(value) > 4 else value


def clean_employee_data(data: dict, user=None) -> dict:
    """Normalises and validates the employee fields. Raises BusinessError listing what is wrong.
    T-049 (owner pilot relaxation, D-058; supersedes «ایرانی = every field required» of T-011 and «hire date and salary
    required» of T-011b): REQUIRED are only the name (نام + نام خانوادگی) and, for «ایرانی», the national ID (valid
    checksum); «اتباع»: only the name. Every other field may stay empty (soft «اطلاعات ناقص» badge); an ENTERED value
    must still have the right format. No hire date / salary = the pay math is skipped with a warning (month_salary)."""
    d = {k: (v.strip() if isinstance(v, str) else v) for k, v in data.items()}
    errors = {}
    nat = d.get("nationality") or Employee.Nationality.IRANIAN
    if nat not in Employee.Nationality.values:
        errors["nationality"] = "تابعیت را انتخاب کنید."
        nat = Employee.Nationality.IRANIAN
    d["nationality"] = nat
    foreign = nat == Employee.Nationality.FOREIGN
    for k, label, needed in (("first_name", "نام", True), ("last_name", "نام خانوادگی", True),
                             ("address", "نشانی", False), ("country", "کشور", False)):
        d[k] = " ".join((d.get(k) or "").split())
        if needed and not d[k]:
            errors[k] = f"{label} را بنویسید."
    if foreign:
        d["national_id"] = ""
        d["doc_type"] = d.get("doc_type") or ""
        if d["doc_type"] and d["doc_type"] not in Employee.DocType.values:
            errors["doc_type"] = "نوع مدرک معتبر نیست."
        d["doc_number"] = re.sub(r"\s+", "", jalali.to_ascii_digits(d.get("doc_number") or "")).upper()
        if d["doc_number"] and not re.fullmatch(r"[0-9A-Z\-/]{3,30}", d["doc_number"]):
            errors["doc_number"] = "شماره مدرک فقط عدد و حروف لاتین (۳ تا ۳۰ نویسه) باشد."
    else:
        d["doc_type"] = d["doc_number"] = d["country"] = ""
        d["national_id"] = digits(d.get("national_id"))
        if not valid_national_id(d["national_id"]):
            errors["national_id"] = "کد ملی باید ۱۰ رقم و معتبر باشد."
    for k, label in (("phone", "تلفن همراه"), ("relative_phone", "تلفن یکی از بستگان")):
        d[k] = digits(d.get(k))
        if d[k] and not re.fullmatch(r"0\d{10}", d[k]):
            errors[k] = f"{label} باید ۱۱ رقم و با ۰ شروع شود (مثل ۰۹۱۲۱۲۳۴۵۶۷ یا ۰۲۱۱۲۳۴۵۶۷۸)."
    d["card_number"] = digits(d.get("card_number"))
    if d["card_number"] and not re.fullmatch(r"\d{16}", d["card_number"]):
        errors["card_number"] = "شماره کارت باید ۱۶ رقم باشد."
    sheba = digits(d.get("sheba")).upper()
    if re.fullmatch(r"\d{24}", sheba):
        sheba = "IR" + sheba
    d["sheba"] = sheba
    if sheba and not re.fullmatch(r"IR\d{24}", sheba):
        errors["sheba"] = "شماره شبا باید IR و ۲۴ رقم باشد."
    hire = d.get("hire_date") or None
    d["hire_date"] = hire
    if hire and not future_allowed(user, hire):      # T-040 (D-050): future hire date = owner only
        errors["hire_date"] = f"تاریخ شروع به کار در آینده فقط برای {OWNER} مجاز است."
    d["hire_half"] = d.get("hire_half") or Half.AM          # T-047: «صبح» = whole first day
    if d["hire_half"] not in Half.values:
        errors["hire_half"] = "نیمه‌ی روز شروع را انتخاب کنید (صبح یا بعدازظهر)."
    d["role"] = " ".join(str(d.get("role") or "").split())[:60]     # T-058 (D-070): free text, optional
    # T-073 (D-092): optional information, never used in pay; empty = «ثبت نشده»
    for k, label, choices in (("marital_status", "وضعیت تأهل", Employee.MaritalStatus.values),
                              ("insurance", "بیمه", Employee.Insurance.values)):
        d[k] = d.get(k) or ""
        if d[k] and d[k] not in choices:
            errors[k] = f"{label} معتبر نیست."
    salary = d.get("monthly_salary")
    salary = None if salary in (None, "") else salary       # empty = not entered; 0 is still refused
    d["monthly_salary"] = salary
    if salary is not None and salary <= 0:
        errors["monthly_salary"] = "حقوق ماهانه باید بیشتر از صفر باشد (یا خالی بماند)."
    if errors:
        err = BusinessError(" ".join(errors.values()))
        err.fields = errors
        raise err
    return d


FIELDS = ("first_name", "last_name", "nationality", "national_id", "doc_type", "doc_number", "country", "address",
          "relative_phone", "phone", "card_number", "sheba", "hire_date", "hire_half", "monthly_salary",
          "marital_status", "insurance")                                                    # T-073 (D-092)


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


SALARY_LOCKED_MSG = named("حقوق ماهانه را فقط مالک می‌تواند تغییر دهد.")


def can_change_salary(user, employee=None) -> bool:
    """T-074 (owner, D-093) — THE ONE salary-edit rule, all branches + central: the owner always; anyone else (manager,
    partner, central manager) only enters the FIRST salary — while adding a NEW person, or once later when it was
    saved empty (D-058 «complete later» flow). Once a salary is stored it is locked for them (read only). Ends pilot
    relaxation A5."""
    return bool(getattr(user, "is_owner", False)) or employee is None or employee.monthly_salary is None


def check_salary_change(user, employee, new_salary):
    """Refuses (BusinessError) a salary different from the stored one when `user` may not change it."""
    if employee is not None and new_salary != employee.monthly_salary and not can_change_salary(user, employee):
        err = BusinessError(SALARY_LOCKED_MSG)
        err.fields = {"monthly_salary": str(SALARY_LOCKED_MSG)}
        raise err


# ------------------------------------------------------------------ T-106 (owner, D-124): salary history

SALARY_LABEL = "حقوق ماهانه"


def salary_rates(employee):
    """Every SalaryRate row of the person (one read; a page that prefetched «salary_rates» costs no query)."""
    cache = getattr(employee, "_prefetched_objects_cache", None) or {}
    if "salary_rates" in cache:
        return list(employee.salary_rates.all())
    return list(SalaryRate.objects.filter(employee_id=employee.pk))


def _rate_on(rates, first_day):
    """The row in force on `first_day` (the 1st of a month): the latest dated row on / before it, else «از ابتدا»."""
    best = start = None
    for r in rates:
        if r.from_month is None:
            start = r
        elif r.from_month <= first_day and (best is None or r.from_month > best.from_month):
            best = r
    return best or start


def salary_for(employee, jy, jm, rates=None):
    """T-106 (owner, D-124) — THE ONE reader of a person's monthly salary FOR A MONTH: the latest SalaryRate row with
    from_month ≤ the 1st of that Jalali month, otherwise the «از ابتدا» row, otherwise None (= «ثبت نشده»). Never falls
    back to Employee.monthly_salary. `rates` = salary_rates(employee), passed by a loop over many months."""
    row = _rate_on(salary_rates(employee) if rates is None else rates, month_bounds(jy, jm)[0])
    return row.amount if row is not None else None


def salary_month_start(today=None):
    """The 1st of the Jalali month in which a salary change made `today` (Asia/Tehran) counts."""
    return jalali.month_start(today or timezone.localdate())


def is_first_entry(rates) -> bool:
    """No salary was ever entered: no amount and no dated row (a dated NULL row = the salary was cleared, so the next
    entry counts from ITS month, not «از ابتدا»)."""
    return not any(r.amount is not None or r.from_month is not None for r in rates)


def salary_change_hint(employee=None, today=None):
    """The one line beside the salary field of the form (and after saving)."""
    if employee is None or is_first_entry(salary_rates(employee)):
        return "اولین حقوق از شروع کار حساب می‌شود."
    jy, jm = month_of(salary_month_start(today))
    return f"از ۱ {jalali.MONTHS[jm - 1]} حساب می‌شود؛ ماه‌های قبل تغییر نمی‌کند."


def _sync_salary_copy(employee):
    """Keeps Employee.monthly_salary = the amount of the LATEST history row (forms, lists, can_change_salary, snapshot).
    The only code that writes that column (guard test personnel/tests_t106.py). No pay calculation reads it."""
    rates = list(SalaryRate.objects.filter(employee_id=employee.pk))
    dated = [r for r in rates if r.from_month is not None]
    latest = max(dated, key=lambda r: r.from_month) if dated else next((r for r in rates if r.from_month is None), None)
    amount = latest.amount if latest is not None else None
    Employee.objects.filter(pk=employee.pk).update(monthly_salary=amount)
    employee.monthly_salary = amount
    cache = getattr(employee, "_prefetched_objects_cache", None)
    if cache:
        cache.pop("salary_rates", None)          # the page reads the new history at once
    return amount


@transaction.atomic
def set_salary(request, *, employee, amount, today=None):
    """T-106 (owner, D-124) — THE ONE writer of a normal salary entry / change (person form, ✎ editor, new person).
    Same transaction, the person's row locked, the month from timezone.localdate() (Asia/Tehran):
    - the FIRST salary ever entered (at hiring, or later when it was saved empty) = the «از ابتدا» row, so months that
      were «ناقص» get calculated;
    - every later change = the row of the CURRENT month, created or corrected in place (two changes in one month: the
      last one counts). The «از ابتدا» row is never changed here, not even in the hiring month;
    - clearing the salary = a NULL row from the current month on; earlier months stay calculated.
    The same amount as now = nothing is written. Who may change it = can_change_salary (D-093). Audited with the old
    amount, the new amount and the month it counts from. Returns the written row, or None."""
    locked = Employee.objects.select_for_update().get(pk=employee.pk)
    old = locked.monthly_salary
    if amount == old:
        return None
    if amount is not None and amount <= 0:
        raise BusinessError("حقوق ماهانه باید بیشتر از صفر باشد (یا خالی بماند).")
    check_salary_change(request.user, locked, amount)
    rates = list(SalaryRate.objects.filter(employee_id=locked.pk))
    first_entry = is_first_entry(rates)
    if first_entry and amount is None:
        first_entry = False      # finance-reviewer WARN: a stored copy without history is cleared from THIS month, audited
    key = None if first_entry else salary_month_start(today)
    row = next((r for r in rates if r.from_month == key), None)
    before = row.snapshot() if row is not None else None
    if row is None:
        row = SalaryRate(employee=locked, from_month=key, created_by=request.user)
    else:
        row.updated_by, row.updated_at = request.user, timezone.now()
    row.amount, row.source = amount, SalaryRate.Source.ENTRY
    row.save()
    _sync_salary_copy(employee)
    when = "از ابتدا" if key is None else f"از ۱ {month_label(*month_of(key))}"
    audit.log(request, "employee.salary", obj=row, location=locked.location, before=before,
              after={**row.snapshot(), "old_amount": old, "new_amount": amount},
              summary=f"حقوق ماهانه «{locked.full_name}»: {format_amount(old) if old is not None else 'ثبت نشده'} → "
                      f"{format_amount(amount) if amount is not None else 'ثبت نشده'} ریال، {when}")
    return row


@transaction.atomic
def correct_salary_history(request, *, employee, rows):
    """T-106 (owner, D-124) — the owner's CONFIRMED correction of earlier months («اصلاح حقوق ماه‌های قبل», one person):
    writes only the given history rows {from_month or None: amount or None} that differ from the stored ones (the page
    prefills a row of a NEWER normal salary change with its own amount, so it is not overwritten unless the owner types
    another amount). Owner only. Never deletes a row. Returns [(key, before, after)] actually changed."""
    if not getattr(request.user, "is_owner", False):
        raise BusinessError(named("اصلاح حقوق ماه‌های قبل فقط کار مالک است."))
    locked = Employee.objects.select_for_update().get(pk=employee.pk)
    current = {r.from_month: r for r in SalaryRate.objects.filter(employee_id=locked.pk)}
    month_now = salary_month_start()
    changed = []
    for key, amount in rows.items():
        if key is not None and (key != jalali.month_start(key) or key > month_now):
            raise BusinessError("ماه حقوق معتبر نیست (فقط اول یک ماه گذشته یا ماه جاری).")
        if amount is not None and amount <= 0:
            raise BusinessError("حقوق ماهانه باید بیشتر از صفر باشد (یا خالی بماند).")
        row = current.get(key)
        if row is not None and row.amount == amount:
            continue
        before = row.snapshot() if row is not None else None
        if row is None:
            row = SalaryRate(employee=locked, from_month=key, created_by=request.user)
        else:
            row.updated_by, row.updated_at = request.user, timezone.now()
        row.amount, row.source = amount, SalaryRate.Source.CORRECTION
        row.save()
        changed.append((key, before, row.snapshot()))
        audit.log(request, "employee.salary_correction", obj=row, location=locked.location, before=before,
                  after=row.snapshot(),
                  summary=f"اصلاح حقوق ماه‌های قبل «{locked.full_name}» {row.month_label}: "
                          f"{format_amount((before or {}).get('amount')) if (before or {}).get('amount') is not None else 'ثبت نشده'}"
                          f" → {format_amount(amount) if amount is not None else 'ثبت نشده'} ریال")
    if changed:
        _sync_salary_copy(employee)
    return changed


# ------------------------------------------------------------------ employee: create / edit / deactivate

@transaction.atomic
def create_employee(request, *, location, data):
    _check_write(request.user, location)
    d = clean_employee_data(data, request.user)
    _check_unique_name(location, d["first_name"], d["last_name"])
    e = Employee.objects.create(location=location, created_by=request.user,
                                **{k: d[k] for k in FIELDS if k != "monthly_salary"})
    if d["monthly_salary"] is not None:      # T-106 (D-124): the first salary = the «از ابتدا» row (THE ONE writer)
        set_salary(request, employee=e, amount=d["monthly_salary"])
    if e.hire_date:     # T-049: no hire date yet = no employment period yet (created when the date is entered)
        EmploymentPeriod.objects.create(employee=e, start_date=e.hire_date, start_half=e.hire_half, created_by=request.user)
    audit.log(request, "employee.create", obj=e, location=location, after=e.snapshot(),
              summary=f"ثبت کارمند «{e.full_name}»")
    if d["role"]:       # T-058 (D-070): the first role starts with the hire date (or today)
        set_role(request, employee=e, title=d["role"], from_date=e.hire_date or timezone.localdate())
    return e


@transaction.atomic
def update_employee(request, *, employee, data, role_from=None):
    _check_write(request.user, employee.location)
    d = clean_employee_data(data, request.user)
    check_salary_change(request.user, employee, d["monthly_salary"])     # T-074 (D-093): owner only after the first save
    if employee.is_active:
        _check_unique_name(employee.location, d["first_name"], d["last_name"], exclude=employee)
    first = employee.periods.order_by("start_date").first()
    if first is not None and not d["hire_date"]:
        err = BusinessError("تاریخ شروع به کار را نمی‌توان خالی کرد؛ این کارمند دوره‌ی کار ثبت‌شده دارد.")
        err.fields = {"hire_date": str(err)}
        raise err
    if first is not None and first.end_date and d["hire_date"] > first.end_date:
        err = BusinessError("تاریخ شروع به کار نمی‌تواند بعد از آخرین روز اولین دوره‌ی کار باشد.")
        err.fields = {"hire_date": str(err)}
        raise err
    before = employee.snapshot()
    for k in FIELDS:
        if k != "monthly_salary":            # T-106 (D-124): the salary only through set_salary (history row + copy)
            setattr(employee, k, d[k])
    employee.updated_by, employee.updated_at = request.user, timezone.now()
    employee.save(update_fields=[k for k in FIELDS if k != "monthly_salary"] + ["updated_by", "updated_at"])
    salary_row = set_salary(request, employee=employee, amount=d["monthly_salary"])
    employee.salary_note = (salary_change_hint(employee) if salary_row is not None and salary_row.from_month is not None
                            else ("حقوق از شروع کار حساب می‌شود." if salary_row is not None else ""))
    if first is None and employee.hire_date and employee.is_active:   # T-049: hire date entered later = first period
        EmploymentPeriod.objects.create(employee=employee, start_date=employee.hire_date,
                                        start_half=employee.hire_half, created_by=request.user)
    elif first is not None and (first.start_date, first.start_half) != (employee.hire_date, employee.hire_half):
        first.start_date, first.start_half = employee.hire_date, employee.hire_half   # correction of the first hire date
        first.save(update_fields=["start_date", "start_half"])
    audit.log(request, "employee.update", obj=employee, location=employee.location, before=before,
              after=employee.snapshot(), summary=f"ویرایش کارمند «{employee.full_name}»")
    if (before.get("first_name"), before.get("last_name")) != (employee.first_name, employee.last_name):
        from .documents import schedule_rename     # T-067 (D-087): documents folder follows the new name
        schedule_rename(employee, request)
    current = current_role(employee)
    if d["role"] and (current is None or normalize(current.title) != normalize(d["role"])
                      or (role_from and role_from != current.from_date)):
        set_role(request, employee=employee, title=d["role"], from_date=role_from or timezone.localdate())
    return employee


@transaction.atomic
def deactivate_employee(request, *, employee, day, reason):
    _check_write(request.user, employee.location)
    if not employee.is_active:
        raise BusinessError("این کارمند قبلاً غیرفعال شده است.")
    reason = (reason or "").strip()
    if not day or not reason:
        raise BusinessError("تاریخ و دلیل غیرفعال‌سازی را وارد کنید.")
    check_future_day(request.user, day)                                  # T-040 (D-050)
    if employee.hire_date and day < employee.hire_date:
        soft("تاریخ غیرفعال‌سازی نمی‌تواند پیش از تاریخ شروع به کار باشد.")
    period = current_period(employee)
    if period and day < period.start_date:
        soft("تاریخ غیرفعال‌سازی نمی‌تواند پیش از شروع دوره‌ی فعلی کار باشد.")
    before = employee.snapshot()
    _close(request, employee, period, day, EmploymentPeriod.EndKind.DEACTIVATE, reason, inactive_from=day)
    audit.log(request, "employee.deactivate", obj=employee, location=employee.location, before=before,
              after=employee.snapshot(), summary=f"غیرفعال‌سازی کارمند «{employee.full_name}». دلیل: {reason}")


# ------------------------------------------------------------------ T-058: job role (free text, dated history)

CASHIER_ROLE = "صندوقدار"


def _role_key(title) -> str:
    """Normalized role text for matching: Arabic ي / ك → Persian, digits, ZWNJ and every space removed
    («صندوق‌دار» = «صندوق دار» = «صندوقدار»)."""
    return normalize(title).replace(" ", "")


def is_cashier_title(title) -> bool:
    """T-058 (owner, D-070): the role is «صندوقدار» (normalized match)."""
    return bool(title) and _role_key(title) == _role_key(CASHIER_ROLE)


def role_history(employee):
    """All role rows, oldest first (each = role from that date until the next row)."""
    return list(employee.role_changes.order_by("from_date", "pk"))


def role_on(employee, day):
    """T-058 — THE ONE answer to «what was this person's role on `day`»: the latest row with from_date ≤ day."""
    return employee.role_changes.filter(from_date__lte=day).order_by("-from_date", "-pk").first()


# T-074 (owner, D-093; replaces the half-day overtime of D-069 for the cashier): a «صندوقدار» works ONE shift (morning
# or evening), so ONE shift of اضافه‌کاری, مرخصی, آف or غیبت = ONE FULL day's pay (never half). Only for dates from
# 1405/10/01 (2026-12-22) on — earlier records (and settled months) keep the old count unchanged (owner's choice).
# Other staff are unchanged.
CASHIER_FULL_DAY_FROM = date(2026, 12, 22)         # 1405/10/01


def cashier_full_day(employee, day, roles=None) -> bool:
    """T-074 — THE ONE «one shift = one full day» test: `day` is on / after CASHIER_FULL_DAY_FROM and the person's role
    ON THAT DATE (role_on, D-070) is «صندوقدار». `roles` = role_history(employee), passed to avoid repeated reads."""
    if day < CASHIER_FULL_DAY_FROM:
        return False
    roles = role_history(employee) if roles is None else roles
    on = None
    for r in roles:                                 # oldest first: the last row starting on / before `day` wins
        if r.from_date <= day:
            on = r
    return on is not None and is_cashier_title(on.title)


def overtime_halves_of(x) -> int:
    """T-074: half-day units of ONE overtime row — 2 (a full day) when cashier_full_day (from CASHIER_FULL_DAY_FROM, role
    «صندوقدار» on that date), else 1 (half a day, D-069)."""
    return 2 if cashier_full_day(x.employee, x.day) else 1


def current_role(employee):
    """The role today; when every row starts in the future, the earliest one (just entered ahead)."""
    return role_on(employee, timezone.localdate()) or employee.role_changes.order_by("from_date", "pk").first()


def was_ever_cashier(employee) -> bool:
    return any(is_cashier_title(r.title) for r in employee.role_changes.all())


@transaction.atomic
def set_role(request, *, employee, title, from_date):
    """T-058 (owner, D-070): the manager (or the owner; central manager for central staff) sets the person's role from
    `from_date`, at any time while employed. A row on the same date is corrected (audited), else a new history row.
    Future date = owner only (D-050). Never deleted."""
    _check_write(request.user, employee.location)
    if not employee.is_active:
        raise BusinessError("نقش شغلی فقط برای کارمندی که در حال کار است تغییر می‌کند.")
    title = " ".join(str(title or "").split())[:60]
    if not title:
        raise BusinessError("نقش شغلی را بنویسید.")
    if not from_date:
        raise BusinessError("تاریخ شروع نقش را انتخاب کنید.")
    check_future_day(request.user, from_date)
    if employee.hire_date and from_date < employee.hire_date:
        soft("تاریخ شروع نقش پیش از تاریخ شروع به کار است.")
    row = employee.role_changes.filter(from_date=from_date).first()
    before = row.snapshot() if row is not None else None
    if row is None:
        row = RoleChange(employee=employee, from_date=from_date, created_by=request.user)
    elif row.title == title:
        return row
    else:
        row.updated_by, row.updated_at = request.user, timezone.now()
    row.title = title
    row.save()
    audit.log(request, "employee.role", obj=row, location=employee.location, before=before, after=row.snapshot(),
              summary=f"نقش شغلی «{title}» از {jalali.format_date(from_date)} — {employee.full_name}")
    return row


# ------------------------------------------------------------------ expenses: suggestions and link

def payee_employees(location):
    """T-049 (owner, D-058) — THE ONE rule for whom a branch may pay: its own employees, plus the central kitchen's
    employees when the branch is configured with Location.pays_central_staff (فاطمی). Never another branch's staff."""
    q = Q(location=location)
    if getattr(location, "pays_central_staff", False):
        q |= Q(location__kind=Location.Kind.KITCHEN, location__is_active=True)
    return Employee.objects.filter(q).select_related("location")


def can_pay(location, employee) -> bool:
    """T-049: `location` may record a staff payment for `employee` (same rule as payee_employees)."""
    return employee.location_id == location.pk or (getattr(location, "pays_central_staff", False)
                                                   and employee.is_central and employee.location.is_active)


def check_central_staff_link(expense):
    """T-049 (finance-reviewer BLOCKER fix) — double-use guard, KEPT blocking (also in the pilot, also for the owner):
    an expense linked to a CENTRAL employee already lowers the branch's debt to central, so it may not also be the
    source of a live central payment or a central-supplier settlement (barat). Called by link_expense and by the owner
    / manager ✎ editor after an Expense edit."""
    if expense.pk is None or expense.employee_id is None or not expense.employee.is_central:
        return
    from apps.central.models import CentralPayment          # local imports: central / parties import branch
    from apps.parties.models import Barat
    if (CentralPayment.objects.filter(expense_id=expense.pk, is_void=False).exists()
            or Barat.objects.filter(expense_id=expense.pk, is_void=False).exists()):
        raise BusinessError("این هزینه قبلاً به‌عنوان پرداخت به مرکزی / تأمین‌کننده‌ی مرکزی استفاده شده است؛ "
                            "نمی‌تواند پرداخت به پرسنل مرکزی هم باشد (دو بار از بدهی کم می‌شد). یک پرداخت جدا ثبت کنید.")


def expense_suggestions(location) -> list[str]:
    """«مساعده {نام}» and «تسویه حقوق {نام}» for every ACTIVE employee THIS branch may pay (never another branch);
    T-049: central staff as «… {نام} (مرکزی)»."""
    if location is None:
        return []
    out = []
    for e in payee_employees(location).filter(is_active=True):
        n = e.payee_label
        out += [f"{ADVANCE_PREFIX} {n}", f"{SETTLEMENT_PREFIX} {n}", f"{FULL_PREFIX} {n}"]
    return out


def match_expense(location, description, current=None):
    """(employee, kind) when the description is exactly «مساعده {نام}» / «تسویه حقوق {نام}» of an employee this branch
    may pay (Persian-normalised; T-049: a central employee is named «{نام} (مرکزی)»), else (None, ""). New links:
    active employees only; an expense already linked keeps its (possibly deactivated) employee while its description
    still names them."""
    text = normalize(description)
    for prefix, kind in ((FULL_PREFIX, Expense.EmployeeKind.SETTLEMENT), (ADVANCE_PREFIX, Expense.EmployeeKind.ADVANCE),
                         (SETTLEMENT_PREFIX, Expense.EmployeeKind.SETTLEMENT)):
        p = normalize(prefix) + " "
        if not text.startswith(p):
            continue
        name = text[len(p):]
        if current is not None and normalize(current.payee_label) == name and can_pay(location, current):
            return current, kind
        for e in payee_employees(location).filter(is_active=True):
            if normalize(e.payee_label) == name:
                return e, kind
    return None, ""


def default_salary_month(day):
    """«تسویه حقوق» belongs by default to the PREVIOUS Jalali month of its date (T-011a)."""
    return shift_month(*month_of(day), -1)


def is_full_description(description) -> bool:
    """T-042: «تسویه حقوق کامل {نام}»."""
    return normalize(description).startswith(normalize(FULL_PREFIX) + " ")


def link_expense(expense, salary_month=None, divert=False, stored=None):
    """Sets expense.employee / employee_kind from its description (called before save on create and edit) and, for a
    «تسویه حقوق», its salary month (the chosen one, default = previous month; never after the payment's month).
    T-042: salary_full from «تسویه حقوق کامل {نام}». divert=True (a NEW expense typed on the expense form): a
    «مساعده» while last month is not settled is saved as «تسویه حقوق» of last month (one record here — a part above
    last month's remaining is only warned; the «پرسنل» forms split it, record_staff_payment).
    T-101 (owner, D-119): `stored` = the expense as saved before this edit. A saved link holds by the employee id: while
    the description is unchanged (e.g. only the amount / note / date changed, or the person's name was corrected since)
    the person and the kind stay; they change only when the user really writes another person or another kind."""
    if (stored is not None and stored.employee_id and stored.employee_kind == expense.employee_kind
            and normalize(stored.description) == normalize(expense.description)):
        expense.employee, expense.employee_kind = stored.employee, stored.employee_kind
    else:
        expense.employee, expense.employee_kind = match_expense(expense.location, expense.description,
                                                                current=expense.employee)
    check_central_staff_link(expense)                       # T-049: never twice off the debt to central
    expense.salary_full = (expense.employee_kind == Expense.EmployeeKind.SETTLEMENT
                           and is_full_description(expense.description))
    if divert and expense.employee_kind == Expense.EmployeeKind.ADVANCE and expense.employee.is_active:
        op = open_previous_month(expense.employee, expense.expense_date)
        if op is not None:
            (py, pm), rem = op
            expense.description = f"{SETTLEMENT_PREFIX} {expense.employee.payee_label}"
            expense.employee_kind, salary_month = Expense.EmployeeKind.SETTLEMENT, (py, pm)
            _info(f"حقوق {month_label(py, pm)} «{expense.employee.full_name}» هنوز تسویه نشده است؛ این پرداخت مساعده "
                  f"حساب نشد و به‌عنوان «تسویه حقوق» {month_label(py, pm)} ثبت شد.")
            if expense.amount > rem:
                from apps.core import pilot
                pilot.warn(f"مبلغ {format_amount(expense.amount - rem)} ریال بیشتر از مانده‌ی حقوق {month_label(py, pm)} "
                           "است. برای جدا شدن خودکار مازاد به «مساعده»ی این ماه، از فرم «پرسنل» ثبت کنید.")
    if expense.employee_kind == Expense.EmployeeKind.SETTLEMENT:
        jy, jm = salary_month or default_salary_month(expense.expense_date)
        left = departed_period(expense.employee) if expense.employee is not None else None
        if left is not None and expense.expense_date > left.end_date:   # T-039 (D-049): paid after leaving = final month
            jy, jm = month_of(left.end_date)
        if (jy, jm) > month_of(expense.expense_date):
            soft("ماه حقوق نمی‌تواند بعد از ماه پرداخت باشد.")
        expense.salary_jyear, expense.salary_jmonth = jy, jm
    else:
        expense.salary_jyear = expense.salary_jmonth = None
    _full_after_edit(expense, stored, say=divert)           # T-107a: a LOWERED full settlement is not full any more
    return expense


def remaining_before(expense, stored=None):
    """T-107a (D-126): what was left of the salary month (or of the final settlement) of `expense` BEFORE this payment:
    today's remaining + this payment itself when it is a live saved settlement of that same month. None = «ناقص»."""
    e, month = expense.employee, (expense.salary_jyear, expense.salary_jmonth)
    left = departed_period(e)
    rem = (final_settlement(e, left).remaining if left is not None and month == month_of(left.end_date)
           else month_salary(e, *month).remaining)
    old = stored if stored is not None else expense
    if rem is not None and old.pk and not old.is_void and old.employee_id == e.pk \
            and old.employee_kind == Expense.EmployeeKind.SETTLEMENT and (old.salary_jyear, old.salary_jmonth) == month:
        rem += old.amount
    return rem


def _full_after_edit(expense, stored, say=False):
    """T-107a (owner, D-126) — THE ONE rule for the amount of a «تسویه حقوق کامل» changed after saving, on every edit
    path (link_expense): equal to the month's remaining before this payment = stays full; lower = an ordinary «تسویه
    حقوق», the month is open again with the rest; higher = one record, stays full (overpay warning as before). The
    amount, person and salary month not changed (only source / date / note) = nothing changes here: a month that became
    «not full» because the salary, a bonus or leave changed later keeps its rule (D-051 / D-092). A payment typed as
    «تسویه حقوق کامل {نام}» on the expense form — new, or an ordinary expense edited INTO one — follows the same rule; when
    its remaining is not known («ناقص») it is an ordinary «تسویه حقوق». say=True (typed new): tell the user."""
    if not expense.salary_full:
        return
    was_full = stored is not None and stored.salary_full
    if was_full and (stored.amount, stored.employee_id, stored.salary_jyear, stored.salary_jmonth) == (
            expense.amount, expense.employee_id, expense.salary_jyear, expense.salary_jmonth):
        return
    before = remaining_before(expense, stored)
    if before is None and was_full:
        before = stored.amount
    if before is None or expense.amount < before:
        expense.salary_full = False
        expense.description = f"{SETTLEMENT_PREFIX} {expense.employee.payee_label}"
        if say:
            _info("مانده‌ی این ماه حساب نشد (مشخصات کارمند ناقص است)؛ «تسویه حقوق» معمولی ثبت شد." if before is None else
                  f"کمتر از کل مانده بود: «تسویه حقوق» معمولی ثبت شد و {format_amount(before - expense.amount)} ریال باقی است.")
    elif say and expense.amount > before:
        from apps.core import pilot
        pilot.warn(f"مبلغ {format_amount(expense.amount - before)} ریال بیشتر از مانده‌ی حقوق «{expense.employee.full_name}» است.")


def check_salary_month(location, description, day, salary_month, current=None):
    """Form check before saving: a «تسویه حقوق» salary month may not be after the payment's month."""
    _, kind = match_expense(location, description, current=current)
    if kind == Expense.EmployeeKind.SETTLEMENT and salary_month and salary_month > month_of(day):
        soft("ماه حقوق نمی‌تواند بعد از ماه پرداخت باشد.")


def salary_month_choices(day, n=13, closed_only=False):
    """[(value "YYYY/MM", label)] from the month of `day` back n−1 months, newest first. T-042: closed_only = start at
    the previous month (a «تسویه حقوق» is for a CLOSED month)."""
    out, (jy, jm) = [], month_of(day)
    for k in range(1 if closed_only else 0, n):
        y, m = shift_month(jy, jm, -k)
        out.append((f"{y}/{m:02d}", month_label(y, m)))
    return out


def parse_month(value):
    try:
        y, m = (int(x) for x in jalali.to_ascii_digits(value or "").split("/")[:2])
    except ValueError:
        return None
    return (y, m) if 1 <= m <= 12 else None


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
        return user.is_owner and user.can_write_location(location)     # T-040 (D-050): future = owner only
    return can_edit_day(user, location, min(end, today))


# ------------------------------------------------------------------ attendance

@transaction.atomic
def save_attendance(request, *, employee, jy, jm, off_days, leave_days, absence_days, note=""):
    if not can_edit_month(request.user, employee.location, jy, jm):
        raise BusinessError(edit_window_message())
    start, end = month_bounds(jy, jm)
    if worked_days(employee, jy, jm) == 0:
        soft("کارمند در این ماه در دوره‌ی کار نبوده است.")
    vals = (off_days, leave_days, absence_days)
    if any(v is None or v < 0 for v in vals):
        raise BusinessError("تعداد روزها را وارد کنید (صفر یا بیشتر).")
    off_days, leave_days = Decimal(off_days), Decimal(leave_days)
    if (off_days * 2) % 1 or (leave_days * 2) % 1:          # T-042: half days only (0.5 steps)
        raise BusinessError("آف و مرخصی را با گام نیم‌روز وارد کنید (مثل ۱ یا ۱٫۵).")
    if sum(vals) > (end - start).days + 1:
        soft("جمع روزهای off، مرخصی و غیبت از تعداد روزهای ماه بیشتر است.")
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


# ------------------------------------------------------------------ T-051: off / leave per DATE

class OffRuleError(BusinessError):
    """T-051 (owner, D-061): the off rules are broken. Managers: refused. The owner: refused unless the explicit
    confirm («تأیید مالک») is sent — then saved with rule_override and logged."""

    def __init__(self, reasons):
        self.reasons = reasons
        super().__init__(" ".join(reasons))


def month_days_rows(employee, jy, jm):
    """Live off / leave DATE rows of the month (T-051), oldest first."""
    start, end = month_bounds(jy, jm)
    rows = list(AttendanceDay.objects.filter(employee=employee, is_void=False, day__gte=start, day__lte=end)
                .order_by("day", "pk"))
    roles = role_history(employee) if rows else []
    for r in rows:                     # T-074 (D-093): a cashier's shift = one full day (also an older «نیم‌روز» row)
        r.full_shift = cashier_full_day(employee, r.day, roles)
        r.counted = Decimal(1) if r.full_shift else r.amount
        r.half_shown = r.is_half and not r.full_shift
    return rows


def _counted(r):
    """Days one date row counts in the pay math (T-074: month_days_rows sets it; else the stored 1 / 0.5)."""
    return getattr(r, "counted", r.amount)


def month_off_leave(employee, jy, jm, rows=None):
    """T-051 (owner, D-061) — THE ONE derivation of a month's off / leave used by the pay math: Σ of the month's date
    rows (1 or 0.5 each). Returns (off, leave, rows); rows == [] = no dates entered (then the older monthly counts of
    Attendance apply unchanged)."""
    rows = month_days_rows(employee, jy, jm) if rows is None else rows
    off = sum((_counted(r) for r in rows if r.kind == AttendanceDay.Kind.OFF), Decimal(0))
    leave = sum((_counted(r) for r in rows if r.kind == AttendanceDay.Kind.LEAVE), Decimal(0))
    return off, leave, rows


def month_absence(rows):
    """T-052 (owner, D-062) — THE ONE derivation of a month's unexcused absence from its date rows: (days, has_dates).
    Separate from off / leave: a month with no absence DATES keeps its older Attendance.absence_days unchanged."""
    ab = [r for r in rows if r.kind == AttendanceDay.Kind.ABSENCE]
    return sum((_counted(r) for r in ab), Decimal(0)), bool(ab)


def has_off_leave_dates(rows):
    """T-051 rule: off / leave come from the dates when the month has at least one off or leave date row."""
    return any(r.kind in (AttendanceDay.Kind.OFF, AttendanceDay.Kind.LEAVE) for r in rows)


def off_rule_conflicts(employee, day, kind, exclude=None):
    """T-051 (owner, D-061) — THE ONE off rule: two off days are never consecutive, and an off day is never next to
    (the day before / after) a leave day. Half days count as days here. Returns Persian reasons ([] = allowed)."""
    near = AttendanceDay.objects.filter(employee=employee, is_void=False,
                                        day__in=[day - timedelta(days=1), day + timedelta(days=1)])
    if exclude is not None and exclude.pk:
        near = near.exclude(pk=exclude.pk)
    out = []
    for n in near.order_by("day"):
        side = "روز قبل" if n.day < day else "روز بعد"
        when = f"{side} ({jalali.format_date(n.day)})"
        if kind == AttendanceDay.Kind.OFF and n.kind == AttendanceDay.Kind.OFF:
            out.append(f"{when} آف ثبت شده است؛ دو روز آف نباید پشت سر هم باشد.")
        elif {kind, n.kind} == {AttendanceDay.Kind.OFF, AttendanceDay.Kind.LEAVE}:      # absence: no off rule (D-062)
            out.append(f"{when} {n.get_kind_display()} ثبت شده است؛ روز آف نباید کنار روز مرخصی باشد.")
    return out


def _check_day_edit(user, employee, day):
    _check_write(user, employee.location)
    check_future_day(user, day)                                           # T-040 (D-050)
    if not can_edit_day(user, employee.location, day):                    # THE ONE edit-window rule
        raise BusinessError(edit_window_message())


@transaction.atomic
def save_attendance_day(request, *, employee, day, kind, is_half=False, note="", override=False, row=None):
    """T-051 (owner, D-061): create (row=None) or edit one off / leave date. One live row per date. Off rule broken
    -> OffRuleError (managers always; the owner unless override=True, which is stored and audited)."""
    if not day:
        raise BusinessError("تاریخ را انتخاب کنید.")
    if kind not in AttendanceDay.Kind.values:
        raise BusinessError("نوع را انتخاب کنید (آف، مرخصی یا غیبت).")
    _check_day_edit(request.user, employee, day)
    if row is not None and row.day != day:
        _check_day_edit(request.user, employee, row.day)                  # moving an old row needs its date too
    if not _in_period(employee, day):
        soft("این تاریخ در دوره‌ی کار این کارمند نیست.")
    dup = AttendanceDay.objects.filter(employee=employee, day=day, is_void=False)
    if row is not None:
        dup = dup.exclude(pk=row.pk)
    if dup.exists():
        raise BusinessError(f"برای {jalali.format_date(day)} قبلاً {dup.first().get_kind_display()} ثبت شده است؛ "
                            "همان ردیف را ویرایش کنید.")
    reasons = off_rule_conflicts(employee, day, kind, exclude=row)
    if reasons and not (override and request.user.is_owner):
        raise OffRuleError(reasons)
    if is_half and cashier_full_day(employee, day):     # T-074 (D-093): a cashier's shift is never half a day
        is_half = False
    before = row.snapshot() if row is not None else None
    if row is None:
        row = AttendanceDay(employee=employee, created_by=request.user)
    else:
        row.updated_by, row.updated_at = request.user, timezone.now()
    row.day, row.kind, row.is_half, row.note = day, kind, bool(is_half), (note or "").strip()[:300]
    row.rule_override = bool(reasons)
    try:
        with transaction.atomic():                    # finance-reviewer WARN: two saves of one date at the same moment
            row.save()
    except IntegrityError:
        raise BusinessError(f"برای {jalali.format_date(day)} قبلاً ردیفی ثبت شده است؛ همان ردیف را ویرایش کنید.")
    label = f"{row.get_kind_display()}{' (نیم‌روز)' if row.is_half else ''} {jalali.format_date(day)} — {employee.full_name}"
    audit.log(request, "attendance_day.update" if before else "attendance_day.create", obj=row,
              location=employee.location, before=before, after=row.snapshot(),
              summary=label + (f" — تأیید مالک برخلاف قاعده: {' '.join(reasons)}" if reasons else ""))
    return row


@transaction.atomic
def void_attendance_day(request, *, row):
    """T-051: «حذف» an off / leave date = void (kept, audited; never deleted)."""
    if row.is_void:
        raise BusinessError("این ردیف قبلاً حذف شده است.")
    _check_day_edit(request.user, row.employee, row.day)
    before = row.snapshot()
    row.is_void, row.voided_by, row.voided_at = True, request.user, timezone.now()
    row.save(update_fields=["is_void", "voided_by", "voided_at"])
    audit.log(request, "attendance_day.void", obj=row, location=row.employee.location, before=before,
              after=row.snapshot(), summary=f"حذف {row.get_kind_display()} {jalali.format_date(row.day)} — "
                                            f"{row.employee.full_name}")


def _in_period(employee, day):
    return any(p.start_date <= day and (p.end_date is None or day <= p.end_date) for p in employee.periods.all())


# ------------------------------------------------------------------ employment periods: ترک کار / reactivation

def current_period(employee):
    return employee.periods.filter(end_date__isnull=True).order_by("-start_date").first()


def _close(request, employee, period, last_day, kind, reason, inactive_from, last_half=Half.PM):
    if period is not None:
        period.end_date, period.end_kind, period.end_reason = last_day, kind, (reason or "").strip()[:300]
        period.end_half = last_half
        period.ended_by, period.ended_at = request.user, timezone.now()
        period.save()
    employee.is_active, employee.deactivated_on = False, inactive_from
    employee.deactivation_reason, employee.deactivated_by = (reason or "").strip()[:300], request.user
    employee.save(update_fields=["is_active", "deactivated_on", "deactivation_reason", "deactivated_by"])


@transaction.atomic
def resign_employee(request, *, employee, last_day, reason="", last_half=Half.PM):
    """«ترک کار»: the last working day ends the current period; the employee is inactive from the NEXT day.
    T-047: last_half «صبح» = left after the first half of that day (it counts 0.5 day); «بعدازظهر» = whole day.
    The final settlement is computed (final_settlement), never posted."""
    _check_write(request.user, employee.location)
    period = current_period(employee)
    if employee.is_active and period is None:            # T-049: saved without a hire date
        raise BusinessError("ابتدا «تاریخ شروع به کار» را در ویرایش مشخصات ثبت کنید؛ بدون آن ترک کار ثبت نمی‌شود.")
    if not employee.is_active or period is None:
        raise BusinessError("این کارمند فعال نیست.")
    if not last_day:
        raise BusinessError("آخرین روز کار را انتخاب کنید.")
    check_future_day(request.user, last_day)                             # T-040 (D-050)
    if last_half not in Half.values:
        raise BusinessError("نیمه‌ی روز آخر را انتخاب کنید (صبح یا بعدازظهر).")
    if last_day < period.start_date:
        soft("آخرین روز کار نمی‌تواند پیش از شروع دوره‌ی فعلی کار باشد.")
    elif last_day == period.start_date and period.start_half == Half.PM and last_half == Half.AM:
        soft("کسی که بعدازظهر شروع کرده نمی‌تواند صبح همان روز ترک کار کند.")
    before = employee.snapshot()
    _close(request, employee, period, last_day, EmploymentPeriod.EndKind.RESIGN, reason,
           inactive_from=last_day + timedelta(days=1), last_half=last_half)
    fs = final_settlement(employee, period)
    audit.log(request, "employee.resign", obj=employee, location=employee.location, before=before,
              after={**employee.snapshot(), "period": period.snapshot(), "final_payable": fs.total},
              summary=f"ترک کار «{employee.full_name}» — آخرین روز {half_date_label(last_day, last_half)}"
                      + (f"؛ قابل پرداخت نهایی {format_amount(fs.total)} ریال" if fs.total is not None else "؛ تسویه نهایی ناقص")
                      + (f". دلیل: {reason}" if reason else ""))
    return fs


@transaction.atomic
def reactivate_employee(request, *, employee, start_date, reason="", start_half=Half.AM):
    """A NEW employment period from `start_date`; earlier periods and their history stay unchanged.
    T-047: start_half «بعدازظهر» = the first day counts 0.5 day (may be the same date the last period ended «صبح»)."""
    _check_write(request.user, employee.location)
    if employee.is_active:
        raise BusinessError("این کارمند فعال است.")
    if not start_date:
        raise BusinessError("تاریخ شروع دوباره را انتخاب کنید.")
    check_future_day(request.user, start_date)                           # T-040 (D-050)
    if start_half not in Half.values:
        raise BusinessError("نیمه‌ی روز شروع را انتخاب کنید (صبح یا بعدازظهر).")
    last = employee.periods.order_by("-start_date").first()
    same_day_ok = (last is not None and last.end_date == start_date and last.end_half == Half.AM
                   and start_half == Half.PM)            # left in the morning, back in the afternoon
    if last is not None and (last.end_date is None or start_date <= last.end_date) and not same_day_ok:
        soft("تاریخ شروع دوباره باید بعد از آخرین روز دوره‌ی قبلی باشد.")
    _check_unique_name(employee.location, employee.first_name, employee.last_name, exclude=employee)
    before = employee.snapshot()
    p = EmploymentPeriod.objects.create(employee=employee, start_date=start_date, start_half=start_half,
                                        created_by=request.user)
    employee.is_active, employee.deactivated_on, employee.deactivation_reason, employee.deactivated_by = True, None, "", None
    employee.save(update_fields=["is_active", "deactivated_on", "deactivation_reason", "deactivated_by"])
    audit.log(request, "employee.reactivate", obj=employee, location=employee.location, before=before,
              after={**employee.snapshot(), "period": p.snapshot()},
              summary=f"شروع دوباره‌ی کار «{employee.full_name}» از {half_date_label(start_date, start_half)}"
                      + (f". {reason}" if reason else ""))
    return p


# ------------------------------------------------------------------ T-039: «مساعده» / «تسویه حقوق» from either side

STAFF_KINDS = {"advance": (ADVANCE_PREFIX, Expense.EmployeeKind.ADVANCE),
               "settlement": (SETTLEMENT_PREFIX, Expense.EmployeeKind.SETTLEMENT),
               "settlement_full": (FULL_PREFIX, Expense.EmployeeKind.SETTLEMENT)}     # T-042
STAFF_KIND_CHOICES = (("advance", "مساعده"), ("settlement", "تسویه حقوق"), ("settlement_full", "تسویه حقوق کامل"))
STAFF_CATEGORY = "پرسنل"


def _info(message):
    """A plain information line on the next page of the current request (no-op outside a request)."""
    from apps.core import pilot
    request = pilot.current_request()
    if request is not None and hasattr(request, "_messages"):
        from django.contrib import messages
        messages.info(request, message)


def departed_period(employee):
    """The period ended by «ترک کار» when the employee has left (inactive, last period = resign), else None."""
    if employee.is_active:
        return None
    last = employee.periods.order_by("-start_date").first()
    return last if last is not None and last.end_kind == EmploymentPeriod.EndKind.RESIGN else None


class Status:
    """T-050 (owner, D-060): the status a person is SHOWN with. «ترک کار» does not make a person «غیرفعال» any more:
    they are «ترک کار — تسویه‌نشده» until the final settlement is complete, and only then «غیرفعال». Internally
    `Employee.is_active` still means «currently working» (pay rules, suggestions); this status is computed, never stored,
    so voiding a settlement payment brings the person back to «تسویه‌نشده» by itself."""
    ACTIVE = "active"
    LEFT_UNSETTLED = "left_unsettled"
    INACTIVE = "inactive"
    LABELS = {ACTIVE: "فعال", LEFT_UNSETTLED: "ترک کار — تسویه‌نشده", INACTIVE: "غیرفعال"}


def final_settled(fs) -> bool:
    """T-050 (D-060), the same test as a settled month (D-051): «تسویه حقوق کامل» recorded for the final month, or the
    final remaining ≤ 0. Remaining unknown («ناقص», e.g. missing attendance / salary) = NOT settled (never zero)."""
    # T-073 (D-092): a bonus approved after the «تسویه حقوق کامل» and not yet paid re-opens it
    return (fs.final.full_paid and not fs.final.bonus_unpaid) or (fs.remaining is not None and fs.remaining <= 0)


def employment_status(employee):
    """T-050 (owner, D-060) — THE ONE rule for a person's shown status. Returns (status, final settlement or None):
    working -> ACTIVE; left by «ترک کار» -> LEFT_UNSETTLED until final_settled, then INACTIVE; deactivated as a
    mistake («غیرفعال‌سازی (اصلاح اشتباه)») -> INACTIVE."""
    if employee.is_active:
        return Status.ACTIVE, None
    period = departed_period(employee)
    if period is None:
        return Status.INACTIVE, None
    fs = final_settlement(employee, period)
    return (Status.INACTIVE if final_settled(fs) else Status.LEFT_UNSETTLED), fs


def all_payments(employee):
    """T-050 (owner): EVERY «مساعده» / «تسویه حقوق» linked to the person — all months, all periods, while working and
    after leaving — newest first; voided rows are included (shown struck through, not counted). Display only."""
    return list(hide_deleted(Expense.objects.filter(employee=employee, employee_kind__in=[    # T-090: owner deletes
                Expense.EmployeeKind.ADVANCE, Expense.EmployeeKind.SETTLEMENT]))
                .select_related("payment_source", "location")
                .order_by("-expense_date", "-expense_time", "-pk"))


def staff_payment_title(expense) -> str:
    """T-053 (owner) — THE ONE label of a staff payment on the cards' entry list: «{نام} — {نوع} — ماه حقوق {ماه}».
    Type: «مساعده» (salary month = its payment month), «تسویه حقوق», «تسویه حقوق کامل», or «تسویه‌ی نهایی (ترک کار)»
    when the person has left and the payment is for the final month. "" when the expense is not a staff payment."""
    if expense.employee_id is None or expense.employee_kind not in (Expense.EmployeeKind.ADVANCE,
                                                                    Expense.EmployeeKind.SETTLEMENT):
        return ""
    e = expense.employee
    if expense.employee_kind == Expense.EmployeeKind.ADVANCE:
        kind, month = "مساعده", month_of(expense.expense_date)
    else:
        month = ((expense.salary_jyear, expense.salary_jmonth) if expense.salary_jyear
                 else month_of(expense.expense_date))
        left = departed_period(e)
        if left is not None and month == month_of(left.end_date):
            kind = "تسویه‌ی نهایی (ترک کار)"
        else:
            kind = "تسویه حقوق کامل" if expense.salary_full else "تسویه حقوق"
    return f"{e.payee_label} — {kind} — ماه حقوق {month_label(*month)}"


def staff_payment_people(location):
    """[(employee, departed_period or None)] who can get a payment: every active employee THIS branch may pay
    (payee_employees — T-049: central staff too when configured; branch staff first), and (owner D-049) one who left
    by «ترک کار» — for «تسویه حقوق» only."""
    def order(qs):
        return sorted(qs, key=lambda e: (e.is_central, e.first_name, e.last_name, e.pk))
    people = payee_employees(location)
    out = [(e, None) for e in order(people.filter(is_active=True))]
    for e in order(people.filter(is_active=False)):
        p = departed_period(e)
        if p is not None:
            out.append((e, p))
    return out


def open_previous_month(employee, day):
    """T-042 (owner, D-051): ((jy, jm), remaining) of the month BEFORE `day`'s month when the employee worked in it and
    it is NOT settled (no «تسویه حقوق کامل» and remaining > 0); else None."""
    pm = shift_month(*month_of(day), -1)
    r = month_salary(employee, *pm)
    if r.out_of_period or r.settled or r.remaining is None or r.remaining <= 0:
        return None
    return pm, r.remaining


@dataclass
class FullQuote:
    """T-107a (D-126): the amount of a «تسویه حقوق کامل» and how it is made up (`parts`: [(label, signed rial)], their
    sum = amount). The SAME object is shown in the form and used when saving."""
    amount: int
    month: tuple
    parts: list

    @property
    def text(self):
        return "، ".join(f"{label} {'−' if v < 0 else ('+' if i else '')}{format_amount(abs(v))}"
                         for i, (label, v) in enumerate(self.parts))


class StaleFigure(BusinessError):
    """T-107a: the remaining is not the one the user saw. Nothing is saved; `quote` = the new figure to show."""

    def __init__(self, message, quote):
        super().__init__(message)
        self.quote = quote


def _month_parts(r):
    rows = [("پایه‌ی ماه", r.base), ("مرخصی استفاده‌نشده", r.leave_bonus), ("مرخصی بیشتر از سهم", -r.leave_deduction),
            ("غیبت", -r.absence_deduction), ("پاداش", r.bonus), ("اضافه‌کاری", r.overtime_pay), ("جریمه", -r.penalty), ("گرد کردن", r.rounding),
            ("مساعده", -r.advances), ("پرداخت‌شده", -r.settlements)]
    return [rows[0]] + [x for x in rows[1:] if x[1]]


def full_settlement(employee, day, salary_month=None) -> FullQuote:
    """T-107a (owner, D-126) — THE ONE amount of «تسویه حقوق کامل» of a person and salary month (a person who left: the
    final settlement). Shown in both forms BEFORE saving and used by plan_staff_payment when saving — there is no second
    formula, also not in JavaScript. BusinessError with one sentence when it cannot be calculated or nothing is left."""
    if not employee.is_active:
        final = departed_period(employee)
        if final is None:
            raise BusinessError("این کارمند فعال نیست.")
        fs = final_settlement(employee, final)
        if fs.remaining is None:
            raise BusinessError("تسویه‌ی نهایی محاسبه نمی‌شود: "
                                + (f"{' و '.join(fs.final.pay_missing)} ثبت نشده است." if fs.final.pay_missing
                                   else "اطلاعات یک ماه ناقص است."))
        if fs.remaining <= 0:
            raise BusinessError("از تسویه‌ی نهایی چیزی برای پرداخت نمانده است.")
        parts = _month_parts(fs.final)
        parts += [x for x in (("اضافه‌پرداخت ماه‌های قبل", -fs.earlier_negative),
                              ("مساعده‌ی بعد از ماه آخر", -fs.late_advances)) if x[1]]
        return FullQuote(fs.remaining, month_of(final.end_date), parts)
    sm = salary_month or default_salary_month(day)
    r = month_salary(employee, *sm)
    if r.pay_missing:           # T-049: no hire date / salary = nothing computed to pay in full
        raise BusinessError(f"«تسویه حقوق کامل» محاسبه نمی‌شود: {' و '.join(r.pay_missing)} «{employee.full_name}» ثبت "
                            "نشده است. مبلغ را با «تسویه حقوق» وارد کنید یا مشخصات را کامل کنید.")
    if r.out_of_period:
        raise BusinessError(f"کارمند در {r.label} در دوره‌ی کار نبوده است.")
    if r.full_paid:
        raise BusinessError(f"حقوق {r.label} قبلاً «تسویه حقوق کامل» شده است."
                            + (f" مانده‌ی تازه ({format_amount(r.remaining)} ریال) را با «تسویه حقوق» پرداخت کنید."
                               if r.remaining is not None and r.remaining > 0 else ""))
    if r.remaining is None or r.remaining <= 0:
        raise BusinessError(f"از حقوق {r.label} چیزی برای پرداخت نمانده است.")
    return FullQuote(r.remaining, sm, _month_parts(r))


def plan_staff_payment(employee, kind, day, amount, salary_month=None, shown=None):
    """T-042 (owner, D-051) — THE ONE rule that turns one staff payment into its record(s). Returns
    ([(kind, amount, salary_month)], [info lines]). Never saves.
    - «مساعده» while last month is not settled -> «تسویه حقوق» of last month; above its remaining -> split into
      «تسویه حقوق» of exactly the remaining + «مساعده» of this month for the rest.
    - «تسویه حقوق» (partial, a closed month): above that month's remaining -> split the same way.
    - «تسویه حقوق کامل»: the month's remaining (full_settlement). T-107a (D-126, replaces «typed amount ignored»): the
      amount may be changed before saving — unchanged (or None) = full, the month is settled; lower = an ordinary
      «تسویه حقوق», the rest stays open; higher = the rule above (split). `shown` = the figure the user saw: when the
      real remaining is another one now -> StaleFigure, nothing saved.
    - A person who left («ترک کار»): only «تسویه حقوق» / «تسویه حقوق کامل», always for the final month."""
    if not employee.is_active:
        final = departed_period(employee)
        if final is None:
            raise BusinessError("این کارمند فعال نیست.")
        if kind == "advance":
            raise BusinessError("برای کسی که ترک کار کرده فقط «تسویه حقوق» (تسویه‌ی نهایی) ثبت می‌شود.")
        fm = month_of(final.end_date)
        if kind == "settlement_full":
            q = _checked_quote(employee, day, None, shown)
            if amount is None or amount == q.amount:
                return [(kind, q.amount, fm)], []
            return [("settlement", amount, fm)], _lower_note(q, amount)
        return [(kind, amount, fm)], []
    name, info = employee.full_name, []
    if kind == "advance":
        op = open_previous_month(employee, day)
        if op is None:
            return [("advance", amount, None)], []
        pm, rem = op
        if amount <= rem:
            return [("settlement", amount, pm)], [
                f"حقوق {month_label(*pm)} «{name}» هنوز تسویه نشده است؛ این پرداخت مساعده حساب نشد و به‌عنوان "
                f"«تسویه حقوق» {month_label(*pm)} ثبت شد."]
        return [("settlement", rem, pm), ("advance", amount - rem, None)], [
            f"حقوق {month_label(*pm)} «{name}» تسویه نشده بود: از این پرداخت {format_amount(rem)} ریال «تسویه حقوق» "
            f"{month_label(*pm)} (مانده‌ی کامل آن ماه) و {format_amount(amount - rem)} ریال «مساعده»ی این ماه ثبت شد "
            "(دو ردیف، یک پرداخت)."]
    sm = salary_month or default_salary_month(day)
    if sm >= month_of(day):
        soft("«تسویه حقوق» برای ماهِ بسته‌شده است؛ ماه حقوق باید قبل از ماه پرداخت باشد.")
    if kind == "settlement_full":
        q = _checked_quote(employee, day, sm, shown)
        if amount is None or amount == q.amount:
            return [("settlement_full", q.amount, sm)], []
        info = _lower_note(q, amount)                        # higher: the same split as a «تسویه حقوق» below
    r = month_salary(employee, *sm)
    rem = r.remaining
    if r.out_of_period or rem is None or amount <= rem:
        return [("settlement", amount, sm)], info
    if rem <= 0:
        return [("advance", amount, None)], [
            f"از حقوق {r.label} چیزی نمانده بود؛ این پرداخت «مساعده»ی این ماه ثبت شد."]
    return [("settlement", rem, sm), ("advance", amount - rem, None)], [
        f"مبلغ بیشتر از مانده‌ی حقوق {r.label} بود: {format_amount(rem)} ریال «تسویه حقوق» {r.label} و "
        f"{format_amount(amount - rem)} ریال «مساعده»ی این ماه ثبت شد (دو ردیف، یک پرداخت)."]


def _payment_of(expense, repeat=False):
    """The live rows of the one payment `expense` is part of, in the order they were saved."""
    rows = (list(Expense.objects.filter(staff_split=expense.staff_split, location=expense.location_id, is_void=False)
                 .order_by("pk")) if expense.staff_split else [expense])
    for r in rows:
        r.is_repeat = repeat
    return rows


def _checked_quote(employee, day, salary_month, shown):
    q = full_settlement(employee, day, salary_month)
    if shown is not None and shown != q.amount:
        raise StaleFigure(f"کل مانده‌ی حقوق {month_label(*q.month)} «{employee.full_name}» اکنون {format_amount(q.amount)} "
                          "ریال است. این رقم را ببینید و دوباره ثبت کنید.", q)
    return q


def _lower_note(q, amount):
    if amount >= q.amount:
        return []
    return [f"کمتر از کل مانده بود: «تسویه حقوق» معمولی ثبت شد و {format_amount(q.amount - amount)} ریال از حقوق "
            f"{month_label(*q.month)} باقی است."]


@transaction.atomic
def record_staff_payment(request, *, location, employee, kind, source, day, amount, salary_month=None, note="",
                         shown=None, client_token=None):
    """T-039 (owner, D-049) + T-042 (D-051) — THE ONE way to record «مساعده» / «تسویه حقوق» / «تسویه حقوق کامل» from
    the cards page («پرسنل») or from the person's page. Each record is an ordinary expense of `source` named
    «مساعده {نام}» / «تسویه حقوق {نام}» / «تسویه حقوق کامل {نام}», linked to the employee: it lowers the source's
    balance AND the person's salary account — counted once. plan_staff_payment decides the record(s); a split payment
    gives TWO expenses on the same source with one staff_split token (their sum = the paid amount).
    Returns (expenses, messages): messages = info lines and warnings (never blocking: overpay, low advance)."""
    from apps.finance import cards
    # T-049 (D-058): a central employee paid from a branch with pays_central_staff = ONE expense of that branch, linked to
    # the person (shows in their window in the central dashboard); it also lowers the branch's debt to central
    # (central.services.balance reads it — never copied), and stays out of the branch's expense totals.
    if not can_pay(location, employee) or source.location_id != location.pk:
        raise BusinessError("کارمند یا منبع پرداخت متعلق به این شعبه نیست.")
    if kind not in STAFF_KINDS:
        raise BusinessError("نوع پرداخت را انتخاب کنید (مساعده، تسویه حقوق یا تسویه حقوق کامل).")
    if (kind != "settlement_full" or amount is not None) and (not amount or amount <= 0):
        raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
    lock_location(location)          # T-107a: two payments at once never both see the same remaining
    employee = Employee.objects.select_for_update().get(pk=employee.pk)
    # T-107a part 3 (D-126): one form = one PAYMENT; the first row of a split one holds the token
    form = once.digest("staff", location.pk, employee.pk, kind, source.pk, day, amount, salary_month, note)
    old = once.first_record(Expense, client_token, request.user, lambda x: x.form_hash == form)
    if old is not None:
        return _payment_of(old, repeat=True), []
    parts, notes = plan_staff_payment(employee, kind, day, amount, salary_month, shown)
    token = uuid.uuid4().hex if len(parts) > 1 else ""
    out = []
    for k, amt, sm in parts:
        prefix, emp_kind = STAFF_KINDS[k]
        e = cards.create_expense(request, location, source=source, day=day, amount=amt, category=STAFF_CATEGORY,
                                 description=f"{prefix} {employee.payee_label}", note=note, employee=employee,
                                 salary_month=sm if emp_kind == Expense.EmployeeKind.SETTLEMENT else None,
                                 staff_split=token, client_token=client_token if not out else None,
                                 form_hash=form)
        if e.employee_id != employee.pk or e.employee_kind != emp_kind:     # never a payment that is not on the person
            raise BusinessError("پرداخت به حساب این کارمند وصل نشد؛ نام کارمند را بررسی کنید.")
        out.append(e)
    final = departed_period(employee) if not employee.is_active else None
    msgs = list(notes)
    w = overpay_warning(employee, out[-1], final)
    if w:
        msgs.append(w)
    if out[-1].employee_kind == Expense.EmployeeKind.ADVANCE:
        w = low_advance_warning(employee, day)
        if w:
            msgs.append(w)
    return out, msgs


def low_advance_warning(employee, day):
    """T-042 (owner, D-051): after an advance less than LOW_ADVANCE_DAYS days' pay of the month's computed salary is
    left with the company -> a warning. Pilot: warning only (saved); after the pilot it becomes a block [DECIDED]."""
    r = month_salary(employee, *month_of(day))
    if r.out_of_period or r.remaining is None:
        return ""
    limit = LOW_ADVANCE_DAYS * r.daily
    if r.remaining >= limit:
        return ""
    return (f"هشدار: بعد از این مساعده از حقوق {r.label} «{employee.full_name}» فقط {format_amount(r.remaining)} ریال "
            f"نزد مجموعه می‌ماند؛ کمتر از حقوق {jalali.to_fa_digits(LOW_ADVANCE_DAYS)} روز ({format_amount(limit)} ریال). "
            "در دوره‌ی آزمایشی ثبت شد؛ بعد از آن چنین مساعده‌ای ثبت نمی‌شود.")


def overpay_warning(employee, expense, final=None):
    """D-049: a Persian warning when the person's balance goes below zero after this payment; "" otherwise (or when the
    month is «ناقص» — attendance missing — so the remainder is unknown)."""
    if final is not None:
        fs = final_settlement(employee, final)
        if fs.remaining is not None and fs.remaining < 0:
            return (f"هشدار: پرداخت‌ها {format_amount(-fs.remaining)} ریال بیشتر از تسویه‌ی نهایی «{employee.full_name}» "
                    "است. ذخیره شد.")
        return ""
    if expense.employee_kind == Expense.EmployeeKind.SETTLEMENT:
        r = month_salary(employee, expense.salary_jyear, expense.salary_jmonth)
    else:
        r = month_salary(employee, *month_of(expense.expense_date))
    if r.remaining is not None and r.remaining < 0:
        return (f"هشدار: پرداخت‌های «{employee.full_name}» در {r.label} {format_amount(-r.remaining)} ریال بیشتر از "
                "حقوق قابل پرداخت است (منفی به تسویه‌ی بعدی می‌رود). ذخیره شد.")
    return ""


# ------------------------------------------------------------------ monthly salary (display only)

def month_days(jy, jm) -> int:
    """T-048 (owner, D-057): real length of a Jalali month (31 / 30 / Esfand 29 or 30)."""
    start, end = month_bounds(jy, jm)
    return (end - start).days + 1


HALF = Decimal("0.5")


def worked_days(employee, jy, jm) -> Decimal:
    """Worked calendar days of the month (0 … month length, steps of 0.5; T-048 real lengths). T-047: a period that
    STARTS in this month in the «بعدازظهر», or ENDS in this month in the «صبح», loses half of that date."""
    start, end = month_bounds(jy, jm)
    length = month_days(jy, jm)
    total = Decimal(0)
    for p in employee.periods.all():
        a, b = max(p.start_date, start), min(p.end_date or end, end)
        if a > b:
            continue
        days = Decimal((b - a).days + 1)
        if p.start_date >= start and p.start_half == Half.PM:
            days -= HALF
        if p.end_date is not None and p.end_date <= end and p.end_half == Half.AM:
            days -= HALF
        total += max(days, Decimal(0))
    return min(total, Decimal(length))


def leave_allowance(days) -> int:
    """T-047 (owner, D-056) — THE ONE grace rule for the monthly off AND leave allowance (each): under 11 worked days
    -> 0, 11–25 -> 1, 26 or more -> 2. Half days count 0.5 (10.5 -> 0, 25.5 -> 1). Replaces ⌊days ÷ 15⌋."""
    days = Decimal(days)
    if days >= GRACE_TWO:
        return 2
    if days >= GRACE_ONE:
        return 1
    return 0


def due_date(jy, jm):
    ny, nm = shift_month(jy, jm, 1)
    return date(*jalali.jalali_to_gregorian(ny, nm, DUE_DAY))


@dataclass
class MonthSalary:
    employee: Employee
    jy: int
    jm: int
    start: date
    end: date
    out_of_period: bool = False       # no working day in this month
    attendance: Attendance | None = None
    daily: int = 0
    worked_days: Decimal = Decimal(0)     # T-047: half days (0.5)
    month_days: int = 30                  # T-048: real length of this Jalali month
    partial: bool = False
    base: int = 0
    off_allowed: int = 0
    leave_allowed: int = 0
    leave_bonus_days: Decimal = Decimal(0)
    leave_bonus: int = 0
    off_used: Decimal = Decimal(0)         # T-042: half days; no attendance row = 0 (full month)
    leave_used: Decimal = Decimal(0)
    absence_days: Decimal = Decimal(0)     # T-052: half days (0.5) from the date rows
    leave_extra_days: Decimal = Decimal(0)  # T-042: leave above the allowance (deducted day for day)
    leave_deduction: int = 0
    absence_deduction: int = 0
    full_paid: bool = False           # T-042: a «تسویه حقوق کامل» is recorded for this month
    pay_missing: list = field(default_factory=list)   # T-049: hire date / salary not entered -> pay not computed
    salary: int | None = None         # T-106 (D-124): the monthly salary OF THIS MONTH (salary_for); None = «ثبت نشده»
    advances: int = 0
    settlements: int = 0
    payable: int | None = None        # None = incomplete (no attendance)
    rounding: int = 0                 # T-107a (D-126): «گرد کردن» — already inside `payable`, shown as its own line
    rounding_kept: bool = False       # T-107a: settled before rounding came into use -> stays unrounded
    due: date | None = None
    overdue: bool = False
    warnings: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    expenses: list = field(default_factory=list)
    adjustments: list = field(default_factory=list)   # T-057: bonus / penalty / overtime rows (voided ones too)
    bonus: int = 0                    # T-073: approved bonuses only (counted)
    bonus_pending: int = 0            # T-073 (D-092): «در انتظار تأیید مالک» — shown, NOT counted
    late_bonus: int = 0               # T-107a: Σ bonuses approved after the full settlement, and what was paid after it
    late_paid: int = 0
    bonus_unpaid: int = 0             # T-073: approved after the month's «تسویه حقوق کامل», not yet paid
    penalty: int = 0
    overtime_halves: int = 0
    overtime_pay: int = 0
    days: list = field(default_factory=list)          # T-051: the month's off / leave date rows
    inside_opening: bool = False      # T-089 (D-105): a month before the owner's «شروع از این موجودی» — inside its amount

    @property
    def settled(self):
        """T-042 (D-051): settled = «تسویه حقوق کامل» recorded, or nothing left to pay (remaining ≤ 0)."""
        # T-073 (owner, D-092): a bonus approved after the «تسویه حقوق کامل» stays in its month and re-opens it until paid
        if self.inside_opening:       # T-089 (D-105): its pay is inside the start amount, never counted again
            return True
        return (self.full_paid and not self.bonus_unpaid) or (self.remaining is not None and self.remaining <= 0)

    @property
    def remaining(self):
        return None if self.payable is None else self.payable - self.settlements

    @property
    def label(self):
        return month_label(self.jy, self.jm)

    @property
    def overtime_days_label(self):
        """T-074: overtime as days («۱٫۵»): a cashier row from 1405/10/01 = 1 day, an older row = 0.5."""
        return days_label(Decimal(self.overtime_halves) * HALF)

    @property
    def has_movement(self):
        return bool(self.advances or self.settlements or self.bonus or self.penalty or self.overtime_halves)

    # kept name of T-011 templates/tests
    @property
    def before_hire(self):
        return self.out_of_period


def _settlement_q(jy, jm, start, end):
    return Q(salary_jyear=jy, salary_jmonth=jm) | Q(salary_jyear__isnull=True, expense_date__gte=start,
                                                    expense_date__lte=end)


def half_day_pay(days, daily) -> int:
    """T-042: pay of `days` (steps of 0.5) at `daily`; each half day = daily ÷ 2 (integer rial, rounded down once)."""
    return int(Decimal(days) * 2) * daily // 2


def month_pay_missing(employee, salary) -> list:
    """T-049 (D-058) per month (T-106): what this month's pay math lacks — hire date / this month's salary."""
    out = [] if employee.hire_date is not None else ["تاریخ شروع به کار"]
    return out + ([SALARY_LABEL] if salary is None else [])


ROUND_TO = 500_000                  # T-107a (owner, D-126): 50,000 toman
ROUND_FROM = (1405, 10)             # from the salary month Dey 1405; Azar 1405 and earlier never change


def salary_rounding(gross, jy, jm) -> int:
    """T-107a (owner, D-126) — THE ONE rounding of a salary: what is ADDED to the month's final payable (after leave,
    absence, bonus, penalty, overtime; before advances) to reach the next 50,000 toman. An exact multiple, zero and a
    negative figure stay. Applied once, in month_salary; the final settlement reads that month, so never twice."""
    if (jy, jm) < ROUND_FROM or gross <= 0:
        return 0
    return -gross % ROUND_TO


def settled_before_rounding(r, adv, sett, rates=None) -> bool:
    """T-107a (D-126): True when the month was already settled by payments recorded BEFORE rounding came into use (a live
    «تسویه حقوق کامل», or nothing left without rounding): it must not open again only because of rounding. Called with
    the unrounded r.payable. Reads only; nothing is marked on the records."""
    since = appsettings.get(appsettings.SALARY_ROUNDING_SINCE)
    if not since:
        return False
    since = datetime.fromisoformat(since)
    old_sett = sett.filter(is_void=False, created_at__lt=since)
    if old_sett.filter(salary_full=True).exists():
        return True
    old_adv = adv.filter(is_void=False, created_at__lt=since)
    paid = sum_amount_q(old_sett) + sum_amount_q(old_adv)
    if not paid:
        return False
    left = departed_period(r.employee)
    if left is not None and (r.jy, r.jm) == month_of(left.end_date):       # the final settlement also takes these off
        negative, late, _ = final_deductions(r.employee, left, rates)
        paid += negative + late
    return r.payable + r.advances - paid <= 0


def month_salary(employee, jy, jm, today=None, rates=None) -> MonthSalary:
    start, end = month_bounds(jy, jm)
    r = MonthSalary(employee, jy, jm, start, end)
    r.month_days = month_days(jy, jm)                       # T-048 (D-057): real month length
    r.salary = salary_for(employee, jy, jm, rates)           # T-106 (D-124): the salary OF THIS MONTH
    r.pay_missing = month_pay_missing(employee, r.salary)    # T-049 (D-058)
    r.daily = (r.salary or 0) // r.month_days
    adv = Expense.objects.filter(employee=employee, employee_kind=Expense.EmployeeKind.ADVANCE,
                                 expense_date__gte=start, expense_date__lte=end)
    sett = Expense.objects.filter(_settlement_q(jy, jm, start, end), employee=employee,
                                  employee_kind=Expense.EmployeeKind.SETTLEMENT)
    # T-090: the LIST hides the owner's deletes; every total below keeps filtering is_void only
    r.expenses = sorted(list(hide_deleted(adv).select_related("payment_source", "location"))
                        + list(hide_deleted(sett).select_related("payment_source", "location")),
                        key=lambda x: (x.expense_date, x.expense_time, x.pk))
    r.advances = adv.filter(is_void=False).aggregate(s=Sum("amount"))["s"] or 0
    r.settlements = sett.filter(is_void=False).aggregate(s=Sum("amount"))["s"] or 0
    r.full_paid = sett.filter(is_void=False, salary_full=True).exists()
    month_adjustments(r)                                     # T-057 (D-068 / D-069)
    late_bonus_after_full(r, sett)                           # T-073 (D-092)
    if r.pay_missing:
        # T-049 (owner, D-058): saved without hire date / salary — the payments are listed, nothing is computed
        # (payable / remaining = None = «ناقص», never zero) and a warning names what is missing.
        r.warnings.append(f"{' و '.join(r.pay_missing)} ثبت نشده است؛ حقوق این ماه محاسبه نمی‌شود "
                          "(پرداخت‌ها فهرست می‌شوند). مشخصات کارمند را کامل کنید.")
        return r
    r.worked_days = worked_days(employee, jy, jm)
    if r.worked_days == 0:
        r.out_of_period = True
        if r.bonus or r.penalty or r.overtime_halves:
            r.warnings.append("برای این ماه پاداش / جریمه / اضافه‌کاری ثبت شده ولی در دوره‌ی کار نبوده است؛ "
                              "حساب نمی‌شود. ماه حقوق آن را اصلاح کنید.")
        return r
    r.partial = r.worked_days < r.month_days
    r.base = r.salary if not r.partial else half_day_pay(r.worked_days, r.daily)
    r.off_allowed = r.leave_allowed = leave_allowance(r.worked_days)      # T-047 grace rule
    r.due = due_date(jy, jm)
    r.attendance = a = Attendance.objects.filter(employee=employee, jyear=jy, jmonth=jm).first()
    # T-051 (owner, D-061): off / leave come from the DATE rows; a month with no dates keeps its older counts
    off, leave, r.days = month_off_leave(employee, jy, jm)
    if a is None and not r.days:   # T-042 (owner): no attendance machine — managers enter only exceptions
        r.notes.append("حضور و غیاب این ماه ثبت نشده است؛ ماه کامل و بدون مرخصی و غیبت حساب شد.")
    if has_off_leave_dates(r.days):
        r.off_used, r.leave_used = off, leave
        if a is not None and (a.off_days or a.leave_days):
            r.notes.append(f"برای این ماه شمارش قدیمی (آف {days_label(a.off_days)}، مرخصی {days_label(a.leave_days)}) "
                           "هم ثبت شده است؛ چون تاریخ‌ها ثبت شده‌اند، فقط تاریخ‌ها حساب می‌شوند (شمارش قدیمی دست نخورده).")
    elif a is not None:
        r.off_used, r.leave_used = Decimal(a.off_days), Decimal(a.leave_days)
    # T-052 (owner, D-062): absence from its DATE rows; a month without absence dates keeps its older count
    absence, absence_dates = month_absence(r.days)
    if absence_dates:
        r.absence_days = absence
        if a is not None and a.absence_days:
            r.notes.append(f"برای این ماه شمارش قدیمی غیبت ({days_label(a.absence_days)}) هم ثبت شده است؛ چون تاریخ غیبت "
                           "ثبت شده، فقط تاریخ‌ها حساب می‌شوند (شمارش قدیمی دست نخورده).")
    elif a is not None:
        r.absence_days = Decimal(a.absence_days)
    allowed = Decimal(r.leave_allowed)
    r.leave_bonus_days = max(allowed - r.leave_used, Decimal(0))
    r.leave_extra_days = max(r.leave_used - allowed, Decimal(0))
    r.leave_bonus = half_day_pay(r.leave_bonus_days, r.daily)
    r.leave_deduction = half_day_pay(r.leave_extra_days, r.daily)
    r.absence_deduction = half_day_pay(r.absence_days, r.daily)    # T-052: half days; whole days = days × daily
    r.overtime_pay = overtime_pay(r.overtime_halves, r.daily)          # T-057 (D-069)
    r.payable = (r.base + r.leave_bonus - r.leave_deduction - r.absence_deduction - r.advances
                 + r.bonus + r.overtime_pay - r.penalty)               # T-057 (D-068)
    up = salary_rounding(r.payable + r.advances, jy, jm)        # T-107a (D-126): once, before subtracting advances
    if up:
        r.rounding_kept = settled_before_rounding(r, adv, sett, rates)
        if not r.rounding_kept:
            r.rounding = up
            r.payable += up
    if r.late_bonus and not r.rounding_kept and (up or not settled_before_rounding(r, adv, sett, rates)):
        # T-107a: the late bonus also changes the rounding; the month closes only when both are paid
        gross = r.payable + r.advances - r.rounding
        r.bonus_unpaid = max(r.late_bonus - r.late_paid + r.rounding - salary_rounding(gross - r.late_bonus, jy, jm), 0)
    if r.off_used > r.off_allowed:
        r.warnings.append(f"روز آف استفاده‌شده {days_label(r.off_used)} روز است؛ سهم این ماه "
                          f"{jalali.to_fa_digits(r.off_allowed)} روز است (در حقوق اثری ندارد).")
    if r.bonus_unpaid:     # finance-reviewer WARN: never more than what is really left (e.g. a re-approved edited bonus)
        r.bonus_unpaid = min(r.bonus_unpaid, max(r.remaining, 0))
    if r.bonus_unpaid:
        r.warnings.append(f"پاداش تأییدشده‌ی پرداخت‌نشده: {format_amount(r.bonus_unpaid)} ریال — بعد از «تسویه حقوق کامل» "
                          "این ماه تأیید شده است؛ آن را با یک «تسویه حقوق» برای همین ماه پرداخت کنید.")
    elif r.full_paid and r.remaining != 0:
        r.warnings.append(f"بعد از «تسویه حقوق کامل» ارقام این ماه تغییر کرده است؛ مانده اکنون "
                          f"{format_amount(r.remaining)} ریال است.")
    op = current_opening(employee)                           # T-089 (D-105)
    if op is not None and (jy, jm) < month_of(op.start_date):
        r.inside_opening = True
        r.notes.append(f"این ماه داخل «شروع از این موجودی» {OWNER} است؛ دوباره حساب نمی‌شود.")
    today = today or timezone.localdate()
    r.overdue = today > r.due and not r.settled
    return r


# ------------------------------------------------------------------ T-089 (owner, D-105): «شروع از این موجودی»

def current_opening(employee):
    return employee.openings.filter(superseded_at__isnull=True).first()


@dataclass
class EmployeeBalance:
    """What DORIN owes the employee (+) or the employee owes DORIN (−) for the COMPLETED salary months (up to the
    month before `today`'s month); `amount` None = «ناقص» (a month's pay could not be computed)."""
    amount: int | None
    opening: object = None
    months: list = field(default_factory=list)     # [MonthSalary] counted, oldest first
    later_payments: int = 0                         # payments dated from the start for months inside the start amount


def employee_balance(employee, today=None, salaries=None) -> EmployeeBalance:
    """T-089 (owner, D-105) — THE ONE balance of an employee's salary account.
    With the owner's start (EmployeeOpening): start amount (balance at the START of its day, containing every salary
    month before that month — e.g. the unpaid Azar salary) + remaining of every completed month from the start month on
    − payments dated from the start day on that belong to a month inside the start amount (payments dated before the
    start for those months are inside the amount). A payment for the start month or later counts in its own month,
    whatever its date. The start is always the 1st of a month (set_opening). Each month and payment is counted once.
    Without a start: Σ remaining of every completed month from the hire month on (as the monthly pages show)."""
    today = today or timezone.localdate()
    op = current_opening(employee)
    last = shift_month(*month_of(today), -1)
    if op is not None:
        first = month_of(op.start_date)
    elif employee.hire_date:
        first = month_of(employee.hire_date)
    else:
        return EmployeeBalance(None)
    total, months, unknown = (op.signed_amount if op else 0), [], False
    rates = salary_rates(employee)                           # T-106: one read for every month
    m = first
    while m <= last:
        r = (salaries or {}).get(m) or month_salary(employee, *m, today=today, rates=rates)   # `salaries`: read by a page
        if not r.out_of_period:
            months.append(r)
            if r.remaining is None:
                unknown = True
            else:
                total += r.remaining
        m = shift_month(*m, 1)
    later = 0
    if op is not None:
        fy, fm = first
        older = (Q(salary_jyear__lt=fy) | Q(salary_jyear=fy, salary_jmonth__lt=fm)
                 | Q(salary_jyear__isnull=True, expense_date__lt=month_bounds(fy, fm)[0]))
        later = sum_amount_q(Expense.objects.filter(
            older, employee=employee, is_void=False, expense_date__gte=op.start_date,
            employee_kind__in=[Expense.EmployeeKind.ADVANCE, Expense.EmployeeKind.SETTLEMENT]))
        total -= later
    return EmployeeBalance(None if unknown else total, op, months, later)


def sum_amount_q(qs) -> int:
    return qs.aggregate(s=Sum("amount"))["s"] or 0


@transaction.atomic
def set_opening(request, *, employee, direction, amount, start_date, note):
    """Owner only. A correction adds a new version; payments, attendance and months are never changed."""
    from .models import EmployeeOpening
    if not request.user.is_owner:
        raise BusinessError(named("این کار فقط از داشبورد مالک مجاز است."))
    if direction not in EmployeeOpening.Direction.values:
        raise BusinessError("وضعیت حساب را انتخاب کنید.")
    amount = 0 if direction == EmployeeOpening.Direction.SETTLED else (amount or 0)
    if amount < 0:
        raise BusinessError("مبلغ نمی‌تواند منفی باشد.")
    if direction != EmployeeOpening.Direction.SETTLED and amount == 0:
        raise BusinessError("مبلغ را وارد کنید یا «تسویه» را انتخاب کنید.")
    if not note.strip():
        raise BusinessError("دلیل یا توضیح را بنویسید.")
    # finance-reviewer WARN: the start is ALWAYS the 1st of a salary month (never a mid-month date that would count that
    # month's earlier payments twice)
    start_date = jalali.month_start(start_date)
    old = current_opening(employee)
    if old:
        old.superseded_at, old.superseded_by = timezone.now(), request.user
        old.save(update_fields=["superseded_at", "superseded_by"])
    new = EmployeeOpening.objects.create(employee=employee, direction=direction, amount=amount, start_date=start_date,
                                         note=note.strip()[:300], created_by=request.user)
    audit.log(request, "employee_opening.update" if old else "employee_opening.create", obj=new,
              location=employee.location, before=old.snapshot() if old else None, after=new.snapshot(),
              summary=f"شروع حساب حقوق {employee.full_name}: {new.get_direction_display()} {format_amount(amount)} ریال "
                      f"از {jalali.format_date(start_date)}. {note}")
    return new


# ------------------------------------------------------------------ T-057: پاداش / جریمه / اضافه‌کاری

def month_adjustments(r):
    """T-057 — THE ONE read of a salary month's bonus / penalty / overtime (live rows only; voided rows listed)."""
    rows = list(SalaryAdjustment.objects.filter(employee=r.employee, salary_jyear=r.jy, salary_jmonth=r.jm)
                .select_related("created_by").order_by("day", "pk"))
    r.adjustments = rows
    live = [x for x in rows if x.counts]                    # T-073 (D-092): live AND approved
    r.bonus = sum(x.amount for x in live if x.kind == SalaryAdjustment.Kind.BONUS)
    r.bonus_pending = sum(x.amount for x in rows if not x.is_void and x.kind == SalaryAdjustment.Kind.BONUS
                          and x.approval == SalaryAdjustment.Approval.PENDING)
    r.penalty = sum(x.amount for x in live if x.kind == SalaryAdjustment.Kind.PENALTY)
    r.overtime_halves = sum(overtime_halves_of(x) for x in live if x.kind == SalaryAdjustment.Kind.OVERTIME)  # T-074
    for x in rows:
        if x.kind == SalaryAdjustment.Kind.OVERTIME:
            x.ot_label = "۱ روز" if overtime_halves_of(x) == 2 else "۰٫۵ روز"
    return r


def late_bonus_after_full(r, sett):
    """T-073 (owner, D-092) — a bonus approved AFTER the month's «تسویه حقوق کامل» stays in its own salary month (nothing
    is moved). Unpaid part = Σ such bonuses − Σ «تسویه حقوق» of the month recorded after that full settlement; while > 0
    the month (and a final settlement) is not settled. Display / status only; no figure is stored."""
    full = sett.filter(is_void=False, salary_full=True).order_by("-created_at").first()
    if full is None:
        return r
    late = sum(x.amount for x in r.adjustments if x.counts and x.kind == SalaryAdjustment.Kind.BONUS
               and x.decided_at is not None and x.decided_at > full.created_at)
    if late:
        paid = sett.filter(is_void=False, created_at__gt=full.created_at).aggregate(s=Sum("amount"))["s"] or 0
        r.late_bonus, r.late_paid = late, paid
        r.bonus_unpaid = max(late - paid, 0)
    return r


def overtime_pay(halves, daily) -> int:
    """T-057 (owner, D-069) — THE ONE overtime rule: pay of `halves` half-day units of its salary month; daily =
    ⌊salary ÷ days of that Jalali month⌋ (D-057). n halves = half_day_pay(n × ۰٫۵, daily) (rounded down once).
    T-074 (D-093): a cashier overtime row dated from 1405/10/01 = 2 units (one full day), earlier = 1 unit
    (overtime_halves_of)."""
    return half_day_pay(Decimal(halves) * HALF, daily)


ADJUSTMENT_KINDS = SalaryAdjustment.Kind


def adjustment_amount(x, daily=None):
    """Amount of one row: bonus / penalty = stored; overtime = calculated from its salary month (never stored).
    None = «ناقص» (salary not entered, D-058) — never shown as 0."""
    if x.kind != SalaryAdjustment.Kind.OVERTIME:
        return x.amount
    if daily is None:
        salary = salary_for(x.employee, x.salary_jyear, x.salary_jmonth)    # T-106: the salary of ITS month
        if salary is None:
            return None
        daily = salary // month_days(x.salary_jyear, x.salary_jmonth)
    return overtime_pay(overtime_halves_of(x), daily)                  # T-074 (D-093)


@transaction.atomic
def save_adjustment(request, *, employee, kind, day, salary_month=None, amount=None, description="", row=None):
    """T-057 (owner, D-068 / D-069): create (row=None) or edit one «پاداش» / «جریمه» / «اضافه‌کاری».
    Bonus / penalty: amount > 0, description REQUIRED, date, salary month. Overtime: ONLY for the role «صندوقدار», one
    «نیم‌روز» per date, note optional, no amount (calculated), salary month = the month of its date. Same access and edit
    window as off / leave dates (THE ONE edit-window rule)."""
    if kind not in SalaryAdjustment.Kind.values:
        raise BusinessError("نوع را انتخاب کنید (پاداش، جریمه یا اضافه‌کاری).")
    if not day:
        raise BusinessError("تاریخ را انتخاب کنید.")
    _check_day_edit(request.user, employee, day)
    if row is not None and row.day != day:
        _check_day_edit(request.user, employee, row.day)
    description = " ".join((description or "").split())[:300]
    if kind == SalaryAdjustment.Kind.OVERTIME:
        r = role_on(employee, day)               # T-058 (D-070): the role ON THAT DATE must be «صندوقدار»
        same_row = row is not None and row.kind == kind and row.day == day     # editing only the note of a saved row
        if not same_row and (r is None or not is_cashier_title(r.title)):
            raise BusinessError(f"اضافه‌کاری فقط برای روزهایی است که نقش این شخص «صندوقدار» بوده است؛ نقش او در "
                                f"{jalali.format_date(day)}: «{r.title if r else 'ثبت نشده'}».")
        amount, salary_month = None, month_of(day)
        dup = SalaryAdjustment.objects.filter(employee=employee, day=day, kind=kind, is_void=False)
        if row is not None:
            dup = dup.exclude(pk=row.pk)
        if dup.exists():
            raise BusinessError(f"برای {jalali.format_date(day)} قبلاً اضافه‌کاری ثبت شده است؛ هر روز یک اضافه‌کاری.")
    else:
        if not amount or amount <= 0:
            raise BusinessError("مبلغ باید بیشتر از صفر باشد.")
        if not description:
            raise BusinessError("توضیحات را بنویسید (برای پاداش و جریمه لازم است).")
        if not salary_month:
            raise BusinessError("ماه حقوق را انتخاب کنید.")
    if not _in_period(employee, day):
        soft("این تاریخ در دوره‌ی کار این کارمند نیست.")
    jy, jm = salary_month
    s_start, s_end = month_bounds(jy, jm)
    if not any(p.start_date <= s_end and (p.end_date is None or p.end_date >= s_start) for p in employee.periods.all()):
        soft(f"{month_label(jy, jm)} در دوره‌ی کار این کارمند نیست؛ در حقوق حساب نمی‌شود.")
    before = row.snapshot() if row is not None else None
    if row is None:
        row = SalaryAdjustment(employee=employee, created_by=request.user)
    else:
        if row.is_void:
            raise BusinessError("این ردیف حذف شده است.")
        if row.approval == SalaryAdjustment.Approval.REJECTED:     # T-073 (D-092): a rejected bonus is final
            raise BusinessError(named("این پاداش را مالک رد کرده است و ویرایش نمی‌شود؛ در صورت نیاز پاداش تازه ثبت کنید."))
        row.updated_by, row.updated_at = request.user, timezone.now()
    was_bonus = row.pk is not None and row.kind == SalaryAdjustment.Kind.BONUS
    money_changed = was_bonus and (row.amount != amount or (row.salary_jyear, row.salary_jmonth) != (jy, jm))
    row.kind, row.day, row.salary_jyear, row.salary_jmonth = kind, day, jy, jm
    row.amount, row.description = amount, description
    bonus_approval(request.user, row, was_bonus, money_changed)
    try:
        with transaction.atomic():
            row.save()
    except IntegrityError:
        raise BusinessError(f"برای {jalali.format_date(day)} قبلاً اضافه‌کاری ثبت شده است؛ هر روز یک اضافه‌کاری.")
    what = row.get_kind_display()
    if row.kind == SalaryAdjustment.Kind.BONUS and row.approval == SalaryAdjustment.Approval.PENDING:
        what += " (در انتظار تأیید مالک)"
    money = (("یک روز" if overtime_halves_of(row) == 2 else "نیم‌روز") if amount is None    # T-074 (D-093)
             else f"{format_amount(amount)} ریال")
    audit.log(request, "salary_adjustment.update" if before else "salary_adjustment.create", obj=row,
              location=employee.location, before=before, after=row.snapshot(),
              summary=f"{what} {money} {jalali.format_date(day)} (ماه حقوق {month_label(jy, jm)}) — {employee.full_name}")
    return row


def bonus_approval(user, row, was_bonus, money_changed):
    """T-073 (owner, D-092) — THE ONE rule for a bonus's approval status when it is saved (sets row.approval /
    decided_*; the caller saves). Owner: a NEW bonus (or a row turned into a bonus) is approved at once; an owner's edit
    keeps the status (approval itself = approve_bonus). Manager / partner: a new bonus = pending; editing an APPROVED
    bonus's amount or salary month = pending again; description / date only = stays approved. Penalty / overtime:
    always approved (not part of the approval)."""
    A = SalaryAdjustment.Approval
    if row.kind != SalaryAdjustment.Kind.BONUS:
        row.approval = A.APPROVED
        return
    if not was_bonus:                    # a new row, or a penalty / overtime turned into a bonus
        if user.is_owner:
            row.approval, row.decided_by, row.decided_at = A.APPROVED, user, timezone.now()
        else:
            row.approval, row.decided_by, row.decided_at = A.PENDING, None, None
    elif not user.is_owner and money_changed and row.approval == A.APPROVED:
        row.approval, row.decided_by, row.decided_at = A.PENDING, None, None


@transaction.atomic
def decide_bonus(request, *, row, approve):
    """T-073 (owner, D-092): the owner approves («تأیید») or rejects («رد») one pending bonus — one click, audited.
    Approved = counted in its own salary month from now on (a settled month shows it as unpaid, see
    late_bonus_after_full); rejected = kept, never counted, not editable."""
    if not request.user.is_owner:
        raise BusinessError(named("فقط مالک پاداش را تأیید یا رد می‌کند."))
    row = SalaryAdjustment.objects.select_for_update().get(pk=row.pk)
    if row.kind != SalaryAdjustment.Kind.BONUS or row.is_void or row.approval != SalaryAdjustment.Approval.PENDING:
        raise BusinessError("این پاداش در انتظار تأیید نیست.")
    before = row.snapshot()
    row.approval = SalaryAdjustment.Approval.APPROVED if approve else SalaryAdjustment.Approval.REJECTED
    row.decided_by, row.decided_at = request.user, timezone.now()
    row.save(update_fields=["approval", "decided_by", "decided_at"])
    e = row.employee
    audit.log(request, "salary_adjustment.approve" if approve else "salary_adjustment.reject", obj=row,
              location=e.location, before=before, after=row.snapshot(),
              summary=f"{'تأیید' if approve else 'رد'} پاداش {format_amount(row.amount)} ریال (ماه حقوق "
                      f"{month_label(row.salary_jyear, row.salary_jmonth)}) — {e.full_name}")
    return row


def pending_bonuses():
    """T-073 (D-092): every live bonus waiting for the owner, all branches + central, oldest first (owner dashboard)."""
    return list(SalaryAdjustment.objects.filter(kind=SalaryAdjustment.Kind.BONUS, is_void=False,
                                                approval=SalaryAdjustment.Approval.PENDING)
                .select_related("employee", "employee__location", "created_by", "updated_by")
                .order_by("created_at", "pk"))


@transaction.atomic
def void_adjustment(request, *, row):
    """T-057: «حذف» = void (kept, audited; never deleted)."""
    if row.is_void:
        raise BusinessError("این ردیف قبلاً حذف شده است.")
    _check_day_edit(request.user, row.employee, row.day)
    before = row.snapshot()
    row.is_void, row.voided_by, row.voided_at = True, request.user, timezone.now()
    row.save(update_fields=["is_void", "voided_by", "voided_at"])
    audit.log(request, "salary_adjustment.void", obj=row, location=row.employee.location, before=before,
              after=row.snapshot(), summary=f"حذف {row.get_kind_display()} {jalali.format_date(row.day)} — "
                                            f"{row.employee.full_name}")


# (Superseded 1405/09/27, T-058 / D-070: save_role and the owner's job-role list removed; see set_role.)


@dataclass
class FinalSettlement:
    period: EmploymentPeriod
    final: MonthSalary
    earlier_negative: int = 0         # Σ negative balances of earlier months of the period (unsettled advances)
    late_advances: int = 0            # advances paid in months after the final month
    incomplete_months: list = field(default_factory=list)

    @property
    def total(self):
        """Final payable, or None when the final month or an earlier month with payments lacks attendance."""
        if self.final.payable is None or self.incomplete_months:
            return None
        return self.final.payable - self.earlier_negative - self.late_advances

    @property
    def remaining(self):
        return None if self.total is None else self.total - self.final.settlements


def final_settlement(employee, period) -> FinalSettlement:
    """«ترک کار»: final month by the pay rules − every unsettled advance (see module docstring)."""
    fy, fm = month_of(period.end_date)
    rates = salary_rates(employee)                           # T-106: one read; each month uses its own salary
    fs = FinalSettlement(period, month_salary(employee, fy, fm, rates=rates))
    fs.earlier_negative, fs.late_advances, fs.incomplete_months = final_deductions(employee, period, rates)
    return fs


def final_deductions(employee, period, rates=None):
    """(Σ negative balances of earlier months, advances paid after the final month, months «ناقص») of a «ترک کار»."""
    fy, fm = month_of(period.end_date)
    negative, incomplete = 0, []
    y, m = month_of(period.start_date)
    while (y, m) < (fy, fm):
        r = month_salary(employee, y, m, rates=rates)
        if r.has_movement:
            if r.remaining is None:
                incomplete.append(r.label)
            elif r.remaining < 0:
                negative += -r.remaining
        y, m = shift_month(y, m, 1)
    after = month_bounds(fy, fm)[1]
    late = Expense.objects.filter(employee=employee, employee_kind=Expense.EmployeeKind.ADVANCE, is_void=False,
                                  expense_date__gt=after)
    nxt = employee.periods.filter(start_date__gte=period.end_date).exclude(pk=period.pk).order_by("start_date").first()
    if nxt is not None:
        late = late.filter(expense_date__lt=nxt.start_date)
    return negative, sum_amount_q(late), incomplete


def days_label(d) -> str:
    """T-042: «۲» / «۱٫۵» for a day count (half days)."""
    t = str(Decimal(d).quantize(Decimal("0.1")))
    t = t[:-2] if t.endswith(".0") else t.replace(".", "٫")
    return jalali.to_fa_digits(t)


def describe(r: MonthSalary) -> str:
    """One-line explanation of the calculation (shown under the figures)."""
    if r.pay_missing:
        return ""
    return (f"روزانه = {format_amount(r.salary)} ÷ {jalali.to_fa_digits(r.month_days)} (روزهای همین ماه) "
            f"= {format_amount(r.daily)} ریال (گرد به پایین). ماه کامل همیشه همان حقوق ماهانه است؛ سهم آف و مرخصی (هر کدام): کمتر از ۱۱ روز کارکرد = ۰، ۱۱ تا ۲۵ روز = ۱، "
            f"۲۶ روز و بیشتر = ۲. نیم‌روز (مرخصی، آف، شروع بعدازظهر یا ترک کار صبح) = ۰٫۵ روز. "
            f"مرخصیِ بیشتر از سهم، روز به روز کم می‌شود؛ آف در حقوق اثری ندارد.")
