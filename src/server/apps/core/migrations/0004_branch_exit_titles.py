"""«خروج» titles per branch (owner 1405/09/23). Shahin keeps exactly its current four (A, F, M, O)."""
from django.db import migrations

TITLES = {"shahin": "AFMO", "shahrara": "AFM", "fatemi": "AFMH"}


def forwards(apps, schema_editor):
    Location = apps.get_model("core", "Location")
    for code, titles in TITLES.items():
        Location.objects.filter(code=code).update(exit_titles=titles)


class Migration(migrations.Migration):
    dependencies = [("core", "0003_exit_titles")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
