"""T-019 (owner 1405/09/22): merge duplicate supplier identities into ONE identity with per-branch accounts (T-014a).

  «آقای آرش»          (a second identity, Fatemi account)  -> «آقای ارش», then shown with the clean name «آقای آرش»
  «آقای توکلی فاطمی»  (a second identity, Fatemi account)  -> «آقای توکلی»

For every account of the duplicate, its records move to the main identity's account WITH THE SAME BRANCH (created if
missing); branches are never mixed. Moved: invoices/payments, openings (a T-014a zero placeholder on the target is
superseded, never deleted; two real openings -> stop, owner decision), «اشخاص» rows, barats, and the duplicate's
«پوز X» rows (merged into the main POS of that branch, or re-linked). The duplicate identity, its accounts and POS rows
are DEACTIVATED, never deleted, and renamed «… (ادغام‌شده در …)» so its name is free.

Every step is written to the append-only AuditLog (`counterparty.merge` with the moved ids, `counterparty.update` for
renames, so «سابقه‌ی نام» shows them). The reverse reads that record and moves everything back (and adds new audit
rows; audit rows are never deleted). No amount is changed. Absent names (e.g. a fresh database) = nothing to merge."""
from django.db import migrations
from django.db.models import Q
from django.utils import timezone

MERGES = [("آقای آرش", "آقای ارش"), ("آقای توکلی فاطمی", "آقای توکلی")]
RENAMES = [("آقای ارش", "آقای آرش")]                   # clean display name, applied after the merges
T014A_NOTE = "T-014a: افتتاحیه صفر؛ مالک می‌تواند بعداً اصلاح کند"
MERGED_SUFFIX = " (ادغام‌شده در {})"


def _audit(apps, action, cp, before, after, summary):
    apps.get_model("core", "AuditLog").objects.create(
        action=action, object_type="Counterparty", object_id=str(cp.pk), actor_username="migration parties/0012",
        before=before, after=after, summary=summary[:300])


def _audit_pos(apps, p, before, after, summary):
    apps.get_model("core", "AuditLog").objects.create(
        action="person.update", object_type="PersonAccount", object_id=str(p.pk), location_id=p.location_id,
        actor_username="migration parties/0012", before=before, after=after, summary=summary[:300])


def _final_name(main_name):
    return dict(RENAMES).get(main_name, main_name)


