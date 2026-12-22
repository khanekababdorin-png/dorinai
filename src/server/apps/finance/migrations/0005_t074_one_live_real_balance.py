"""T-074 (owner, D-093): exactly ONE live «موجودی واقعی» per source and day, enforced by the database.

Before the constraint is added, any day that already has more than one live value is handled safely: NOTHING is
deleted. The value the app already shows (the newest one — current_real() takes the first in the model order
-day, -created_at) stays live; every older live value of that day is only marked superseded (kept in the table and in
history). Each such day gets one AuditLog row «source_real.dedupe» (before = all live values, after = the one kept)
and is printed, so the owner gets the list. No figure changes: the shown value was already the newest one."""
from django.db import migrations, models
from django.db.models import Count, Q
from django.utils import timezone


def dedupe(apps, schema_editor):
    Real = apps.get_model("finance", "SourceRealBalance")
    AuditLog = apps.get_model("core", "AuditLog")
    groups = (Real.objects.filter(superseded_at__isnull=True).values("source_id", "day")
              .annotate(n=Count("id")).filter(n__gt=1).order_by("source_id", "day"))
    now = timezone.now()
    found = []
    for g in groups:
        rows = list(Real.objects.filter(source_id=g["source_id"], day=g["day"], superseded_at__isnull=True)
                    .select_related("source", "source__location").order_by("-created_at", "-id"))
        keep, older = rows[0], rows[1:]
        Real.objects.filter(pk__in=[r.pk for r in older]).update(superseded_at=now)
        src = keep.source
        line = (f"{src.location.name} — {src.name} — {g['day'].isoformat()}: kept #{keep.pk} ({keep.amount}); "
                f"superseded " + ", ".join(f"#{r.pk} ({r.amount})" for r in older))
        found.append(line)
        AuditLog.objects.create(
            action="source_real.dedupe", object_type="SourceRealBalance", object_id=str(keep.pk),
            location_id=src.location_id, actor_username="migration", actor_role="",
            summary=f"T-074: دو موجودی واقعی زنده برای «{src.name}» در یک روز — جدیدترین ماند، بقیه کنار رفت (حذف نشد)"[:300],
            before={"live": [{"id": r.pk, "amount": r.amount, "created_at": r.created_at.isoformat()} for r in rows]},
            after={"live": {"id": keep.pk, "amount": keep.amount},
                   "superseded": [r.pk for r in older]})
    if found:
        print("\nT-074 — duplicate live real balances (nothing deleted):")
        for line in found:
            print("  " + line)


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0004_exit_title_central"),
        ("core", "0007_t059_audit_actor_role"),
    ]

    operations = [
        migrations.RunPython(dedupe, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="sourcerealbalance",
            constraint=models.UniqueConstraint(condition=Q(superseded_at__isnull=True), fields=("source", "day"),
                                               name="uniq_live_real_balance"),
        ),
    ]
