"""T-107a (owner, D-126), data only: the moment salary rounding came into use (one row; safe twice; no money figure is
changed). Salary months settled by payments recorded before it stay unrounded."""
from django.db import migrations
from django.utils import timezone

KEY = "salary_rounding_since"


def forward(apps, schema_editor):
    apps.get_model("core", "AppSetting").objects.get_or_create(key=KEY, defaults={"value": timezone.now().isoformat()})


def backward(apps, schema_editor):
    apps.get_model("core", "AppSetting").objects.filter(key=KEY).delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0009_t107a_app_setting")]
    operations = [migrations.RunPython(forward, backward)]
