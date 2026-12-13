"""T-014a (owner 1405/09/23, D-033): one supplier may have SEPARATE accounts, one per branch and/or one with central.

«آقای ارش»  = central + an own account with every branch (Shahin, Shahrara, Fatemi).
«آقای توکلی» = an own account with every branch; its central account is DEACTIVATED unless it holds real history
               (then it stays as it is and is reported).
- Existing balances/history stay on the account they are on now (every «اشخاص» row already stores its account,
  branch/0019); no amount is changed.
- New accounts get a ZERO opening (settled) from 1405/09/01 when an owner user exists (the owner may correct it).
- Each branch's «پوز X» of these suppliers now defaults to the branch's own account («بابت حساب شعبه»).
Reverse: POS defaults back to the central account, the central account active again, the accounts created here
removed when they have no records."""
import datetime

from django.db import migrations

ARSH, TAVAKOLI = "آقای ارش", "آقای توکلی"
OPENING_START = datetime.date(2026, 11, 22)        # 1405/09/01
NOTE = "T-014a: افتتاحیه صفر؛ مالک می‌تواند بعداً اصلاح کند"


def _central_history(apps, acc):
    Line = apps.get_model("branch", "CashClosingPersonLine")
    Entry = apps.get_model("parties", "CounterpartyEntry")
    Opening = apps.get_model("parties", "CounterpartyOpening")
    Barat = apps.get_model("parties", "Barat")
    return (Line.objects.filter(account=acc).exists() or Entry.objects.filter(account=acc).exists()
            or Opening.objects.filter(account=acc, amount__gt=0).exists() or Barat.objects.filter(account=acc).exists())


def forwards(apps, schema_editor):
    Counterparty = apps.get_model("parties", "Counterparty")
    PartyAccount = apps.get_model("parties", "PartyAccount")
    Opening = apps.get_model("parties", "CounterpartyOpening")
    PersonAccount = apps.get_model("branch", "PersonAccount")
    Location = apps.get_model("core", "Location")
    User = apps.get_model("accounts", "User")
    owner = User.objects.filter(role="owner").order_by("id").first()
    branches = list(Location.objects.filter(branch_ops_enabled=True).order_by("id"))

    def ensure(cp, loc):
        acc, created = PartyAccount.objects.get_or_create(counterparty=cp, location=loc)
        if created and owner is not None:
            Opening.objects.create(counterparty=cp, account=acc, direction="settled", amount=0,
                                   start_date=OPENING_START, note=NOTE, created_by=owner)
        return acc

    for name in (ARSH, TAVAKOLI):
        cp = Counterparty.objects.filter(name=name).first()
        if cp is None:
            continue
        central = PartyAccount.objects.filter(counterparty=cp, location__isnull=True).first()
        if name == ARSH and central is None:
            central = ensure(cp, None)
        if name == TAVAKOLI and central is not None and central.is_active and not _central_history(apps, central):
            central.is_active = False
            central.save(update_fields=["is_active"])
        for loc in branches:
            acc = ensure(cp, loc)
            p = PersonAccount.objects.filter(location=loc, counterparty=cp).first()
            if p is None and not PersonAccount.objects.filter(location=loc, name=name).exists():
                PersonAccount.objects.create(location=loc, name=name, counterparty=cp, account=acc,
                                             sort_order=PersonAccount.objects.filter(location=loc).count() + 1)
            elif p is not None:
                p.account = acc
                p.save(update_fields=["account"])


def backwards(apps, schema_editor):
    Counterparty = apps.get_model("parties", "Counterparty")
    PartyAccount = apps.get_model("parties", "PartyAccount")
    Opening = apps.get_model("parties", "CounterpartyOpening")
    Entry = apps.get_model("parties", "CounterpartyEntry")
    Line = apps.get_model("branch", "CashClosingPersonLine")
    PersonAccount = apps.get_model("branch", "PersonAccount")
    for name in (ARSH, TAVAKOLI):
        cp = Counterparty.objects.filter(name=name).first()
        central = cp and PartyAccount.objects.filter(counterparty=cp, location__isnull=True).first()
        if central is None:
            continue
        central.is_active = True
        central.save(update_fields=["is_active"])
        PersonAccount.objects.filter(counterparty=cp).update(account=central)
        for acc in PartyAccount.objects.filter(counterparty=cp, location__isnull=False):
            if Entry.objects.filter(account=acc).exists() or Line.objects.filter(account=acc).exists():
                continue
            Opening.objects.filter(account=acc, note=NOTE).delete()
            if not Opening.objects.filter(account=acc).exists():
                acc.delete()


class Migration(migrations.Migration):
    dependencies = [("parties", "0009_central_pos_every_branch"), ("branch", "0019_person_line_account"),
                    ("accounts", "0002_initial")]

    operations = [migrations.RunPython(forwards, backwards)]
