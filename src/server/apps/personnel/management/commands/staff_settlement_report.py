"""T-107a (owner, D-126): READ-ONLY counts, no names and no amounts. Nothing is written or "fixed".

    python manage.py staff_settlement_report

1) live «تسویه حقوق کامل» payments whose amount was lowered after saving (before T-107a the month stayed settled);
2) salary months from Dey 1405 on that were settled before rounding came into use and so stay unrounded.
"""
from collections import Counter

from django.core.management.base import BaseCommand

from apps.branch.models import Expense
from apps.core import jalali
from apps.core.models import AuditLog
from apps.personnel import services
from apps.personnel.models import Employee


def lowered_full_payments():
    """Expenses still marked «کامل» with a smaller amount than when they were first saved as «کامل»."""
    out = []
    for x in Expense.objects.filter(salary_full=True, is_void=False).select_related("location").order_by("pk"):
        logs = AuditLog.objects.filter(object_type="Expense", object_id=str(x.pk)).order_by("created_at", "pk")
        first = next((s["amount"] for h in logs for s in (h.before, h.after)
                      if s and s.get("salary_full") and s.get("amount") is not None), None)
        if first is not None and x.amount < first:
            out.append(x)
    return out


def kept_months(today=None):
    """[(employee, (jy, jm))] months settled before rounding: left as they are."""
    from django.utils import timezone
    last, out = services.month_of(today or timezone.localdate()), []
    for e in Employee.objects.select_related("location").order_by("pk"):
        m = services.ROUND_FROM
        while m <= last:
            if services.month_salary(e, *m).rounding_kept:
                out.append((e, m))
            m = services.shift_month(*m, 1)
    return out


class Command(BaseCommand):
    help = "T-107a: read-only counts (lowered full settlements; settled months kept unrounded)."

    def handle(self, *args, **opts):
        self.stdout.write("T-107a — فقط خواندنی؛ چیزی عوض نمی‌شود.")
        for title, places in (("تسویه‌های کامل قدیمی که مبلغشان بعداً کم شده", [x.location.name for x in lowered_full_payments()]),
                              ("ماه‌های تسویه‌شده که گرد نمی‌شوند", [e.location.name for e, _ in kept_months()])):
            self.stdout.write(f"{title}: {jalali.to_fa_digits(len(places))}")
            for name, n in sorted(Counter(places).items()):
                self.stdout.write(f"  {name}: {jalali.to_fa_digits(n)}")
