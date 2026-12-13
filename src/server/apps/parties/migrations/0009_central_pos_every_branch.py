"""T-014 (owner 1405/09/23, D-032): the «پوز X» of EVERY active central supplier is offered in EVERY branch's cash
closing. Adds the missing PersonAccount rows (one per central account per branch with a dashboard). Nothing is
changed or deleted; a branch that already has a «پوز X» for that account (active or not) is left as it is; a name
already used by another «پوز X» of the branch is skipped. Same rule as parties.services.sync_central_pos."""
from django.db import migrations
from django.db.models import Max


def forwards(apps, schema_editor):
    PartyAccount = apps.get_model("parties", "PartyAccount")
    PersonAccount = apps.get_model("branch", "PersonAccount")
    Location = apps.get_model("core", "Location")
    accounts = PartyAccount.objects.filter(location__isnull=True, is_active=True, counterparty__is_active=True)
    for loc in Location.objects.filter(branch_ops_enabled=True):
        for acc in accounts.select_related("counterparty").order_by("counterparty__name"):
            name = acc.counterparty.name
            if PersonAccount.objects.filter(location=loc, account=acc).exists() or \
                    PersonAccount.objects.filter(location=loc, name=name).exists():
                continue
            sort = (PersonAccount.objects.filter(location=loc).aggregate(m=Max("sort_order"))["m"] or 0) + 1
            PersonAccount.objects.create(location=loc, name=name, sort_order=sort, counterparty=acc.counterparty,
                                         account=acc)


class Migration(migrations.Migration):
    dependencies = [("parties", "0008_barat_origin"), ("branch", "0018_closing_auto_barat"),
                    ("core", "0005_fatemi_central_exit")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
