"""T-010 (owner 1405/09/23): Fatemi gets the exit title «خروج مرکزی» (code "C") through the per-branch config
Location.exit_titles — no per-branch code. Other branches are unchanged. Only appends the letter if missing."""
from django.db import migrations


def forwards(apps, schema_editor):
    Location = apps.get_model("core", "Location")
    for loc in Location.objects.filter(code="fatemi"):
        if "C" not in (loc.exit_titles or ""):
            loc.exit_titles = (loc.exit_titles or "") + "C"
            loc.save(update_fields=["exit_titles"])


class Migration(migrations.Migration):
    dependencies = [("core", "0004_branch_exit_titles")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
