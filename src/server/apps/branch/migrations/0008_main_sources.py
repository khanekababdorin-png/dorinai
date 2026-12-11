"""Main financial sources (owner decision 1405/09/21).

- PaymentSource.kind: pos / deposit / cash (other = legacy expense source without a cash-closing field).
- CashFieldDef.source: the main source a cash-closing amount belongs to (its inflow).
- PersonAccount.pos_name: the name of a «پوز X» (empty = «پوز <person>»). «پوزهای X» are NOT main sources.

Shahin's five initial sources are typed and linked to the cash-closing fields they already had. No amount, name or
existing record is changed.
"""
import django.db.models.deletion
from django.db import migrations, models


SHAHIN_KINDS = {"pos_eo": "pos", "pos_pm_shahin": "pos", "deposit_omid": "deposit", "deposit_meysam": "deposit",
                "cash": "cash", "other": "other"}
SHAHIN_LINKS = {"pos_eo": "pos_eo", "pos_pm": "pos_pm_shahin", "deposit_omid": "deposit_omid",
                "deposit_meysam": "deposit_meysam", "cash_received": "cash"}


def forward(apps, schema_editor):
    PaymentSource = apps.get_model("branch", "PaymentSource")
    CashFieldDef = apps.get_model("branch", "CashFieldDef")
    for code, kind in SHAHIN_KINDS.items():
        PaymentSource.objects.filter(location__code="shahin", code=code).update(kind=kind)
    for field_code, source_code in SHAHIN_LINKS.items():
        src = PaymentSource.objects.filter(location__code="shahin", code=source_code).first()
        if src:
            CashFieldDef.objects.filter(location__code="shahin", code=field_code).update(source=src)


def backward(apps, schema_editor):
    apps.get_model("branch", "CashFieldDef").objects.update(source=None)


class Migration(migrations.Migration):

    dependencies = [
        ('branch', '0007_full_shift_and_cash_source'),
    ]

    operations = [
        migrations.AddField(
            model_name='cashfielddef',
            name='source',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='cash_fields', to='branch.paymentsource'),
        ),
        migrations.AddField(
            model_name='paymentsource',
            name='kind',
            field=models.CharField(choices=[('pos', 'پوز'), ('deposit', 'واریزی'), ('cash', 'نقدی'), ('other', 'سایر')], default='other', max_length=16, verbose_name='نوع منبع'),
        ),
        migrations.AddField(
            model_name='personaccount',
            name='pos_name',
            field=models.CharField(blank=True, max_length=100, verbose_name='نام پوز'),
        ),
        migrations.RunPython(forward, backward),
    ]
