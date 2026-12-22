"""T-074 (owner, D-093): READ-ONLY list of the cashier records and salary months that the rule «one shift = one full
day» changes (only dates from 1405/10/01 (2026-12-22) on; earlier records are unchanged by the owner's choice).

    python manage.py cashier_full_day_report

For every person with a «صندوقدار» date on / after the start date: each overtime row (0.5 → 1 day) and each off /
leave / absence row stored as «نیم‌روز» (0.5 → 1 day), then each affected salary month with قابل پرداخت before and after
and whether the month is already settled. Nothing is written or "fixed"; it only prints.
"""
from unittest import mock

from django.core.management.base import BaseCommand

from apps.core import jalali
from apps.core.money import format_amount
from apps.personnel import services
from apps.personnel.models import AttendanceDay, Employee, SalaryAdjustment


class Command(BaseCommand):
    help = "T-074: read-only list of cashier rows / months changed by «one shift = one full day»."

    def handle(self, *args, **opts):
        start = services.CASHIER_FULL_DAY_FROM
        self.stdout.write(f"T-074 — قانون صندوقدار از {jalali.format_date(start)} ({start.isoformat()}). فقط خواندنی.")
        found = 0
        for e in Employee.objects.select_related("location").order_by("location_id", "id"):
            roles = services.role_history(e)
            months, lines = set(), []
            for x in SalaryAdjustment.objects.filter(employee=e, kind=SalaryAdjustment.Kind.OVERTIME, is_void=False,
                                                     day__gte=start).order_by("day"):
                lines.append(f"  اضافه‌کاری {jalali.format_date(x.day)}: ۰٫۵ روز → ۱ روز")
                months.add((x.salary_jyear, x.salary_jmonth))
            for r in AttendanceDay.objects.filter(employee=e, is_void=False, is_half=True, day__gte=start).order_by("day"):
                if services.cashier_full_day(e, r.day, roles):
                    lines.append(f"  {r.get_kind_display()} {jalali.format_date(r.day)} (ثبت‌شده نیم‌روز): ۰٫۵ روز → ۱ روز")
                    months.add(services.month_of(r.day))
            if not lines:
                continue
            found += 1
            self.stdout.write(f"\n{e.location.name} — {e.full_name}")
            for line in lines:
                self.stdout.write(line)
            for jy, jm in sorted(months):
                after = services.month_salary(e, jy, jm)
                with mock.patch.object(services, "CASHIER_FULL_DAY_FROM", start.replace(year=9999)):
                    before = services.month_salary(e, jy, jm)
                fmt = lambda v: "ناقص" if v is None else format_amount(v)     # noqa: E731
                self.stdout.write(f"  ماه {services.month_label(jy, jm)}: قابل پرداخت قبل {fmt(before.payable)} → "
                                  f"بعد {fmt(after.payable)} — {'تسویه‌شده' if before.settled else 'تسویه‌نشده'}")
        if not found:
            self.stdout.write("هیچ سابقه‌ای از صندوقدار عوض نمی‌شود.")
