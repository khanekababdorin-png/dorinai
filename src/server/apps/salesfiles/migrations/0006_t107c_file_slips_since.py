"""T-107c part 2 (owner, D-128), data only: the day of this update (one row; safe twice; no figure is changed). «کل فیش» is
read from the sales file only for days from this day on (salesfiles.services.night_totals)."""
from django.db import migrations
from django.utils import timezone

KEY = "file_slips_since"


def forward(apps, schema_editor):
    apps.get_model("core", "AppSetting").objects.get_or_create(key=KEY, defaults={"value": timezone.localdate().isoformat()})


def backward(apps, schema_editor):
    apps.get_model("core", "AppSetting").objects.filter(key=KEY).delete()


class Migration(migrations.Migration):
    dependencies = [("salesfiles", "0005_t107c_upload_refusal"), ("core", "0010_t107a_rounding_since")]
    operations = [migrations.RunPython(forward, backward)]
