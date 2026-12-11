"""Owner decision 1405/09/20: Shahin's personal accounts become «اشخاص» rows.

- People of Shahin: آقای قاسمی، آقای حامدی، آقای حیرانی، آقای ارش، آقای توکلی (توکلی is new).
- The four fixed fields (acct_ghasemi … acct_arash) are replaced by ONE field «اشخاص» (role: deposit),
  whose amount is the sum of the rows. The form starts with one row; the manager adds more rows.
- Existing reports: every non-zero value of the four old fields is copied into a row for the same
  person, so every stored total stays exactly the same. The old fields are only deactivated;
  their stored values are kept in the database (nothing is deleted).
"""
from django.db import migrations

PERSONS = ["آقای قاسمی", "آقای حامدی", "آقای حیرانی", "آقای ارش", "آقای توکلی"]
OLD_FIELDS = {"acct_ghasemi": "آقای قاسمی", "acct_hamedi": "آقای حامدی",
              "acct_heyrani": "آقای حیرانی", "acct_arash": "آقای ارش"}
NEW_FIELD = "person_accounts"


def forward(apps, schema_editor):
    Location = apps.get_model("core", "Location")
    CashFieldDef = apps.get_model("branch", "CashFieldDef")
    CashClosing = apps.get_model("branch", "CashClosing")
    CashClosingValue = apps.get_model("branch", "CashClosingValue")
    PersonAccount = apps.get_model("branch", "PersonAccount")
    Line = apps.get_model("branch", "CashClosingPersonLine")
    shahin = Location.objects.filter(code="shahin").first()
    if shahin is None:
        return
    persons = {}
    for i, name in enumerate(PERSONS, start=1):
        persons[name], _ = PersonAccount.objects.update_or_create(
            location=shahin, name=name, defaults={"sort_order": i, "is_active": True})
    CashFieldDef.objects.update_or_create(location=shahin, code=NEW_FIELD, defaults={
        "label": "اشخاص", "kind": "person_lines", "role": "deposit", "sort_order": 6,
        "allow_negative": False, "is_active": True})

    old = {f.id: f.code for f in CashFieldDef.objects.filter(location=shahin, code__in=OLD_FIELDS)}
    order = list(OLD_FIELDS)
    for closing in CashClosing.objects.filter(location=shahin):
        if Line.objects.filter(closing=closing).exists():
            continue
        values = sorted(CashClosingValue.objects.filter(closing=closing, field_id__in=old),
                        key=lambda v: order.index(old[v.field_id]))
        for pos, v in enumerate(values):
            if v.amount > 0:
                Line.objects.create(closing=closing, person=persons[OLD_FIELDS[old[v.field_id]]],
                                    amount=v.amount, position=pos, created_by_id=closing.created_by_id)
    CashFieldDef.objects.filter(id__in=old).update(is_active=False)


def backward(apps, schema_editor):
    CashFieldDef = apps.get_model("branch", "CashFieldDef")
    CashFieldDef.objects.filter(location__code="shahin", code=NEW_FIELD).update(is_active=False)
    CashFieldDef.objects.filter(location__code="shahin", code__in=OLD_FIELDS).update(is_active=True)


class Migration(migrations.Migration):
    dependencies = [("branch", "0005_person_accounts"), ("core", "0002_seed_locations")]
    operations = [migrations.RunPython(forward, backward)]
