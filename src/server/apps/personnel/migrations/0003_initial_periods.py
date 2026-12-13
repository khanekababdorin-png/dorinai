"""T-011a: every existing employee gets ONE employment period (hire date -> deactivation day for inactive ones).
Only creates rows; nothing on the employee is changed."""
from django.db import migrations


def forwards(apps, schema_editor):
    Employee = apps.get_model("personnel", "Employee")
    Period = apps.get_model("personnel", "EmploymentPeriod")
    for e in Employee.objects.all():
        if not Period.objects.filter(employee=e).exists():
            Period.objects.create(employee=e, start_date=e.hire_date,
                                  end_date=None if e.is_active else e.deactivated_on,
                                  end_kind="" if e.is_active else "deactivate",
                                  end_reason="" if e.is_active else e.deactivation_reason)


class Migration(migrations.Migration):
    dependencies = [("personnel", "0002_employment_period")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