def forwards(apps, schema_editor):
    CP = apps.get_model("parties", "Counterparty")
    Acc = apps.get_model("parties", "PartyAccount")
    Opening = apps.get_model("parties", "CounterpartyOpening")
    Entry = apps.get_model("parties", "CounterpartyEntry")
    Barat = apps.get_model("parties", "Barat")
    Person = apps.get_model("branch", "PersonAccount")
    Line = apps.get_model("branch", "CashClosingPersonLine")
    Payment = apps.get_model("central", "CentralPayment")
    now = timezone.now()

    for dup_name, main_name in MERGES:
        dup, main = CP.objects.filter(name=dup_name).first(), CP.objects.filter(name=main_name).first()
        if dup is None or main is None or dup.pk == main.pk:
            continue
        new_dup_name = (dup_name + MERGED_SUFFIX.format(_final_name(main_name)))[:100]
        rec = {"dup": dup.pk, "main": main.pk, "accounts": []}
        for dacc in Acc.objects.filter(counterparty=dup).order_by("id"):
            target, created = Acc.objects.get_or_create(counterparty=main, location_id=dacc.location_id)
            a = {"from": dacc.pk, "to": target.pk, "to_created": created, "was_active": dacc.is_active,
                 "superseded": [], "openings": [], "entries": [], "lines": [], "barats": []}
            if Opening.objects.filter(account=dacc, superseded_at__isnull=True).exists():
                current = Opening.objects.filter(account=target, superseded_at__isnull=True)
                if current.filter(~Q(note=T014A_NOTE) | Q(amount__gt=0)).exists():
                    raise RuntimeError(f"T-019: both «{dup_name}» and «{main_name}» have a real opening on the same "
                                       f"account; owner decision needed.")
                a["superseded"] = list(current.values_list("pk", flat=True))
                current.update(superseded_at=now)
            for key, qs in (("openings", Opening.objects.filter(account=dacc)),
                            ("entries", Entry.objects.filter(account=dacc))):
                a[key] = list(qs.values_list("pk", flat=True))
                qs.update(account=target, counterparty=main)
            a["lines"] = list(Line.objects.filter(account=dacc).values_list("pk", flat=True))
            Line.objects.filter(account=dacc).update(account=target)
            a["barats"] = list(Barat.objects.filter(account=dacc).values_list("pk", flat=True))
            Barat.objects.filter(account=dacc).update(account=target)
            dacc.is_active = False
            dacc.save(update_fields=["is_active"])
            rec["accounts"].append(a)
        rec["persons"] = []
        acc_map = {a["from"]: a["to"] for a in rec["accounts"]}
        for p in Person.objects.filter(counterparty=dup).order_by("id"):
            mp = Person.objects.filter(location_id=p.location_id, counterparty=main).first()
            item = {"pos": p.pk, "was_active": p.is_active, "into": mp.pk if mp else None, "account": p.account_id,
                    "name": p.name}
            if mp is not None:                    # one POS per supplier per branch: merge the rows into the main POS
                item["lines"] = list(Line.objects.filter(person=p).values_list("pk", flat=True))
                item["payments"] = list(Payment.objects.filter(person=p).values_list("pk", flat=True))
                item["barats"] = list(Barat.objects.filter(person=p).values_list("pk", flat=True))
                Line.objects.filter(person=p).update(person=mp)
                Payment.objects.filter(person=p).update(person=mp)
                Barat.objects.filter(person=p).update(person=mp)
                _audit_pos(apps, p, {"name": p.name, "is_active": p.is_active}, {"name": new_dup_name, "is_active": False,
                           "merged_into": mp.pk}, f"«{p.name}» در پوز «{mp.name}» ادغام و غیرفعال شد — T-019")
                p.is_active, p.name = False, new_dup_name       # frees the name for the main POS of this branch
                p.save(update_fields=["is_active", "name"])
            else:                                 # no main POS in that branch: the POS itself moves to the main identity
                before = {"name": p.name, "counterparty": p.counterparty_id, "account": p.account_id}
                p.counterparty_id, p.account_id = main.pk, acc_map.get(p.account_id, p.account_id)   # same kind of account
                if not Person.objects.filter(location_id=p.location_id, name=main.name).exclude(pk=p.pk).exists():
                    p.name = main.name
                p.save(update_fields=["counterparty", "account", "name"])
                _audit_pos(apps, p, before, {"name": p.name, "counterparty": main.pk, "account": p.account_id},
                           f"پوز «{before['name']}» به طرف‌حساب «{main.name}» منتقل شد — T-019")
            rec["persons"].append(item)
        _audit(apps, "counterparty.merge", dup, {"name": dup_name, "is_active": dup.is_active}, rec,
               f"ادغام «{dup_name}» در «{main_name}» (هر حساب در حساب همان شعبه) — T-019")
        _audit(apps, "counterparty.update", dup, {"name": dup_name, "is_active": dup.is_active},
               {"name": new_dup_name, "is_active": False}, f"تغییر نام و غیرفعال‌سازی «{dup_name}» پس از ادغام — T-019")
        dup.name, dup.is_active = new_dup_name, False
        dup.save(update_fields=["name", "is_active"])

    for old, new in RENAMES:
        cp = CP.objects.filter(name=old).first()
        if cp is None or CP.objects.filter(name=new).exists():
            continue
        _audit(apps, "counterparty.update", cp, {"name": old}, {"name": new}, f"نام تمیز «{new}» به‌جای «{old}» — T-019")
        cp.name = new
        cp.save(update_fields=["name"])
        _rename_pos(apps, Person, cp, old, new)


def _rename_pos(apps, Person, cp, old, new):
    """POS rows mirror the identity's name; skipped in a branch where another POS already has the new name."""
    for p in Person.objects.filter(counterparty=cp, name=old):
        if not Person.objects.filter(location_id=p.location_id, name=new).exclude(pk=p.pk).exists():
            p.name = new
            p.save(update_fields=["name"])
            _audit_pos(apps, p, {"name": old}, {"name": new}, f"نام پوز «{old}» → «{new}» — T-019")


