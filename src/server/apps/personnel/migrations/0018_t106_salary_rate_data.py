"""T-106 (owner, D-124) — DATA only (the schema is 0017): one «از ابتدا» salary row per person with a stored salary,
equal to today's stored amount; none for an empty salary. So this update changes NO figure of anyone: every month reads
the same amount as before. Running it again creates nothing (a person who already has an «از ابتدا» row is skipped).
Earlier months that are already wrong are NOT repaired here: only the owner does that, per person, on «اصلاح حقوق ماه‌های
قبل» (personnel.salary_fix)."""
from django.db import migrations


def forward(apps, schema_editor):
    Employee = apps.get_model("personnel", "Employee")
    SalaryRate = apps.get_model("personnel", "SalaryRate")
    have = set(SalaryRate.objects.filter(from_month__isnull=True).values_list("employee_id", flat=True))
    rows = [SalaryRate(employee_id=pk, from_month=None, amount=amount, source="migration")
            for pk, amount in Employee.objects.filter(monthly_salary__isnull=False).values_list("pk", "monthly_salary")
            if pk not in have]
    SalaryRate.objects.bulk_create(rows)


class Migration(migrations.Migration):
    dependencies = [("personnel", "0017_t106_salary_rate")]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
