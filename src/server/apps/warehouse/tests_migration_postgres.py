"""PostgreSQL safety of migrations (server = PostgreSQL; SQLite does not show the problem).

A migration that writes rows in RunPython AND changes the schema can fail on PostgreSQL with «cannot CREATE INDEX …
because it has pending trigger events» (warehouse/0010 on the server). From warehouse/0010 on, any migration of our
apps that mixes RunPython with schema operations must contain SET CONSTRAINTS ALL IMMEDIATE. Better still: data and
schema changes in separate migrations (AGENTS.md). The migrations below are older than warehouse/0010 and exempt."""
import inspect
import sys

from django.db import migrations
from django.db.migrations.loader import MigrationLoader
from django.test import SimpleTestCase, TestCase

from apps.core.testing import data_editor

OLDER_EXEMPT = {
    ("accounts", "0005_t074_exit_access"),
    ("branch", "0007_full_shift_and_cash_source"),
    ("branch", "0008_main_sources"),
    ("branch", "0019_person_line_account"),
    ("branch", "0020_closing_void_covered_override"),
    ("central", "0012_t093a_line_purchase_price"),
    ("core", "0006_t049_pays_central_staff"),
    ("finance", "0005_t074_one_live_real_balance"),
    ("personnel", "0012_t058_role_history"),
    ("warehouse", "0005_t093g_item_groups"),
    ("warehouse", "0007_t094_branch_stock"),
    ("warehouse", "0008_t094_dishes"),
    ("warehouse", "0009_t094_pilot_open"),
}
MARK = "SET CONSTRAINTS ALL IMMEDIATE"


class DataEditorTests(TestCase):
    """T-111: the editor the tests hand to a data migration works like the real one, also where PostgreSQL is asked for."""
    def test_execute_is_there_and_runs(self):
        data_editor().execute("SELECT 1")

    def test_the_two_data_migrations_on_postgresql(self):
        from importlib import import_module
        from types import SimpleNamespace
        from django.apps import apps
        for name, fn in (("0010_t095_dishes", "starting_values"), ("0014_t099_dish_convert", "convert")):
            said = []
            editor = SimpleNamespace(connection=SimpleNamespace(vendor="postgresql"), execute=said.append)
            getattr(import_module(f"apps.warehouse.migrations.{name}"), fn)(apps, editor)
            self.assertEqual(said, [MARK], name)


class MixedMigrationPostgresTests(SimpleTestCase):
    def test_runpython_with_schema_ops_sets_constraints_immediate(self):
        loader = MigrationLoader(None, ignore_no_migrations=True)
        bad = []
        for key, mig in sorted(loader.disk_migrations.items()):
            if not mig.__module__.startswith("apps.") or key in OLDER_EXEMPT:
                continue
            ops = mig.operations
            has_python = any(isinstance(o, migrations.RunPython) for o in ops)
            has_schema = any(not isinstance(o, (migrations.RunPython, migrations.RunSQL)) for o in ops)
            if has_python and has_schema and MARK not in inspect.getsource(sys.modules[mig.__module__]):
                bad.append("%s/%s" % key)
        self.assertEqual(bad, [], "RunPython + schema operations without %s (PostgreSQL): %s" % (MARK, bad))

    def test_warehouse_0010_has_the_fix(self):
        loader = MigrationLoader(None, ignore_no_migrations=True)
        mig = loader.disk_migrations[("warehouse", "0010_t095_dishes")]
        self.assertIn(MARK, inspect.getsource(sys.modules[mig.__module__]))
