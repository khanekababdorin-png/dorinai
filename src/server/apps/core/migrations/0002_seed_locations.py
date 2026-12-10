"""Business locations as defined by the owner (configuration, not test data)."""
from django.db import migrations

LOCATIONS = [
    # code, name, kind, order, branch_ops_enabled
    ("shahrara", "شهرآرا", "branch", 1, False),
    ("fatemi", "فاطمی", "branch", 2, False),
    ("shahin", "شاهین", "branch", 3, True),
    ("central_kitchen", "آشپزخانه مرکزی", "kitchen", 10, False),
]


def forward(apps, schema_editor):
    Location = apps.get_model("core", "Location")
    for code, name, kind, order, ops in LOCATIONS:
        Location.objects.update_or_create(code=code, defaults={
            "name": name, "kind": kind, "sort_order": order, "branch_ops_enabled": ops})


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
