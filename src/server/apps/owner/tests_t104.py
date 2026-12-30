"""T-104 part 3 (owner): a non-owner's ✎ on a CONFIRMED central invoice becomes a proposal; a changed field that cannot
be part of the proposal is never dropped silently — the person is told which one, before (a note) and after saving."""
from apps.central.models import CentralInvoice, CentralInvoiceChange
from apps.warehouse.tests_t093a import Base
from . import record_edit as re_


class ProposalFieldsTests(Base):
    def setUp(self):
        super().setUp()
        self.inv = CentralInvoice.objects.create(location=self.br["shahin"], invoice_date=self.today, description="آزمون",
                                                 amount=1_000, status=CentralInvoice.Status.CONFIRMED,
                                                 created_side=CentralInvoice.Side.CENTRAL, created_by=self.owner)

    def copy(self, **changes):
        new = CentralInvoice.objects.get(pk=self.inv.pk)
        for k, v in changes.items():
            setattr(new, k, v)
        return new

    def test_each_field_outside_the_proposal_is_named(self):
        fields = [f for f in re_.editable_fields(CentralInvoice) if f not in CentralInvoiceChange.FIELDS]
        self.assertTrue(fields)
        for f in fields:
            with self.subTest(field=f):
                field = CentralInvoice._meta.get_field(f)
                old_v = getattr(self.inv, f)
                if isinstance(old_v, bool):
                    new_v = not old_v
                elif isinstance(old_v, int) or old_v is None and field.get_internal_type().endswith("IntegerField"):
                    new_v = (old_v or 0) + 7
                elif field.choices:
                    new_v = next(c for c, _ in field.choices if c != old_v)
                else:
                    new_v = (old_v or "") + "x"
                self.assertEqual(re_.proposal_dropped(self.inv, self.copy(**{f: new_v})), [str(field.verbose_name)])

    def test_proposal_fields_are_not_listed(self):
        self.assertEqual(re_.proposal_dropped(self.inv, self.copy(description="دیگر", amount=2_000)), [])

    def test_note_before_saving_only_for_a_non_owner_on_confirmed(self):
        mgr = self.mgr["shahin"]
        self.assertIn("فقط", re_.proposal_fields_note(mgr, self.inv))
        self.assertEqual(re_.proposal_fields_note(self.owner, self.inv), "")
        self.inv.status = CentralInvoice.Status.PENDING
        self.assertEqual(re_.proposal_fields_note(mgr, self.inv), "")
