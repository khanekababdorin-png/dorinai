"""T-014 (owner 1405/09/23, D-032): existing closings are NOT auto-converted (False); new closings default to True."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("branch", "0017_expense_salary_month")]

    operations = [
        migrations.AddField(model_name="cashclosing", name="auto_barat",
                            field=models.BooleanField(default=False, editable=False)),
        migrations.AlterField(model_name="cashclosing", name="auto_barat",
                              field=models.BooleanField(default=True, editable=False)),
    ]
