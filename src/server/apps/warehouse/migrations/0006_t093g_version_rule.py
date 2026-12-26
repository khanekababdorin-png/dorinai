"""T-093g (finance review): the price rule is kept on each price version. Every existing version belongs to a cold item
or an additive, so it keeps False (the rule it was always priced with); nothing is recomputed."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('warehouse', '0005_t093g_item_groups'),
    ]

    operations = [
        migrations.AddField(
            model_name='itemversion',
            name='simple',
            field=models.BooleanField(default=False),
        ),
    ]
