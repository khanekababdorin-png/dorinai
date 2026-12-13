"""T-012: every invoice recorded before the confirmation workflow stays CONFIRMED (so no historic balance changes);
its recording side is taken from its creator's role (owner -> owner, otherwise branch)."""
from django.db import migrations


def forwards(apps, schema_editor):
    CentralInvoice = apps.get_model("central", "CentralInvoice")
    CentralInvoice.objects.update(status="confirmed")
    CentralInvoice.objects.filter(created_by__role="owner").update(created_side="owner")
    CentralInvoice.objects.exclude(created_by__role="owner").update(created_side="branch")


class Migration(migrations.Migration):
    dependencies = [("central", "0005_invoice_confirmation"), ("accounts", "0001_initial")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
