"""T-101 PART C (owner, D-119): the automatic guard of «one event — one source record».

1. Every model with an amount, a quantity or a business date — and every record of the ✎ editor and of «حذف مالک» —
   is in apps.core.links_registry.LINKS with a decision (LIVE / SYNC / FIXED) and its reason; a new table without one
   fails here.
2. Every SYNC entry (a copy kept in step) names the table test that runs create, edit, date change, void and restore
   for it across the branches and compares all related figures; that test must exist."""
import importlib

from django.apps import apps
from django.db import models
from django.test import SimpleTestCase

from apps.core.links_registry import FIXED, FIXED_ON_PURPOSE, LINKS, LIVE, SYNC

MONEY_WORDS = ("amount", "price", "value", "salary", "qty", "cost", "packs", "bonus")

# SYNC model → the table test(s) that exercise every write path and compare the related figures afterwards
SYNC_TESTS = {
    "branch.cashclosing": ["apps.central.tests_t101.CashTests.test_every_cash_change_every_branch",
                           "apps.owner.tests_t101.ReportDateTests.test_moved_report_takes_its_customer_debts_and_payments"],
    "branch.cashclosingpersonline": ["apps.central.tests_t101.CashTests.test_every_cash_change_every_branch"],
    "branch.cashshortagealert": ["apps.branch.tests_t054"],
    "branch.expense": ["apps.central.tests_t101.SupplierDocumentTableTests.test_every_branch_role_and_path",
                       "apps.central.tests_t101.PlainPaymentTests",
                       "apps.owner.tests_t101.StaffPaymentTests"],
    "branch.receivable": ["apps.owner.tests_t101.ReportDateTests.test_moved_report_takes_its_customer_debts_and_payments"],
    "branch.receivablepayment": ["apps.owner.tests_t101.ReportDateTests"],
    "central.centralpayment": ["apps.central.tests_t101.OwnerPencilOnBaratAndPaymentTests",
                               "apps.central.tests_t101.SupplierDocumentTableTests.test_central_page_edit_and_void_follow_and_no_dead_end"],
    "parties.barat": ["apps.central.tests_t101.OwnerPencilOnBaratAndPaymentTests"],
    "personnel.employee": ["apps.owner.tests_t101.EmployeeRemoveTests"],
}


def _has_tracked_field(model):
    for f in model._meta.concrete_fields:
        if isinstance(f, models.DateTimeField):
            continue
        if isinstance(f, (models.DateField, models.DecimalField)):
            return True
        if (isinstance(f, models.IntegerField) and not f.primary_key and not f.is_relation
                and any(w in f.name for w in MONEY_WORDS)):
            return True
    return False


def _resolve(path):
    """Import `apps.x.tests_y[.Class[.method]]`; raises if any part is missing."""
    parts = path.split(".")
    for cut in range(len(parts), 1, -1):
        try:
            obj = importlib.import_module(".".join(parts[:cut]))
        except ImportError:
            continue
        for name in parts[cut:]:
            obj = getattr(obj, name)
        return obj
    raise ImportError(path)


class RegistryGuardTests(SimpleTestCase):
    def test_every_model_with_money_quantity_or_date_is_registered(self):
        missing = sorted(m._meta.label_lower for m in apps.get_models()
                         if m.__module__.startswith("apps.") and _has_tracked_field(m)
                         and m._meta.label_lower not in LINKS)
        self.assertEqual(missing, [], "add these models to apps/core/links_registry.py (LIVE / SYNC / FIXED + why)")

    def test_every_pencil_and_owner_delete_record_is_registered(self):
        from apps.owner import delete as od
        from apps.owner import record_edit as re_
        labels = {f"{a}.{m}".lower() for a, m in re_.REGISTRY.values()} | set(od.KINDS.values())
        self.assertEqual(sorted(labels - set(LINKS)), [])

    def test_entries_are_valid(self):
        for label, (kind, why) in LINKS.items():
            self.assertIn(kind, (LIVE, SYNC, FIXED), label)
            self.assertTrue(why.strip(), label)
            apps.get_model(label)                         # the model exists
        self.assertEqual(len(FIXED_ON_PURPOSE), 7)

    def test_every_sync_entry_has_its_table_test(self):
        syncs = {label for label, (kind, _) in LINKS.items() if kind == SYNC}
        self.assertEqual(sorted(syncs - set(SYNC_TESTS)), [], "a SYNC entry needs a table test in SYNC_TESTS")
        for label, paths in SYNC_TESTS.items():
            self.assertEqual(LINKS[label][0], SYNC, label)
            for p in paths:
                _resolve(p)                               # the named test really exists
