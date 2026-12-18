"""T-056 (owner): date chip = only the date (no «امروز», no arrows, header = title + date only); cash report = ONE row
per inflow in the fixed order, extra inputs closed under their row. All 3 branches. Invented data only."""
import datetime

from apps.branch import cash
from apps.branch.models import CashFieldDef
from apps.core.templatetags.fa import jdate
from apps.parties.tests_t013_flow import BRANCHES, D, Base

R = CashFieldDef.Role


class DateChipTests(Base):
    def test_chip_is_only_the_date(self):
        for code in BRANCHES:
            self.login(self.mgr[code])
            for url in (f"/branch/{code}/cash/?date=1405/09/01", f"/branch/{code}/expenses/?date=1405/09/01"):
                page = self.client.get(url).content.decode()
                chip = page.split('class="datechip', 1)[1].split("</form>", 1)[0]
                self.assertIn('class="jdate datechip__in"', chip, url)
                self.assertNotIn("datechip__step", chip, url)             # no → / ← arrows
                self.assertNotIn("امروز", chip, url)                      # no «امروز» / «امروز نیست»
            page = self.client.get(f"/branch/{code}/expenses/").content.decode()
            head = page.split('class="page-head titlebar"', 1)[1].split("</div>", 1)[0]
            self.assertNotIn("btn", head)                                  # nothing else in the header

    def test_shown_date_never_breaks(self):
        self.assertEqual(jdate(datetime.date(2026, 12, 9)), "۱۸ آذر ۱۴۰۵")


class CashRowOrderTests(Base):
    ORDER = [R.POS, R.DEPOSIT, R.CASH, "branch", "central", R.RECEIVABLE_CREATED, R.RECEIVABLE_PAID]

    def test_fixed_order_one_row_per_inflow(self):
        for code in BRANCHES:
            grid = cash.cash_grid(self.locs[code], D)
            seen = []
            for row in grid.rows:
                k = row.group if row.kind in ("group", "person") else row.role
                rank = self.ORDER.index(k) if k in self.ORDER else len(self.ORDER)
                seen.append(rank)
            self.assertEqual(seen, sorted(seen), code)
            roles = [r.role for r in grid.rows if r.kind == "recv"]
            self.assertEqual(roles.count(R.RECEIVABLE_CREATED), 1, code)
            self.assertEqual(roles.count(R.RECEIVABLE_PAID), 1, code)

    def test_extra_inputs_closed_under_their_row(self):
        for code in BRANCHES:
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/cash/").content.decode()
            table = page.split('<table class="daygrid"', 1)[1].split(">", 1)[0]
            self.assertNotIn("data-open-rc", table, code)                  # «وجه مانده» lines closed by default
            self.assertNotIn("data-open-rp", table, code)
            self.assertIn('class="dg dg--new dg--new-rc is-editing dg-sub" data-sub="rc"', page, code)
            self.assertIn('data-dg-add="rc"', page, code)                  # opened from the «+» inside the row
            self.assertNotIn('scope="rowgroup"', page, code)               # no separate group header row