def backwards(apps, schema_editor):
    CP = apps.get_model("parties", "Counterparty")
    Acc = apps.get_model("parties", "PartyAccount")
    Opening = apps.get_model("parties", "CounterpartyOpening")
    Entry = apps.get_model("parties", "CounterpartyEntry")
    Barat = apps.get_model("parties", "Barat")
    Person = apps.get_model("branch", "PersonAccount")
    Line = apps.get_model("branch", "CashClosingPersonLine")
    Payment = apps.get_model("central", "CentralPayment")
    AuditLog = apps.get_model("core", "AuditLog")

    for old, new in RENAMES:
        cp = CP.objects.filter(name=new).first()
        if cp is None or CP.objects.filter(name=old).exists() or not AuditLog.objects.filter(
                action="counterparty.update", object_id=str(cp.pk), after__name=new, summary__contains="T-019").exists():
            continue
        _audit(apps, "counterparty.update", cp, {"name": new}, {"name": old}, f"برگشت نام به «{old}» (برگشت T-019)")
        cp.name = old
        cp.save(update_fields=["name"])
        _rename_pos(apps, Person, cp, new, old)

    for dup_name, main_name in MERGES:
        log = AuditLog.objects.filter(action="counterparty.merge", summary__contains="T-019",
                                      before__name=dup_name).order_by("-id").first()
        if log is None:
            continue
        rec = log.after
        dup, main = CP.objects.get(pk=rec["dup"]), CP.objects.get(pk=rec["main"])
        for item in rec["persons"]:
            p = Person.objects.get(pk=item["pos"])
            if item["into"]:
                Line.objects.filter(pk__in=item["lines"]).update(person=p)
                Payment.objects.filter(pk__in=item["payments"]).update(person=p)
                Barat.objects.filter(pk__in=item["barats"]).update(person=p)
                p.is_active, p.name = item["was_active"], item.get("name", p.name)
                p.save(update_fields=["is_active", "name"])
            else:
                p.counterparty_id, p.account_id, p.name = dup.pk, item["account"], item.get("name", p.name)
                p.save(update_fields=["counterparty", "account", "name"])
        for a in rec["accounts"]:
            dacc = Acc.objects.get(pk=a["from"])
            Opening.objects.filter(pk__in=a["openings"]).update(account=dacc, counterparty=dup)
            Entry.objects.filter(pk__in=a["entries"]).update(account=dacc, counterparty=dup)
            Line.objects.filter(pk__in=a["lines"]).update(account=dacc)
            Barat.objects.filter(pk__in=a["barats"]).update(account=dacc)
            if a["superseded"]:
                if Opening.objects.filter(account_id=a["to"], superseded_at__isnull=True).exclude(
                        pk__in=a["openings"]).exists():
                    raise RuntimeError("T-019 reverse: a new opening was set on the merged account after the merge; "
                                       "owner decision needed before reversing.")
                Opening.objects.filter(pk__in=a["superseded"]).update(superseded_at=None)
            dacc.is_active = a["was_active"]
            dacc.save(update_fields=["is_active"])
            if a["to_created"]:
                t = Acc.objects.get(pk=a["to"])
                if not (Opening.objects.filter(account=t).exists() or Entry.objects.filter(account=t).exists()
                        or Line.objects.filter(account=t).exists() or Person.objects.filter(account=t).exists()
                        or Barat.objects.filter(account=t).exists()
                        or Payment.objects.filter(person__account=t).exists()):
                    t.delete()                    # an empty account this migration created
        _audit(apps, "counterparty.update", dup, {"name": dup.name, "is_active": False},
               {"name": dup_name, "is_active": log.before.get("is_active", True)}, f"برگشت ادغام «{dup_name}» (برگشت T-019)")
        dup.name, dup.is_active = dup_name, log.before.get("is_active", True)
        dup.save(update_fields=["name", "is_active"])


class Migration(migrations.Migration):
    dependencies = [("parties", "0011_entry_client_token"), ("branch", "0019_person_line_account"),
                    ("central", "0006_existing_invoices_confirmed"), ("core", "0005_fatemi_central_exit")]

    operations = [migrations.RunPython(forwards, backwards)]
