"""T-092 Part B (owner, D-108): warehouse stage 1 — items and price versions (owner only), the price formula and its
rounding, the 12 starting items, «فروش به شعبه» item invoices (computed + final amount, typed amount before «شروع
رسمی» only), visibility of prices on the server, and lines + debt together on every path (edit, send back, two-side
change, void, owner delete / restore, bulk clear, ✎). INVENTED numbers only — never a real price."""
import datetime
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.services import BusinessError
from apps.central import services as central
from apps.central.models import CentralInvoice, CentralInvoiceChange, CentralInvoiceLine
from apps.core.models import AuditLog, DeletedRecord, Location
from apps.owner import delete as od
from . import pricing, services
from .models import Item, ItemVersion

PW = "Dorin-Test-Pass-92!"
L = central.LineInput
# invented price data: ((100 × 1000 + 5000) ÷ 50 + 100) × (1 + 10 ÷ 100) = 2420 rial per ready kg
DATA = {"price_type": "fixed", "purchase_price": 1000, "yield_kg": Decimal("50"), "additives_cost": 5000,
        "overhead": 100, "screw_percent": Decimal("10"), "pack_kg": Decimal("10"), "pack_pieces": None, "piece_kg": None}


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class Base(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.br = {c: Location.objects.get(code=c) for c in ("shahrara", "fatemi", "shahin")}
        mk = lambda name, role, loc=None: User.objects.create_user(name, password=PW, role=role, location=loc)  # noqa: E731
        self.owner = mk("t_owner92", Role.OWNER)
        self.cm = mk("t_cm92", Role.CENTRAL_MANAGER)
        self.partner = mk("t_partner92", Role.PARTNER)
        self.acct = mk("t_acct92", Role.ACCOUNTANT)
        self.mgr = {c: mk(f"t_mgr92_{c}", Role.BRANCH_MANAGER, loc) for c, loc in self.br.items()}
        self.loc = self.br["fatemi"]
        self.breast = Item.objects.get(key="breast-marinated")
        self.chicken = Item.objects.get(key="chicken-bone")
        self.zereshk = Item.objects.get(key="chicken-zereshk")

    def login(self, user):
        self.client.logout()
        self.assertTrue(self.client.login(username=user.username, password=PW))

    def price(self, item, day=None, **over):
        return services.add_version(req(self.owner), item, effective_date=day or self.today, data={**DATA, **over})

    def sell(self, user=None, loc=None, lines=None, typed=None, inv=None):
        return central.save_item_invoice(req(user or self.cm), location=loc or self.loc, invoice=inv,
                                         invoice_date=self.today, lines=lines or [L(self.breast.pk, 2, Decimal("1.5"))],
                                         typed_amount=typed)

    def debt(self, loc=None):
        return central.balance(loc or self.loc).invoices


class PriceRuleTests(Base):
    def test_formula_rounding_piece_and_pack(self):
        v = self.price(self.breast)
        p = pricing.price_of(v, Item.Unit.KG)
        self.assertEqual((p.per_kg, p.pack, p.missing), (2420, 24200, []))
        v2 = self.price(self.chicken, pack_kg=None, pack_pieces=15, piece_kg=Decimal("0.8"))
        p2 = pricing.price_of(v2, Item.Unit.PIECE)
        self.assertEqual((p2.per_kg, p2.per_piece, p2.pack), (2420, 1936, 1936 * 15))
        # half up to a whole rial: ((100 × 1 + 0) ÷ 3 + 0) × 1 = 33.33… → 33; × 1.015 → 33.83… → 34
        v3 = self.price(self.breast, purchase_price=1, additives_cost=0, yield_kg=Decimal("3"), overhead=0,
                        screw_percent=Decimal("0"))
        self.assertEqual(pricing.price_of(v3).per_kg, 33)
        self.assertEqual(pricing.rial(Decimal("2.5")), 3)

    def test_missing_field_no_price_and_named(self):
        v = self.price(self.breast, overhead=None, screw_percent=None)
        p = pricing.price_of(v)
        self.assertIsNone(p.per_kg)
        self.assertIn("سهم هزینهٔ مرکزی", p.missing)
        self.assertIn("پیچ تنظیم", p.missing)

    def test_line_amounts(self):
        self.price(self.breast)
        c = pricing.compute_line(self.breast, pricing.version_for(self.breast, self.today), 2, Decimal("1.5"))
        self.assertEqual((c.qty_kg, c.amount, c.pack_amount), (Decimal("21.5"), 2 * 24200 + 3630, 24200))
        self.price(self.chicken, pack_kg=None, pack_pieces=15, piece_kg=Decimal("0.8"))
        c2 = pricing.compute_line(self.chicken, pricing.version_for(self.chicken, self.today), 1, Decimal("3"))
        self.assertEqual((c2.pieces, c2.amount, c2.qty_kg), (18, 15 * 1936 + 3 * 1936, Decimal("14.4")))


class StartingItemsTests(Base):
    def test_twelve_items_starting_data_only(self):
        self.assertEqual(Item.objects.count(), 12)
        packs = {"breast-marinated": "10", "thigh-boneless": "10", "loin": "3", "wing": "3", "shoulder": "3",
                 "veal": "6", "lamb": "6", "stew-meat": "1.8", "breast-plain": "1.3"}
        for key, kg in packs.items():
            v = pricing.version_for(Item.objects.get(key=key), self.today)
            self.assertEqual((v.pack_kg, Item.objects.get(key=key).unit), (Decimal(kg), "kg"), key)
        v = pricing.version_for(self.chicken, self.today)
        self.assertEqual((v.pack_pieces, v.piece_kg, self.chicken.unit), (15, Decimal("0.8"), "piece"))
        fish = pricing.version_for(Item.objects.get(key="fish"), None)
        self.assertEqual((fish.pack_pieces, fish.piece_kg), (4, None))
        z = pricing.version_for(self.zereshk, None)
        self.assertEqual((z.pack_pieces, z.pack_kg, self.zereshk.unit), (None, None, "piece"))
        daily = {"breast-marinated", "breast-plain", "thigh-boneless", "chicken-bone", "chicken-zereshk", "wing", "shoulder"}
        for it in Item.objects.all():
            v = pricing.version_for(it, None)
            self.assertEqual(v.price_type, "daily" if it.key in daily else "fixed", it.key)
            for f in ItemVersion.PRICE_FIELDS:
                self.assertIsNone(getattr(v, f), (it.key, f))          # every price EMPTY (owner enters them)
            self.assertIsNone(v.effective_date)


class OwnerItemsTests(Base):
    def test_only_owner_opens_and_saves(self):
        urls = [reverse("warehouse:items"), reverse("warehouse:item_new"), reverse("warehouse:item", args=[self.breast.pk]),
                reverse("warehouse:changed")]
        for u in (self.cm, self.partner, self.acct, *self.mgr.values()):
            self.login(u)
            for url in urls:
                self.assertIn(self.client.get(url).status_code, (403, 404), (u.username, url))   # accountant: 403
                self.assertIn(self.client.post(url, {"name": "x", "unit": "kg"}).status_code, (403, 404))
        with self.assertRaises(Exception):
            services.add_version(req(self.cm), self.breast, effective_date=self.today, data=DATA)
        with self.assertRaises(Exception):
            services.set_official_start(req(self.cm), True)
        self.login(self.owner)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_add_edit_deactivate_without_code_empty_fields_allowed(self):
        self.login(self.owner)
        from apps.core import jalali
        r = self.client.post(reverse("warehouse:item_new"), {"name": "کالای آزمون", "unit": "kg", "is_active": "on",
                                                              "effective_date": jalali.format_input(self.today)})
        it = Item.objects.get(name="کالای آزمون")
        self.assertRedirects(r, reverse("warehouse:item", args=[it.pk]), fetch_redirect_response=False)
        page = self.client.get(reverse("warehouse:item", args=[it.pk])).content.decode()
        self.assertIn("خالی است", page)                                   # says which field is missing
        self.client.post(reverse("warehouse:item", args=[it.pk]), {
            "name": "کالای آزمون", "unit": "kg", "is_active": "on", "effective_date": jalali.format_input(self.today),
            "purchase_price": "1,000", "yield_kg": "50", "additives_cost": "5,000", "overhead": "100",
            "screw_percent": "10", "pack_kg": "10"})
        self.assertEqual(pricing.price_of(pricing.version_for(it, self.today)).per_kg, 2420)
        self.assertEqual(it.versions.count(), 2)                           # a change = a new version
        self.client.post(reverse("warehouse:item", args=[it.pk]), {
            "name": "کالای آزمون", "unit": "kg", "effective_date": jalali.format_input(self.today),
            "purchase_price": "1,000", "yield_kg": "50", "additives_cost": "5,000", "overhead": "100",
            "screw_percent": "10", "pack_kg": "10"})
        it.refresh_from_db()
        self.assertFalse(it.is_active)                                     # deactivated, kept
        self.assertEqual(it.versions.count(), 2)                           # same data: no new version
        self.assertTrue(AuditLog.objects.filter(action="warehouse.item.update").exists())
        self.assertNotIn(it.pk, [c["id"] for c in pricing.catalog(self.today)])

    def test_new_version_never_changes_old_invoice_and_new_pack_for_new_packs_only(self):
        self.price(self.breast, day=self.today - datetime.timedelta(days=3))
        inv = self.sell(user=self.owner)
        line = inv.current_lines().get()
        self.price(self.breast, purchase_price=2000, pack_kg=Decimal("12"))          # from today
        inv.refresh_from_db()
        line.refresh_from_db()
        self.assertEqual((line.pack_size, line.unit_price), (Decimal("10"), 2420))
        inv2 = self.sell(user=self.owner)
        l2 = inv2.current_lines().get()
        self.assertEqual(l2.pack_size, Decimal("12"))
        self.assertNotEqual(l2.unit_price, 2420)
        self.assertEqual(inv.amount, line.computed_amount)


class SaleTests(Base):
    def test_central_sells_to_all_three_branches_branch_confirms(self):
        self.price(self.breast)
        for code, loc in self.br.items():
            inv = self.sell(loc=loc, lines=[L(self.breast.pk, 2, Decimal("1.5")), ])
            self.assertEqual((inv.origin, inv.status, inv.computed_amount, inv.amount), ("items", "pending", 52030, 52030))
            self.assertEqual(self.debt(loc), 0)                             # not confirmed yet
            central.confirm_invoice(req(self.mgr[code]), inv)
            self.assertEqual(self.debt(loc), 52030)                         # the FINAL amount

    def test_several_items_typed_amount_both_stored_owner_list(self):
        self.price(self.breast)
        self.price(self.chicken, pack_kg=None, pack_pieces=15, piece_kg=Decimal("0.8"))
        inv = self.sell(lines=[L(self.breast.pk, 1), L(self.chicken.pk, 0, Decimal("2"))], typed=30_000)
        self.assertEqual((inv.computed_amount, inv.amount), (24200 + 3872, 30_000))
        self.assertEqual(inv.current_lines().count(), 2)
        rows = services.changed_invoices()
        self.assertEqual([(r["inv"].pk, r["diff"]) for r in rows], [(inv.pk, 30_000 - 28072)])
        self.login(self.owner)
        self.assertContains(self.client.get(reverse("warehouse:changed")), "کالا")

    def test_item_without_price_needs_typed_amount(self):
        with self.assertRaises(BusinessError):
            self.sell(lines=[L(self.zereshk.pk, 0, Decimal("3"))])
        inv = self.sell(lines=[L(self.zereshk.pk, 0, Decimal("3"))], typed=9_000)
        self.assertEqual((inv.computed_amount, inv.amount), (None, 9_000))
        with self.assertRaises(BusinessError):                              # zereshk has no pack size
            self.sell(lines=[L(self.zereshk.pk, 1)], typed=9_000)

    def test_branch_manager_cannot_record_item_invoice(self):
        self.price(self.breast)
        with self.assertRaises(BusinessError):
            self.sell(user=self.mgr["fatemi"])

    def test_office_page_form_and_old_form_still_there(self):
        self.price(self.breast)
        self.login(self.cm)
        url = reverse("office:branch", args=[self.loc.code])
        page = self.client.get(url).content.decode()
        self.assertIn("فروش به شعبه", page)
        self.assertNotIn("فاکتور بدون کالا", page)                     # T-107b (D-127): the owner only
        from apps.core import jalali
        r = self.client.post(url, {"form": "items", "invoice_date": jalali.format_input(self.today),
                                   "item": [str(self.breast.pk), ""], "packs": ["2", ""], "partial": ["1.5", ""]})
        self.assertEqual(r.status_code, 302)
        inv = CentralInvoice.objects.get(origin="items")
        self.assertEqual(inv.amount, 52030)
        plain = {"invoice_date": jalali.format_input(self.today), "amount": "1,000,000"}
        self.assertEqual(self.client.post(url, plain).status_code, 403)
        self.login(self.owner)
        self.assertIn("فاکتور بدون کالا", self.client.get(url).content.decode())
        r = self.client.post(url, plain)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(CentralInvoice.objects.filter(origin="manual", amount=1_000_000).exists())   # old form

    def test_warehouse_shortcut_opens_branch_invoice_page(self):
        self.login(self.cm)
        page = self.client.get(reverse("warehouse:home")).content.decode()
        self.assertIn(f'href="{reverse("office:home")}"', page)


class VisibilityTests(Base):
    def test_branch_never_sees_price_per_kg_central_sees_purchase_never_screw(self):
        self.price(self.breast, purchase_price=1234, screw_percent=Decimal("7.5"))
        inv = self.sell()
        line = inv.current_lines().get()
        rows_branch = central.line_rows(inv, self.mgr["fatemi"])
        self.assertNotIn("unit_price", rows_branch[0])
        self.assertNotIn("purchase", rows_branch[0])
        self.assertIn("pack_amount", rows_branch[0])
        cm = self.cm
        rows_c = central.line_rows(inv, cm)
        self.assertEqual((rows_c[0]["unit_price"], rows_c[0]["purchase"]), (line.unit_price, 1234))
        self.assertNotIn("screw", str(rows_c))
        from apps.core.money import format_amount
        self.login(self.mgr["fatemi"])
        page = self.client.get(reverse("central:invoice_detail", args=[self.loc.code, inv.pk])).content.decode()
        self.assertIn(format_amount(line.pack_amount), page)
        self.assertNotIn("قیمت هر کیلو", page)
        self.assertNotIn(format_amount(line.unit_price), page)
        self.assertNotIn(format_amount(1234), page)
        self.login(self.cm)
        page = self.client.get(reverse("office:branch", args=[self.loc.code])).content.decode()
        self.assertIn('"purchase": 1234', page)                            # central may see the purchase price
        self.assertNotIn("screw", page)
        self.assertNotIn("7.5", page)
        self.assertNotIn("yield", page)


class OfficialStartTests(Base):
    def test_switch_owner_only_and_no_typed_amount_after(self):
        self.price(self.breast)
        old = self.sell(typed=99_999)                                       # before: allowed
        self.login(self.cm)
        self.assertEqual(self.client.post(reverse("warehouse:items"), {"on": "1", "confirm": "1"}).status_code, 404)
        self.assertFalse(services.official_start())
        self.login(self.owner)
        self.client.post(reverse("warehouse:items"), {"on": "1"})          # no confirm tick: stays off
        self.assertFalse(services.official_start())
        self.client.post(reverse("warehouse:items"), {"on": "1", "confirm": "1"})
        self.assertTrue(services.official_start())
        with self.assertRaises(BusinessError):
            self.sell(typed=99_999)
        with self.assertRaises(BusinessError):
            self.sell(user=self.owner, typed=99_999)                       # also the owner
        with self.assertRaises(BusinessError):
            self.sell(lines=[L(self.zereshk.pk, 0, Decimal("2"))], typed=5_000)   # no price: cannot type
        inv = self.sell()
        self.assertEqual(inv.amount, inv.computed_amount)
        old.refresh_from_db()
        self.assertEqual(old.amount, 99_999)                                # old invoices never change
        # correction only by item / packs: an edit with lines is fine, the typed amount is refused
        inv = self.sell(inv=inv, lines=[L(self.breast.pk, 3)])
        self.assertEqual(inv.amount, 3 * 24200)

    def test_no_path_changes_only_the_amount_after_start(self):
        self.price(self.breast)
        inv = self.sell(user=self.owner)                                    # confirmed at once
        services.set_official_start(req(self.owner), True)
        # owner ✎ editor (the generic record editor)
        from apps.owner import record_edit as re_
        self.assertNotIn("computed_amount", re_.editable_fields(CentralInvoice))
        form = re_.form_class(CentralInvoice)(instance=inv, data={
            **{f: getattr(inv, f) for f in re_.editable_fields(CentralInvoice)}, "amount": inv.amount + 1})
        self.assertTrue(form.is_valid(), form.errors)
        with self.assertRaises(BusinessError):
            re_.save_edit(req(self.owner), inv, form)
        inv.refresh_from_db()
        self.assertEqual(inv.amount, 52030)
        # a branch manager never edits an item invoice with ✎ (also before «شروع رسمی»)
        with self.assertRaises(BusinessError):
            central.check_item_record_edit(inv, inv, self.mgr["fatemi"])
        # generic invoice paths
        with self.assertRaises(BusinessError):
            central.save_invoice(req(self.owner), location=self.loc, invoice=inv,
                                 data={**{k: getattr(inv, k) for k in central.INVOICE_FIELDS}, "amount": 1})
        with self.assertRaises(BusinessError):
            central.propose_change(req(self.cm), inv, {"amount": 1})
        with self.assertRaises(BusinessError):                             # item proposal with a typed amount
            central.propose_item_change(req(self.cm), inv, invoice_date=self.today,
                                        lines=[L(self.breast.pk, 1)], typed_amount=1)
        inv.refresh_from_db()
        self.assertEqual(inv.amount, 52030)

    def test_proposal_typed_before_start_refused_at_approval_after(self):
        self.price(self.breast)
        inv = self.sell()
        central.confirm_invoice(req(self.mgr["fatemi"]), inv)
        ch = central.propose_item_change(req(self.cm), inv, invoice_date=self.today, lines=[L(self.breast.pk, 1)],
                                         typed_amount=11_111)
        services.set_official_start(req(self.owner), True)
        with self.assertRaises(BusinessError):
            central.approve_change(req(self.mgr["fatemi"]), ch)
        inv.refresh_from_db()
        self.assertEqual((inv.amount, inv.current_lines().get().full_packs), (52030, 2))   # nothing changed


class LinesAndDebtTogetherTests(Base):
    def test_edit_send_back_and_correct_replaces_lines(self):
        self.price(self.breast)
        inv = self.sell()
        central.reject_invoice(req(self.mgr["fatemi"]), inv, "تعداد اشتباه")
        inv.refresh_from_db()
        self.assertEqual(inv.status, "needs_correction")
        inv = self.sell(inv=inv, lines=[L(self.breast.pk, 1)])
        self.assertEqual((inv.status, inv.amount, inv.computed_amount), ("pending", 24200, 24200))
        self.assertEqual(inv.current_lines().count(), 1)
        self.assertEqual(CentralInvoiceLine.objects.filter(invoice=inv).count(), 2)      # old line kept, superseded
        self.assertEqual(AuditLog.objects.filter(action="central_invoice.update", object_id=str(inv.pk)).count(), 1)

    def test_two_side_change_replaces_lines_and_amount_in_one_go(self):
        self.price(self.breast)
        inv = self.sell()
        central.confirm_invoice(req(self.mgr["fatemi"]), inv)
        ch = central.propose_item_change(req(self.cm), inv, invoice_date=self.today, lines=[L(self.breast.pk, 1)])
        self.assertEqual(self.debt(), 52030)                               # keeps counting until approved
        self.assertEqual(ch.computed_amount, 24200)
        self.login(self.mgr["fatemi"])
        page = self.client.get(reverse("central:invoice_detail", args=[self.loc.code, inv.pk])).content.decode()
        self.assertIn("کالاهای پیشنهادی", page)
        central.approve_change(req(self.mgr["fatemi"]), ch)
        inv.refresh_from_db()
        self.assertEqual((inv.amount, inv.computed_amount, self.debt()), (24200, 24200, 24200))
        self.assertEqual(inv.current_lines().get().full_packs, 1)

    def test_void_delete_restore_and_bulk_clear(self):
        self.price(self.breast)
        inv = self.sell(user=self.owner)                                    # confirmed
        self.assertEqual(self.debt(), 52030)
        self.assertTrue(od.can_delete(self.owner, inv))
        self.assertFalse(od.can_delete(self.cm, inv))
        batch = od.delete_record(req(self.owner), inv)
        inv.refresh_from_db()
        self.assertTrue(inv.is_void)
        self.assertEqual(self.debt(), 0)
        self.assertFalse(CentralInvoiceLine.live().filter(invoice=inv).exists())
        self.assertNotIn(inv.pk, [r["obj"].pk for r in central.ledger(self.loc) if r["kind"] == "invoice"])
        CentralInvoice.objects.filter(pk=inv.pk).update(created_side="central")   # also central's own list
        self.login(self.cm)
        r = self.client.get(reverse("office:branch", args=[self.loc.code]))
        self.assertNotIn(inv.pk, [i.pk for i in r.context["own"]])
        self.login(self.acct)
        r = self.client.get(reverse("accountant:invoices"))
        self.assertNotIn(inv.pk, [i.pk for i in r.context["invoices"]])
        od.restore(req(self.owner), batch)
        inv.refresh_from_db()
        self.assertEqual((inv.is_void, self.debt()), (False, 52030))
        self.assertTrue(CentralInvoiceLine.live().filter(invoice=inv).exists())
        self.assertTrue(DeletedRecord.objects.filter(batch=batch, restored_at__isnull=False).exists())
        # a plain (non-item) invoice is not «حذف مالک»-able (it keeps its own ابطال)
        plain = central.save_invoice(req(self.owner), location=self.loc, invoice=None, data={
            "invoice_date": self.today, "category": "other", "description": "x", "amount": 5, "note": "", "external_ref": ""})
        self.assertFalse(od.can_delete(self.owner, plain))
        # void by its side
        p = self.sell()
        central.void_invoice(req(self.cm), p, "اشتباه")
        p.refresh_from_db()
        self.assertTrue(p.is_void)
        # bulk clear of an unconfirmed item invoice
        q = self.sell()
        central.bulk_clear(req(self.owner), location=self.loc, ids=[q.pk])
        q.refresh_from_db()
        self.assertTrue(q.is_void)

    def test_branch_cannot_edit_item_invoice_lines(self):
        self.price(self.breast)
        inv = self.sell()
        central.confirm_invoice(req(self.mgr["fatemi"]), inv)
        with self.assertRaises(BusinessError):
            central.propose_change(req(self.mgr["fatemi"]), inv, {"amount": 1})
        self.login(self.mgr["fatemi"])
        r = self.client.get(reverse("central:invoice_edit", args=[self.loc.code, inv.pk]))
        self.assertEqual(r.status_code, 302)
        ch = central.propose_void(req(self.mgr["fatemi"]), inv, "اشتباه")     # a void proposal stays possible
        central.approve_change(req(self.cm), ch)
        inv.refresh_from_db()
        self.assertTrue(inv.is_void)
        self.assertEqual(self.debt(), 0)

    def test_atomic_failure_keeps_lines_and_amount(self):
        self.price(self.breast)
        inv = self.sell()
        with self.assertRaises(BusinessError):
            self.sell(inv=inv, lines=[L(self.breast.pk, 1), L(self.breast.pk, 2)])      # duplicate item
        inv.refresh_from_db()
        self.assertEqual((inv.amount, inv.current_lines().get().full_packs), (52030, 2))
        self.assertEqual(CentralInvoiceChange.objects.count(), 0)
