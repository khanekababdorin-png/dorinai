"""T-104 parts 3c and 3d (owner): the dish name ✎ (saved in place, shown in «تحلیل فروش», matched by code) and the
charcoal link by a fixed key (a rename keeps it, counted once). Invented data only."""
import importlib
from decimal import Decimal

from django.apps import apps as django_apps
from django.urls import reverse

from apps.branch.models import CharcoalUsage
from apps.core.models import Location
from . import stock
from .models import Item
from .tests_t105 import Base, load

mig = importlib.import_module("apps.warehouse.migrations.0017_t104_charcoal_key")


class CharcoalKeyTests(Base):
    def setUp(self):
        super().setUp()
        load()
        self.coal = Item.objects.get(name="زغال")
        self.loc = Location.objects.get(code="shahin")
        CharcoalUsage.objects.create(location=self.loc, business_date=self.yday, total_kg=Decimal(6), created_by=self.owner)

    def moves(self):
        return [m for _i, m in stock._charcoal_moves(self.loc, [self.coal.pk])]

    def test_rename_keeps_the_link_and_counts_once(self):
        before = [(m.day, m.loose) for m in self.moves()]
        mig.forward(django_apps, None)
        self.coal.refresh_from_db()
        self.assertEqual(self.coal.key, stock.CHARCOAL_KEY)
        self.assertEqual([(m.day, m.loose) for m in self.moves()], before)          # identical after the key
        self.coal.name = "زغال کبابی"
        self.coal.save()
        self.assertEqual([(m.day, m.loose) for m in self.moves()], before)          # renamed: still linked, once
        self.assertEqual(CharcoalUsage.objects.count(), 1)                           # no second record
        Item.objects.create(key="item-x1", name="زغال", unit=Item.Unit.KG)            # a namesake is not linked
        self.assertEqual(stock.charcoal_item_ids(), [self.coal.pk])

    def test_migration_runs_twice_safely(self):
        mig.forward(django_apps, None)
        mig.forward(django_apps, None)
        self.assertEqual(Item.objects.filter(key=stock.CHARCOAL_KEY).count(), 1)


class DishNameTests(Base):
    def test_name_saved_in_place_and_shown_in_sales_analysis(self):
        from apps.salesfiles import analysis
        from .models_dishes import Dish
        self.login(self.owner)
        url = reverse("warehouse:dish", kwargs={"dish_code": "501"})
        r = self.client.get(url)
        self.assertContains(r, "data-dish-pen")                                     # the visible ✎
        r = self.client.post(url, {"action": "name", "shown_name": "کباب آزمون"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"ok": True, "name": "کباب آزمون"})             # JSON: the page is not reloaded
        self.assertEqual(analysis.shown_names().get("501"), "کباب آزمون")
        self.assertEqual(analysis._named({"501": "نام فایل", "502": "دیگر"}), {"501": "کباب آزمون", "502": "دیگر"})
        Dish.objects.filter(code="501").update(secret=True)                          # confidential: the file's name
        self.assertNotIn("501", analysis.shown_names())
        for u in (self.cm, self.partner, self.mgr["fatemi"]):
            self.login(u)
            self.assertIn(self.client.post(url, {"action": "name", "shown_name": "x"},
                                           HTTP_X_REQUESTED_WITH="fetch").status_code, (403, 404))
