"""Owner request 1405/09/21 (Shahin cash-closing dashboard).

1. «کل شیفت» (shift = 3): one cashier closes the whole day in one report. It can never exist together with
   shift 1 or 2 on the same day; the rule is enforced in apps/branch/services.py (shift_conflict).
2. The calculated field «کل صندوق بعد از مرجوعی» is shown as «صندوق بعد از مرجوعی».
3. Expense payment sources: «سایر موارد» is deactivated (NOT deleted: earlier expenses keep it) and
   «منبع نقدی» is added. All other sources stay unchanged.
"""
from django.db import migrations, models


def forward(apps, schema_editor):
    CashFieldDef = apps.get_model("branch", "CashFieldDef")
    PaymentSource = apps.get_model("branch", "PaymentSource")
    Location = apps.get_model("core", "Location")
    CashFieldDef.objects.filter(location__code="shahin", code="total_after_returns").update(
        label="صندوق بعد از مرجوعی")
    shahin = Location.objects.filter(code="shahin").first()
    if shahin is None:
        return
    other = PaymentSource.objects.filter(location=shahin, code="other").first()
    PaymentSource.objects.update_or_create(location=shahin, code="cash", defaults={
        "name": "منبع نقدی", "requires_note": False, "is_active": True,
        "sort_order": other.sort_order if other else 5})
    if other:
        other.is_active = False
        other.sort_order += 1
        other.save(update_fields=["is_active", "sort_order"])


def backward(apps, schema_editor):
    CashFieldDef = apps.get_model("branch", "CashFieldDef")
    PaymentSource = apps.get_model("branch", "PaymentSource")
    CashFieldDef.objects.filter(location__code="shahin", code="total_after_returns").update(
        label="کل صندوق بعد از مرجوعی")
    PaymentSource.objects.filter(location__code="shahin", code="cash").update(is_active=False)
    PaymentSource.objects.filter(location__code="shahin", code="other").update(is_active=True)


class Migration(migrations.Migration):

    dependencies = [
        ('branch', '0006_shahin_person_lines'),
    ]

    operations = [
        migrations.AlterField(
            model_name='cashclosing',
            name='shift',
            field=models.PositiveSmallIntegerField(choices=[(1, 'شیفت اول'), (2, 'شیفت دوم'), (3, 'کل شیفت')], verbose_name='شیفت'),
        ),
        migrations.RunPython(forward, backward),
    ]
