"""Shahin branch configuration exactly as specified by the owner (1405/09/19).

- Payment sources: «واریزی آقا امید» and «واریزی آقا میثم» are two separate sources.
- Cash closing: 16 fields in the exact order and wording given by the owner.
  The four personal accounts (قاسمی، حامدی، حیرانی، ارش) exist only for Shahin.
"""
from django.db import migrations

SOURCES = [
    ("pos_eo", "پوز EO", False),
    ("pos_pm_shahin", "پوز PM شاهین", False),
    ("deposit_omid", "واریزی آقا امید", False),
    ("deposit_meysam", "واریزی آقا میثم", False),
    ("other", "سایر موارد", True),
]

FIELDS = [
    # code, label, kind, allow_negative
    ("pos_eo", "گزارش پوز تجمیعی EO", "manual", False),
    ("pos_pm", "گزارش پوز تجمیعی PM", "manual", False),
    ("deposit_omid", "مجموع واریزی آقا امید", "manual", False),
    ("deposit_meysam", "مجموع واریزی آقا میثم", "manual", False),
    ("cash_received", "مجموع دریافتی نقدی", "manual", False),
    ("acct_ghasemi", "آقای قاسمی", "manual", False),
    ("acct_hamedi", "آقای حامدی", "manual", False),
    ("acct_heyrani", "آقای حیرانی", "manual", False),
    ("acct_arash", "آقای ارش", "manual", False),
    ("receivable_created", "وجه مانده", "receivable_created", False),
    ("receivable_paid", "پرداختی وجه مانده", "receivable_paid", False),
    ("returned_receipts", "فیش مرجوعی", "manual", False),
    ("total_register", "کل صندوق", "manual", False),
    ("total_after_returns", "کل صندوق بعد از مرجوعی", "manual", False),
    ("total_receipts", "کل فیش", "manual", False),
    ("over_short", "کسر و اضافه", "manual", True),
]


def forward(apps, schema_editor):
    Location = apps.get_model("core", "Location")
    PaymentSource = apps.get_model("branch", "PaymentSource")
    CashFieldDef = apps.get_model("branch", "CashFieldDef")
    shahin = Location.objects.get(code="shahin")
    for i, (code, name, note) in enumerate(SOURCES, start=1):
        PaymentSource.objects.update_or_create(location=shahin, code=code, defaults={
            "name": name, "requires_note": note, "sort_order": i})
    for i, (code, label, kind, neg) in enumerate(FIELDS, start=1):
        CashFieldDef.objects.update_or_create(location=shahin, code=code, defaults={
            "label": label, "kind": kind, "allow_negative": neg, "sort_order": i})


class Migration(migrations.Migration):
    dependencies = [("branch", "0001_initial"), ("core", "0002_seed_locations")]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
