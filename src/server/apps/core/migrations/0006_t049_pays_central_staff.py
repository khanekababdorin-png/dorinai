"""T-049 (owner, D-058): only Fatemi's cards may pay central staff. Configuration through Location.pays_central_staff —
no per-branch code. Other locations stay False."""
from django.db import migrations, models


def forwards(apps, schema_editor):
    Location = apps.get_model("core", "Location")
    Location.objects.filter(code="fatemi").update(pays_central_staff=True)


class Migration(migrations.Migration):
    dependencies = [("core", "0005_fatemi_central_exit")]
    operations = [
        migrations.AddField(
            model_name="location",
            name="pays_central_staff",
            field=models.BooleanField(default=False, verbose_name="پرداخت به پرسنل مرکزی"),
        ),
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
