"""T-014a (owner 1405/09/23, D-033): every «اشخاص» row stores the supplier account it pays. Existing rows (also the
superseded ones) get the account their «پوز X» had, so no balance changes. Reverse: the column is removed."""
from django.db import migrations, models
import django.db.models.deletion


def backfill(apps, schema_editor):
    Line = apps.get_model("branch", "CashClosingPersonLine")
    for line in Line.objects.filter(account__isnull=True).select_related("person"):
        if line.person.account_id:
            line.account_id = line.person.account_id
            line.save(update_fields=["account"])


class Migration(migrations.Migration):
    dependencies = [("branch", "0018_closing_auto_barat"), ("parties", "0009_central_pos_every_branch")]

    operations = [
        migrations.AddField(
            model_name="cashclosingpersonline", name="account",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name="+", to="parties.partyaccount")),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
