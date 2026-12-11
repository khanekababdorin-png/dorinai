"""Shahrara and Fatemi go live with the SAME template and engine as Shahin (owner decision 1405/09/23).
Only configuration differs: each branch gets its OWN payment sources and cash-closing fields (rows with their own
location), so «پوز PM شهرآرا» and «پوز PM شاهین» are two independent sources that never share data or balances.

    شهرآرا: پوز PM، واریزی BS، نقدی
    فاطمی : پوز GF، واریزی BH، انتقال تنخواه، نقدی

The field list copies Shahin's structure (source rows, «اشخاص», receivables, returns, the three calculated totals).
Idempotent; only adds rows and switches `branch_ops_enabled` on. Shahin is not touched."""
from django.db import migrations

BRANCHES = {
    "shahrara": [  # (source code, source name, kind, field code, field label)
        ("pos_pm_shahrara", "پوز PM شهرآرا", "pos", "pos_pm", "گزارش پوز تجمیعی PM"),
        ("deposit_bs", "واریزی BS", "deposit", "deposit_bs", "مجموع واریزی BS"),
        ("cash", "منبع نقدی", "cash", "cash_received", "مجموع دریافتی نقدی"),
    ],
    "fatemi": [
        ("pos_gf", "پوز GF", "pos", "pos_gf", "گزارش پوز تجمیعی GF"),
        ("deposit_bh", "واریزی BH", "deposit", "deposit_bh", "مجموع واریزی BH"),
        ("petty_transfer", "انتقال تنخواه", "deposit", "petty_transfer", "مجموع انتقال تنخواه"),
        ("cash", "منبع نقدی", "cash", "cash_received", "مجموع دریافتی نقدی"),
    ],
}
# The common rows after the source rows, exactly as in Shahin: (code, label, kind, role, allow_negative)
COMMON = [
    ("person_accounts", "اشخاص", "person_lines", "deposit", False),
    ("receivable_created", "وجه مانده", "receivable_created", "receivable_created", False),
    ("receivable_paid", "پرداختی وجه مانده", "receivable_paid", "receivable_paid", False),
    ("returned_receipts", "فیش مرجوعی", "manual", "returned", False),
    ("total_register", "کل صندوق", "computed", "total_register", False),
    ("total_after_returns", "صندوق بعد از مرجوعی", "computed", "total_after_returns", False),
    ("total_receipts", "کل فیش", "manual", "total_slips", False),
    ("over_short", "کسر و اضافه", "computed", "over_short", True),
]


def forwards(apps, schema_editor):
    Location = apps.get_model("core", "Location")
    PaymentSource = apps.get_model("branch", "PaymentSource")
    CashFieldDef = apps.get_model("branch", "CashFieldDef")
    for code, sources in BRANCHES.items():
        loc = Location.objects.get(code=code)
        order = 0
        for i, (scode, sname, kind, fcode, flabel) in enumerate(sources, start=1):
            src, _ = PaymentSource.objects.get_or_create(location=loc, code=scode, defaults={
                "name": sname, "kind": kind, "sort_order": i, "is_active": True})
            order += 1
            CashFieldDef.objects.get_or_create(location=loc, code=fcode, defaults={
                "label": flabel, "sort_order": order, "kind": "manual", "role": kind, "source": src})
        for fcode, label, kind, role, neg in COMMON:
            order += 1
            CashFieldDef.objects.get_or_create(location=loc, code=fcode, defaults={
                "label": label, "sort_order": order, "kind": kind, "role": role, "allow_negative": neg})
        loc.branch_ops_enabled = True
        loc.save(update_fields=["branch_ops_enabled"])


class Migration(migrations.Migration):
    dependencies = [("branch", "0011_personaccount_account"), ("core", "0002_seed_locations")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
