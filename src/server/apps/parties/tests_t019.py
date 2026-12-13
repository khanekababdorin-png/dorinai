"""T-019 (owner 1405/09/22): merge duplicate supplier identities (data migration parties/0012). Invented data only.
The test database has no duplicates (they were owner-made rows in the dev DB), so each test first recreates the
pre-merge state and then runs the migration's forwards / backwards functions."""
import datetime
import importlib

from django.apps import apps as django_apps

from apps.branch.models import CashClosing, CashClosingPersonLine, PersonAccount
from apps.core.models import AuditLog
from apps.parties import services as parties
from apps.parties.models import Counterparty, CounterpartyEntry, CounterpartyOpening, PartyAccount
from .tests_t013_flow import BRANCHES, D, Base, req

MIG = importlib.import_module("apps.parties.migrations.0012_merge_duplicate_suppliers")
M = 1_000_000


class MergeTests(Base):
    def setUp(self):
        super().setUp()
        self.main = Counterparty.objects.get(name="آقای آرش")          # renamed by the migration
        self.main.name = "آقای ارش"                                     # back to the pre-merge state
        self.main.save()
        PersonAccount.objects.filter(counterparty=self.main).update(name="آقای ارش")
        self.fatemi = self.locs["fatemi"]
        o = req(self.owner)
        # the duplicate identity with a Fatemi account and real history
        self.dup = Counterparty.objects.create(name="آقای آرش")
        self.dacc = PartyAccount.objects.create(counterparty=self.dup, location=self.fatemi)
        parties.set_opening(o, acc=self.dacc, direction="we_owe", amount=1 * M, start_date=D, note="دفتر")
        parties.save_entry(o, acc=self.dacc, kind="invoice", entry_date=D, amount=M // 2, description="خرید")
        self.dpos = PersonAccount.objects.create(location=self.fatemi, name="آقای آرش", counterparty=self.dup,
                                                 account=self.dacc)
        c = CashClosing.objects.create(location=self.fatemi, business_date=D, shift=3, created_by=self.owner,
                                       auto_barat=False)
        CashClosingPersonLine.objects.create(closing=c, person=self.dpos, account=self.dacc, amount=M // 5,
                                             created_by=self.owner)
        self.mfat = PartyAccount.objects.get(counterparty=self.main, location=self.fatemi)

    def balances(self):
        return {(a.location.code if a.location_id else "central"): parties.account(a).balance
                for a in PartyAccount.objects.filter(counterparty=self.main).select_related("location")}

    def test_merge_moves_history_to_the_same_branch_and_reverses(self):
        main_before = self.balances()
        dup_balance = parties.account(self.dacc).balance
        self.assertEqual(dup_balance, 1_300_000)                           # 1,000,000 + 500,000 − 200,000
        MIG.forwards(django_apps, None)
        self.dup.refresh_from_db(); self.main.refresh_from_db(); self.dacc.refresh_from_db(); self.dpos.refresh_from_db()
        self.assertEqual(self.main.name, "آقای آرش")                       # clean name
        self.assertFalse(self.dup.is_active or self.dacc.is_active or self.dpos.is_active)   # deactivated, not deleted
        self.assertIn("ادغام‌شده", self.dup.name)
        after = self.balances()
        self.assertEqual(after["fatemi"], 1_300_000)                       # Fatemi only
        for code in ("central", "shahin", "shahrara"):                     # other accounts untouched
            self.assertEqual(after[code], main_before[code], code)
        self.assertEqual(CashClosingPersonLine.objects.get().person,
                         PersonAccount.objects.get(location=self.fatemi, counterparty=self.main))
        self.assertEqual(PersonAccount.objects.filter(location=self.fatemi, is_active=True,
                                                      counterparty__name__startswith="آقای آرش").count(), 1)
        self.assertTrue(AuditLog.objects.filter(action="counterparty.merge").exists())
        self.assertIn("آقای ارش", [h["old"] for h in parties.name_history(self.main)])
        # reverse: everything back where it was
        MIG.backwards(django_apps, None)
        self.dup.refresh_from_db(); self.main.refresh_from_db(); self.dacc.refresh_from_db(); self.dpos.refresh_from_db()
        self.assertEqual((self.dup.name, self.dup.is_active, self.main.name), ("آقای آرش", True, "آقای ارش"))
        self.assertTrue(self.dacc.is_active and self.dpos.is_active)
        self.assertEqual(parties.account(self.dacc).balance, dup_balance)
        self.assertEqual(self.balances(), main_before)
        self.assertEqual(CashClosingPersonLine.objects.get().person, self.dpos)

    def test_two_real_openings_stop_the_merge(self):
        parties.set_opening(req(self.owner), acc=self.mfat, direction="we_owe", amount=7 * M, start_date=D, note="x")
        with self.assertRaises(RuntimeError):
            MIG.forwards(django_apps, None)

    def test_t014a_zero_placeholder_is_superseded_not_deleted(self):
        CounterpartyOpening.objects.create(counterparty=self.main, account=self.mfat, direction="settled", amount=0,
                                           start_date=D, note=MIG.T014A_NOTE, created_by=self.owner)
        n = CounterpartyOpening.objects.count()
        MIG.forwards(django_apps, None)
        self.assertEqual(CounterpartyOpening.objects.count(), n)
        self.assertEqual(parties.account(self.mfat).balance, 1_300_000)
        MIG.backwards(django_apps, None)
        self.assertEqual(parties.account(self.mfat).balance, 0)           # placeholder current again

    def test_nothing_to_merge_is_a_no_op(self):
        self.dup.name = "شخص دیگر"
        self.dup.save()
        n = AuditLog.objects.filter(action="counterparty.merge").count()
        MIG.forwards(django_apps, None)
        self.assertEqual(AuditLog.objects.filter(action="counterparty.merge").count(), n)
        self.assertEqual(CounterpartyEntry.objects.filter(account=self.dacc).count(), 1)     # not moved


class MergePathsTests(MergeTests):
    """The paths the finance review asked for: central account with a barat; a POS that moves itself."""

    def test_central_row_with_barat_moves_with_payment_and_caps_stay(self):
        from apps.central import services as central
        from apps.central.models import CentralPayment
        from apps.parties.models import Barat
        dcentral = PartyAccount.objects.create(counterparty=self.dup, location=None)
        shahin = self.locs["shahin"]
        dpos_s = PersonAccount.objects.create(location=shahin, name="پوز تکراری", counterparty=self.dup, account=dcentral)
        c = CashClosing.objects.create(location=shahin, business_date=D, shift=3, created_by=self.owner, auto_barat=False)
        CashClosingPersonLine.objects.create(closing=c, person=dpos_s, account=dcentral, amount=3 * M,
                                             created_by=self.owner)
        b, _ = parties.create_barat(req(self.mgr["shahin"]), location=shahin, day=D, source_key=f"p:{c.pk}:{dpos_s.pk}",
                                    amount=2 * M, client_token="t019")
        debt = central.balance(shahin).balance
        mcentral = PartyAccount.objects.get(counterparty=self.main, location=None)
        main_central_paid = parties.account(mcentral).payments_all
        MIG.forwards(django_apps, None)
        mpos = PersonAccount.objects.get(location=shahin, counterparty=self.main, is_active=True)
        b.refresh_from_db()
        self.assertEqual((b.account, b.person), (mcentral, mpos))
        self.assertEqual(CentralPayment.objects.get(pk=b.central_payment_id).person, mpos)
        self.assertEqual(parties.account(mcentral).payments_all, main_central_paid + 3 * M)   # the row, once
        self.assertEqual(central.balance(shahin).balance, debt)                                 # unchanged
        src = next(s for s in central.sources_for_day(shahin, D, only_available=False) if s.person_id == mpos.pk)
        self.assertEqual((src.amount, src.used, src.remaining), (3 * M, 2 * M, 1 * M))         # cap consistent
        MIG.backwards(django_apps, None)
        b.refresh_from_db()
        self.assertEqual((b.account, b.person), (dcentral, dpos_s))
        self.assertEqual(central.balance(shahin).balance, debt)

    def test_pos_moves_itself_when_the_branch_has_no_main_pos(self):
        PersonAccount.objects.filter(location=self.fatemi, counterparty=self.main).delete()     # test setup only
        MIG.forwards(django_apps, None)
        self.dpos.refresh_from_db()
        self.assertEqual((self.dpos.counterparty, self.dpos.account, self.dpos.name, self.dpos.is_active),
                         (self.main, self.mfat, "آقای آرش", True))                 # same kind of account (branch)
        self.assertTrue(AuditLog.objects.filter(action="person.update", object_id=str(self.dpos.pk)).exists())
        MIG.backwards(django_apps, None)
        self.dpos.refresh_from_db()
        self.assertEqual((self.dpos.counterparty, self.dpos.account, self.dpos.name), (self.dup, self.dacc, "آقای آرش"))
