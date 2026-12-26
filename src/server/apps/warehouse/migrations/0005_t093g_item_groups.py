"""T-093g (owner): the owner's warehouse groups.

* ItemGroup is created with the two groups that already exist — code `cold` («سردخانه») and code `additive`
  («افزودنی‌ها») — so every item keeps exactly the group value it had (nothing is moved, renamed or recomputed).
* Item.group becomes a link to ItemGroup BY CODE: the column «group» and its values stay the same; only the database
  now refuses a group that does not exist (and a group with items can never be deleted).
* StockCount / StockStart get `method` (the count method an amount was typed with); every existing row was typed with
  packs + partial, which is the default.
No other group is created here: the owner adds his own groups on the page «گروه‌ها»."""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def seed_groups(apps, schema_editor):
    ItemGroup = apps.get_model("warehouse", "ItemGroup")
    ItemGroup.objects.get_or_create(code="cold", defaults={"name": "سردخانه", "sort_order": 10})
    ItemGroup.objects.get_or_create(code="additive", defaults={"name": "افزودنی‌ها", "sort_order": 20})


class Migration(migrations.Migration):

    dependencies = [
        ('warehouse', '0004_t093b_central_stock'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ItemGroup',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.SlugField(max_length=40, unique=True, verbose_name='کد')),
                ('name', models.CharField(max_length=60, verbose_name='نام گروه')),
                ('sort_order', models.PositiveIntegerField(default=0, verbose_name='ترتیب')),
                ('is_active', models.BooleanField(default=True, verbose_name='روشن')),
                ('count_method', models.CharField(choices=[('packs', 'بستهٔ کامل + بستهٔ نیمه‌کاره'), ('number', 'فقط تعداد'), ('weight', 'فقط وزن')], default='packs', max_length=8, verbose_name='روش شمارش')),
                ('count_rhythm', models.CharField(choices=[('weekly', 'هفتگی'), ('month_end', 'پایان هر ماه شمسی')], default='weekly', max_length=10, verbose_name='زمان شمارش')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(blank=True, null=True)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ['sort_order', 'id']},
        ),
        migrations.RunPython(seed_groups, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='item',
            name='group',
            field=models.ForeignKey(db_column='group', default='cold', on_delete=django.db.models.deletion.PROTECT, related_name='items', to='warehouse.itemgroup', to_field='code', verbose_name='گروه'),
        ),
        migrations.AddField(
            model_name='stockcount',
            name='method',
            field=models.CharField(choices=[('packs', 'بستهٔ کامل + بستهٔ نیمه‌کاره'), ('number', 'فقط تعداد'), ('weight', 'فقط وزن')], default='packs', max_length=8, verbose_name='روش شمارش'),
        ),
        migrations.AddField(
            model_name='stockstart',
            name='method',
            field=models.CharField(choices=[('packs', 'بستهٔ کامل + بستهٔ نیمه‌کاره'), ('number', 'فقط تعداد'), ('weight', 'فقط وزن')], default='packs', max_length=8, verbose_name='روش شمارش'),
        ),
    ]
