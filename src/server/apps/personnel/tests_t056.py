"""T-056 (owner): compact person panel — one single-line row per item, details on tap, a month selector instead of
the month arrows, no long explanations. All three branches. Invented test data only."""
from apps.personnel.tests import Base
from apps.personnel.tests_t047 import jd


class PersonPanelTests(Base):
    def test_compact_rows_and_month_selector(self):
        for code in self.locs:
            e = self.emp(code, hire_date=jd(1405, 7, 1))
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/personnel/{e.pk}/?month=1405/08").content.decode()
            pick = page.split('class="month-pick"', 1)[1].split("</form>", 1)[0]
            self.assertIn('<option value="1405/08" selected>آبان ۱۴۰۵</option>', pick, code)
            self.assertIn('<option value="1405/07">مهر ۱۴۰۵</option>', pick, code)     # back to the hire month
            self.assertNotIn('<option value="1405/06"', pick, code)
            self.assertNotIn("→ ماه قبل", page, code)
            self.assertNotIn("ماه بعد ←", page, code)
            for text in ("کارکرد", "آف / مرخصی", "غیبت", "مانده حقوق آبان ۱۴۰۵", 'class="pline'):
                self.assertIn(text, page, code)
            self.assertNotIn('class="formula"', page, code)               # the long explanation is gone
            self.assertNotIn("هر پرداخت یک هزینه روی همان کارت است", page, code)
