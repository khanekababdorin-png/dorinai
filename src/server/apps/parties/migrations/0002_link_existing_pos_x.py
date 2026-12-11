"""Every existing «پوز X» (PersonAccount) gets a shared counterparty with the same person name (one per distinct
name, so the same person in several branches shares ONE account). Only adds rows and fills the new link; nothing is
deleted or changed. No opening balance is created: the owner sets it (until then the balance shows «ناقص»)."""
from django.db import migrations


def link(apps, schema_editor):
    PersonAccount = apps.get_model("branch", "PersonAccount")
    Counterparty = apps.get_model("parties", "Counterparty")
    for p in PersonAccount.objects.filter(counterparty__isnull=True).order_by("sort_order", "id"):
        name = " ".join(p.name.split())
        cp = Counterparty.objects.filter(name=name).first()
        if cp is None:
            cp = Counterparty.objects.create(name=name, sort_order=Counterparty.objects.count() + 1)
        p.counterparty = cp
        p.save(update_fields=["counterparty"])


class Migration(migrations.Migration):
    dependencies = [("parties", "0001_initial"), ("branch", "0010_personaccount_counterparty")]
    operations = [migrations.RunPython(link, migrations.RunPython.noop)]
