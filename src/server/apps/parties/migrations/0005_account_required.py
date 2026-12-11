"""After 0004 every opening and entry has its account: the link becomes required."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("parties", "0004_central_accounts_for_existing")]
    operations = [
        migrations.AlterField("counterpartyopening", "account", models.ForeignKey(
            on_delete=django.db.models.deletion.PROTECT, related_name="openings", to="parties.partyaccount")),
        migrations.AlterField("counterpartyentry", "account", models.ForeignKey(
            on_delete=django.db.models.deletion.PROTECT, related_name="entries", to="parties.partyaccount")),
    ]
