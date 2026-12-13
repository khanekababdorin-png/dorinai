"""T-010: like 0014, every Fatemi source starts with the new title «خروج مرکزی» ("C") allowed; the owner narrows the
list per source on «افراد مجاز خروج». Only appends the letter if missing; other branches are untouched."""
from django.db import migrations


def forwards(apps, schema_editor):
    PaymentSource = apps.get_model("branch", "PaymentSource")
    for s in PaymentSource.objects.filter(location__code="fatemi"):
        if "C" not in (s.exit_titles or ""):
            s.exit_titles = (s.exit_titles or "") + "C"
            s.save(update_fields=["exit_titles"])


class Migration(migrations.Migration):
    dependencies = [("branch", "0014_source_exit_titles_initial"), ("core", "0005_fatemi_central_exit")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
