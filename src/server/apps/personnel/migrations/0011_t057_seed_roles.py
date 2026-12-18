"""T-057 (owner, D-068 / D-069): seed the job roles the owner named — «کباب‌زن» and «صندوقدار» (the latter marked
is_cashier: the only role with «اضافه‌کاری»). The owner adds the other roles in «نقش‌های شغلی». Additive and reversible
(reverse removes only these rows if no employee uses them)."""
from django.db import migrations

ROLES = (("کباب‌زن", 1, False), ("صندوقدار", 2, True))


def seed(apps, schema_editor):
    JobRole = apps.get_model("personnel", "JobRole")
    for name, order, cashier in ROLES:
        JobRole.objects.get_or_create(name=name, defaults={"sort_order": order, "is_cashier": cashier})


def unseed(apps, schema_editor):
    JobRole = apps.get_model("personnel", "JobRole")
    JobRole.objects.filter(name__in=[r[0] for r in ROLES], employees__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [("personnel", "0010_t057_roles_adjustments")]
    operations = [migrations.RunPython(seed, unseed)]
