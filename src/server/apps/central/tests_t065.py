"""T-065 (owner, D-081, UI only — no business or money logic changed), all three branches + owner:
(1) «سوابق حساب» closed: ONE button at the very bottom of «حساب با مرکزی» opens the history;
(2) ONE «منتظر تأیید» button with the count of invoices waiting for MY confirmation; it opens them with تأیید /
    درخواست اصلاح (the other not-yet-confirmed ones read only);
(3) confirmed invoices as slim rows: items right, amount left, the date as a tab on top.
Invented test data only."""
from pathlib import Path

from django.conf import settings

from apps.core import jalali
from .models import CentralInvoice
from .tests import before_t107c
from .tests_t012 import Base

S = CentralInvoice.Status
STATIC = Path(settings.BASE_DIR) / "static"


class CentralPageTests(Base):
    def page(self, loc):
        return self.client.get(f"/branch/{loc.code}/central/").content.decode()

    def test_one_pending_button_with_count_then_confirmed_row(self):
        for loc in self.branches:
            self.central_create(loc, "1,000,000", ref="F-1")
            self.central_create(loc, "2,000,000", ref="F-2")
            self.login(self.mgr[loc.code])
            page = self.page(loc)
            box = page.split('<details class="pending-box" id="awaiting"', 1)[1].split("</details>", 1)[0]
            btn = box.split("<summary", 1)[1].split("</summary>", 1)[0]
            self.assertIn("منتظر تأیید", btn)
            self.assertIn(f">{jalali.to_fa_digits('2')}</span>", btn)            # count badge
            self.assertEqual(box.count("/confirm/"), 2, loc.code)
            self.assertEqual(box.count("/reject/"), 2, loc.code)
            self.assertNotIn("فاکتورهای ورودی از مرکزی</h2>", page)                # old sections merged
            self.assertNotIn('<section class="card" id="awaiting">', page)
            inv = CentralInvoice.objects.filter(location=loc).order_by("id").first()
            self.client.post(f"/branch/{loc.code}/central/invoices/{inv.pk}/confirm/")
            page = self.page(loc)
            btn = page.split('id="awaiting"', 1)[1].split("</summary>", 1)[0]
            self.assertIn(f">{jalali.to_fa_digits('1')}</span>", btn)
            # T-089 (owner): the confirmed invoice is a red card of the ONE timeline; the pending one stays neutral
            tl = page.split('<ol class="timeline"', 1)[1].split("</ol>", 1)[0]
            card = tl.split('class="tl tl--inv', 1)[1].split("</li>", 1)[0]
            self.assertIn(f"/invoices/{inv.pk}/", card)
            self.assertLess(card.index("tl__date"), card.index("tl__amt"))       # date tab first, amount last
            self.assertEqual(tl.count('class="tl tl--inv'), 1)
            self.assertEqual(tl.count('class="tl tl--wait'), 1)
            self.assertIn("منتظر تأیید", tl.split('class="tl tl--wait', 1)[1].split("</summary>", 1)[0])

    def test_zero_badge_and_branch_made_pending_read_only(self):
        loc = self.branches[0]
        self.login(self.mgr[loc.code])
        with before_t107c():
            r = self.client.post(f"/branch/{loc.code}/central/invoices/new/", {
                "invoice_date": self.d, "amount": "500,000", "category": CentralInvoice.Category.COLD, "description": "اقلام آزمون"})
        self.assertEqual(r.status_code, 302)
        inv = CentralInvoice.objects.get(location=loc)
        self.assertEqual((inv.status, inv.created_side), (S.PENDING, "branch"))     # waits for the central manager
        page = self.page(loc)
        btn = page.split('id="awaiting"', 1)[1].split("</summary>", 1)[0]
        self.assertIn("count-badge--zero", btn)
        box = page.split('id="awaiting"', 1)[1].split("</details>", 1)[0]
        other = box.split("تأییدنشده‌های دیگر", 1)[1]                           # read-only list is shown
        self.assertIn(f"/invoices/{inv.pk}/", other)
        self.assertNotIn("/confirm/", box)                                          # the creating side: no buttons
        self.assertNotIn("/reject/", box)
        self.login(self.owner)                                     # owner may confirm (can_review): buttons shown
        box = self.page(loc).split('id="awaiting"', 1)[1].split("</details>", 1)[0]
        self.assertIn(f"/invoices/{inv.pk}/confirm/", box)

    def test_history_is_one_button_at_the_very_bottom(self):
        # T-089 (owner): the history is ONE timeline section (id="timeline"), newest on top, for owner and managers
        for user in [self.owner] + [self.mgr[b.code] for b in self.branches]:
            self.login(user)
            loc = self.branches[0] if user == self.owner else user.location
            page = self.page(loc)
            self.assertEqual(page.count('id="timeline"'), 1)
            self.assertIn('<ol class="timeline"', page.split('id="timeline"', 1)[1])

    def test_owner_dashboard_link_opens_the_pending_box(self):
        js = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn('target.tagName === "DETAILS"', js)
        self.assertIn("details[data-keep-open]", js)
        css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
        for s in (".count-badge", ".pending-box", ".history-box"):
            self.assertIn(s, css)
