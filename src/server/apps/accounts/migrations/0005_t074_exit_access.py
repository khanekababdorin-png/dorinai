"""T-074 (owner, D-093): per-user exit access of a branch manager (the owner changes it in the user form).

Starting values for the managers that already exist (owner's rules, 1405/10/02):
  Fatemi   -> «فقط خودش», letter H
  Shahrara -> «هیچ»
  Shahin   -> «هیچ» for both managers until the owner picks, in the user form, which one records «O»
             (safe start: nobody sees an exit they should not see)
  any other branch manager -> «هیچ» (the model default). Owner, partner, central manager: not used."""
from django.db import migrations, models


def forwards(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    User.objects.filter(role="branch_manager", location__code="fatemi").update(exit_access="own", exit_letter="H")


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0004_t059_partner_role"),
        ("core", "0007_t059_audit_actor_role"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="exit_access",
            field=models.CharField(choices=[("full", "همه‌ی خروج‌ها، جدا جدا"),
                                            ("own", "فقط خروج خودش (بقیه فقط جمع «خروج درین»)"),
                                            ("none", "هیچ خروجی نمی‌بیند و ثبت نمی‌کند")],
                                   default="none", max_length=8, verbose_name="دسترسی خروج‌ها"),
        ),
        migrations.AddField(
            model_name="user",
            name="exit_letter",
            field=models.CharField(blank=True, default="", max_length=1, verbose_name="خروج خودش"),
        ),
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
