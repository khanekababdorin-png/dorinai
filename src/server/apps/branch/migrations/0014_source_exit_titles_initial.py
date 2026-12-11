"""Every existing source starts with all partners of its branch (Location.exit_titles), so every exit recorded so
far stays valid. The owner narrows the list per source afterwards. Only fills the new field."""
from django.db import migrations


def forwards(apps, schema_editor):
    PaymentSource = apps.get_model("branch", "PaymentSource")
    for s in PaymentSource.objects.select_related("location").filter(exit_titles=""):
        s.exit_titles = s.location.exit_titles or ""
        s.save(update_fields=["exit_titles"])


class Migration(migrations.Migration):
    dependencies = [("branch", "0013_source_exit_titles"), ("core", "0004_branch_exit_titles")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
