"""T-095 (owner) part E — «+ تعریف جدید» in place. Only roles that may already define an item see it (owner; central
manager while «دسترسی باز پایلوت» is on, goods groups only); name, group and unit are enough; similar names first.
Invented names only."""
import json

from apps.core.models import AuditLog

from . import quick, services
from .models import Item, WarehouseSetting
from .tests_t093a import req
from .tests_t094 import Base

URL = "/warehouse/items/quick/"


class QuickDefineTests(Base):
    def test_owner_defines_in_place_and_it_is_incomplete(self):
        self.login(self.owner)
        r = self.client.post(URL, {"name": "ادویهٔ ساختگی", "group": "cold", "unit": "kg"})
        self.assertEqual(r.status_code, 200)
        data = json.loads(r.content)["item"]
        it = Item.objects.get(pk=data["id"])
        self.assertEqual((it.name, it.group_id, it.unit), ("ادویهٔ ساختگی", "cold", "kg"))
        self.assertTrue(AuditLog.objects.filter(action__startswith="warehouse.item").exists())
        from . import pricing
        self.assertIsNone(pricing.version_for(it, self.today))                 # price data empty = «ناقص»

    def test_similar_names_first(self):
        Item.objects.create(key="t-q1", name="نمک ساختگی", unit="kg", group_id="cold")
        Item.objects.create(key="t-q2", name="نمک دریایی ساختگی", unit="kg", group_id="cold")
        names = [s["name"] for s in quick.similar("نمک")]
        self.assertEqual(names[0], "نمک ساختگی")
        self.assertIn("نمک دریایی ساختگی", names)
        self.assertEqual(quick.similar("ن"), [])

    def test_who_sees_it(self):
        WarehouseSetting.objects.update_or_create(pk=1, defaults={"pilot_open": True})
        self.assertTrue(quick.can_define(self.owner))
        self.assertTrue(quick.can_define(self.cm))
        self.assertNotIn("additive", [g.code for g in quick.define_groups(self.cm)])
        for u in (self.partner, self.acct, self.mf):
            self.assertFalse(quick.can_define(u))
            self.login(u)
            self.assertEqual(self.client.get(URL + "?q=نمک").status_code, 404)
            self.assertIn(self.client.post(URL, {"name": "x", "group": "cold", "unit": "kg"}).status_code, (403, 404))
        self.login(self.cm)
        r = self.client.post(URL, {"name": "افزودنی ساختگی", "group": "additive", "unit": "kg"})
        self.assertEqual(r.status_code, 400)                                    # never an additive for the central side
        WarehouseSetting.objects.filter(pk=1).update(pilot_open=False)
        self.assertFalse(quick.can_define(self.cm))
        self.assertEqual(self.client.get(URL + "?q=نمک").status_code, 404)

    def test_the_window_is_on_the_lists_only_for_definers(self):
        self.login(self.owner)
        for url in ("/warehouse/dishes/9500/", "/central-office/purchases/", "/warehouse/central_kitchen/waste/?g=cold"):
            body = self.client.get(url).content.decode()
            self.assertIn("data-quickdef", body, url)
        self.assertIn("data-quick", self.client.get("/central-office/purchases/").content.decode())
        WarehouseSetting.objects.update_or_create(pk=1, defaults={"pilot_open": False})
        self.login(self.cm)
        self.assertNotIn("data-quickdef", self.client.get("/central-office/purchases/").content.decode())
        self.login(self.mf)
        self.assertNotIn("data-quickdef", self.client.get("/warehouse/fatemi/waste/?g=cold").content.decode())

    def test_missing_name_or_group_refused(self):
        self.login(self.owner)
        self.assertEqual(self.client.post(URL, {"name": "", "group": "cold", "unit": "kg"}).status_code, 400)
        self.assertEqual(self.client.post(URL, {"name": "x", "group": "nope", "unit": "kg"}).status_code, 400)
        n = Item.objects.count()
        self.assertEqual(self.client.post(URL, {"name": "y", "group": "cold", "unit": "zz"}).status_code, 400)
        self.assertEqual(Item.objects.count(), n)
        services  # noqa: B018  (the save goes through services.save_item, the one writer)
