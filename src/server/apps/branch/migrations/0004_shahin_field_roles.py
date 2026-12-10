"""Owner decision 1405/09/20: cash-closing totals are calculated by the software.

Shahin field roles:
- POS: pos_eo, pos_pm
- Deposits: deposit_omid, deposit_meysam and the four personal accounts (قاسمی، حامدی، حیرانی، ارش)
- Cash: cash_received
- Entered: returned_receipts, total_receipts (کل فیش)
- Calculated (no longer entered): total_register, total_after_returns, over_short

Values previously typed into the calculated fields stay in the database (nothing is deleted),
but they are no longer used.
"""
from django.db import migrations

ROLES = {
    "pos_eo": ("pos", "manual"), "pos_pm": ("pos", "manual"),
    "deposit_omid": ("deposit", "manual"), "deposit_meysam": ("deposit", "manual"),
    "acct_ghasemi": ("deposit", "manual"), "acct_hamedi": ("deposit", "manual"),
    "acct_heyrani": ("deposit", "manual"), "acct_arash": ("deposit", "manual"),
    "cash_received": ("cash", "manual"),
    "receivable_created": ("receivable_created", "receivable_created"),
    "receivable_paid": ("receivable_paid", "receivable_paid"),
    "returned_receipts": ("returned", "manual"),
    "total_register": ("total_register", "computed"),
    "total_after_returns": ("total_after_returns", "computed"),
    "total_receipts": ("total_slips", "manual"),
    "over_short": ("over_short", "computed"),
}


def forward(apps, schema_editor):
    CashFieldDef = apps.get_model("branch", "CashFieldDef")
    for f in CashFieldDef.objects.filter(location__code="shahin"):
        if f.code in ROLES:
            f.role, f.kind = ROLES[f.code]
            f.save(update_fields=["role", "kind"])


def backward(apps, schema_editor):
    CashFieldDef = apps.get_model("branch", "CashFieldDef")
    CashFieldDef.objects.filter(location__code="shahin", kind="computed").update(kind="manual")


class Migration(migrations.Migration):
    dependencies = [("branch", "0003_cash_field_role")]
    operations = [migrations.RunPython(forward, backward)]
