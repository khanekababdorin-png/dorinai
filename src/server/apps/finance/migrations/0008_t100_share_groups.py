"""T-100 (owner, 1405/10/06 (2026-12-27)): the three groups of the share balance of exits — DATA only (schema in 0007;
the server is PostgreSQL: data and schema changes stay in separate migrations).

* group 1 «درین»: A 1, F 2, M 3 — every branch + goods taken from central;
* the branch whose exit titles have «O» (Shahin): O 25 ↔ Dorin (A + F + M exits there) 75;
* the branch whose exit titles have «H» (Fatemi): H 15 ↔ Dorin 85.
The branch is found from its configured exit titles (Location.exit_titles), never by a code in the program. The weights
are the owner's numbers; afterwards only the owner changes them (finance.shares). Nothing else is written; no existing
row is changed. Reversible (the groups are removed again only while nothing points to them)."""
from django.db import migrations

OWN = {"O": 25, "H": 15}          # the branch person's share in percent; Dorin = the rest


def create(apps, schema_editor):
    Location = apps.get_model("core", "Location")
    ShareGroup = apps.get_model("finance", "ShareGroup")
    ShareSide = apps.get_model("finance", "ShareSide")
    if not ShareGroup.objects.filter(code="dorin").exists():
        g = ShareGroup.objects.create(code="dorin", name="شرکای درین", location=None, sort_order=1)
        for n, (letter, w) in enumerate((("A", 1), ("F", 2), ("M", 3))):
            ShareSide.objects.create(group=g, letters=letter, weight=w, sort_order=n)
    for n, (letter, own) in enumerate(OWN.items(), start=2):
        code = f"branch-{letter.lower()}"
        if ShareGroup.objects.filter(code=code).exists():
            continue
        loc = (Location.objects.filter(kind="branch", exit_titles__contains=letter).order_by("sort_order", "id")
               .first())
        if loc is None:
            continue
        g = ShareGroup.objects.create(code=code, name=f"شعبه {loc.name}", location=loc, sort_order=n)
        ShareSide.objects.create(group=g, letters=letter, weight=own, sort_order=0)
        ShareSide.objects.create(group=g, letters="AFM", label="درین", weight=100 - own, sort_order=1)


def remove(apps, schema_editor):
    ShareGroup = apps.get_model("finance", "ShareGroup")
    ShareSide = apps.get_model("finance", "ShareSide")
    codes = ["dorin", *(f"branch-{c.lower()}" for c in OWN)]
    ShareSide.objects.filter(group__code__in=codes).delete()
    ShareGroup.objects.filter(code__in=codes).delete()


class Migration(migrations.Migration):
    dependencies = [("finance", "0007_t100_goods_exits_shares"), ("core", "0008_t090_deleted_record")]
    operations = [migrations.RunPython(create, remove)]
