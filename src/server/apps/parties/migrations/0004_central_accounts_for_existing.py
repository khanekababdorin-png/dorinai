"""Data migration (owner 1405/09/23): every existing counterparty was, until now, ONE shared account = the central
account. So each gets its CENTRAL PartyAccount, and its existing openings, entries and «پوز X» rows are attached to
it. Only adds rows and fills new links; no amount, record or history is changed or deleted."""
from django.db import migrations


def forwards(apps, schema_editor):
    Counterparty = apps.get_model("parties", "Counterparty")
    PartyAccount = apps.get_model("parties", "PartyAccount")
    Opening = apps.get_model("parties", "CounterpartyOpening")
    Entry = apps.get_model("parties", "CounterpartyEntry")
    PersonAccount = apps.get_model("branch", "PersonAccount")
    for cp in Counterparty.objects.all():
        acc = PartyAccount.objects.filter(counterparty=cp, location__isnull=True).first()
        if acc is None:
            acc = PartyAccount.objects.create(counterparty=cp, location=None, is_active=True)
        Opening.objects.filter(counterparty=cp, account__isnull=True).update(account=acc)
        Entry.objects.filter(counterparty=cp, account__isnull=True).update(account=acc)
        PersonAccount.objects.filter(counterparty=cp, account__isnull=True).update(account=acc)


class Migration(migrations.Migration):
    dependencies = [("parties", "0003_party_accounts_barat"), ("branch", "0011_personaccount_account")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
