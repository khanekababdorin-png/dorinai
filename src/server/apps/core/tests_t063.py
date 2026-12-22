"""T-063 (owner, UI only — no business or money logic changed), all three branches + central + owner:
(1) files: an image opens in the in-page viewer (a[data-viewer]; ✕ / back / Esc / tap outside close it in app.js),
    a PDF still opens in the device's own viewer in a new tab;
(2) pull-to-refresh at the top of a page (app.js; not inside forms, not while scrolled, not with unsaved data);
(3) month-to-date strip: the allowed total («مجاز») is not shown; the colour / alerts are unchanged;
(4) header: branch / dashboard name and the user's name on the right, wordmark + version in the centre, no logo and
    no «سامانه مدیریت»;
(5) files page: the «پیام به مالک» box is gone (stored messages stay; the owner's page still lists them).
Invented test data only."""
from pathlib import Path

from django.conf import settings

from apps.branch.models import ShortageAllowance
from apps.core import jalali
from apps.core.version import app_version_label
from apps.files.models import Attachment, BranchMessage
from apps.finance.tests_t060 import M1, M3, OPENING, MtdBase
from apps.parties.tests_t013_flow import BRANCHES

STATIC = Path(settings.BASE_DIR) / "static"


class HeaderTests(MtdBase):
    def test_header_layout_every_role(self):
        # (Superseded 1405/10/01 (2026-12-22), T-072 owner: no dashboard title («داشبورد مالک» / «داشبورد مرکزی»); the
        #  user's name comes first, the version under it, then the branch name (managers); no clock time.)
        cases = [(self.owner, None), (self.cm, None)]
        cases += [(self.mgr[c], f"شعبه {self.locs[c].name}") for c in BRANCHES]
        for user, ctx in cases:
            self.login(user)
            page = self.client.get("/", follow=True).content.decode()
            who = page.split('<div class="topbar__who">', 1)[1].split("</div>", 1)[0]
            self.assertNotIn("داشبورد", who, user.username)
            if ctx:
                self.assertIn(f'<span class="topbar__ctx">{ctx}</span>', who, user.username)
            self.assertIn(f'<span class="topbar__name">{user.label}</span>', who, user.username)
            self.assertLess(who.index("topbar__name"), who.index("ver-badge"))
            header = page.split('<header class="topbar">', 1)[1].split("</header>", 1)[0]
            self.assertIn("img/logo-nastaliq.png", header)
            self.assertIn('alt="خانه کباب دُرین"', header)
            self.assertIn(f'<span class="ver-badge">{app_version_label()}</span>', header)
            self.assertNotIn("img/logo.jpg", header)
            self.assertNotIn("سامانه مدیریت", header)
            # right block first (RTL = right), then the centre brand, then clock and buttons
            self.assertLess(header.index("topbar__who"), header.index('class="brand"'))
            self.assertLess(header.index('class="brand"'), header.index("topbar__side"))


class FilesPageTests(MtdBase):
    def att(self, code, name, ctype):
        return Attachment.objects.create(location=self.locs[code], file=f"{code}/x/{name}", original_name=name,
                                         content_type=ctype, size=10, created_by=self.mgr[code])

    def test_image_opens_in_viewer_pdf_in_new_tab_and_no_message_box(self):
        for code in BRANCHES:
            img, pdf = self.att(code, f"{code}.png", "image/png"), self.att(code, f"{code}.pdf", "application/pdf")
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/files/").content.decode()
            self.assertIn(f'href="/branch/{code}/files/{img.pk}/?inline=1" target="_blank" rel="noopener" '
                          f'data-viewer="{code}.png"', page)
            self.assertIn(f'href="/branch/{code}/files/{pdf.pk}/?inline=1" target="_blank" rel="noopener">', page)
            self.assertNotIn("پیام به مالک", page)
            self.assertNotIn('id="messages"', page)

    def test_stored_messages_stay_and_owner_sees_image_in_viewer(self):
        img = self.att("shahrara", "m.png", "image/png")
        BranchMessage.objects.create(location=self.locs["shahrara"], created_by=self.mgr["shahrara"],
                                     text="پیام قبلی آزمون", attachment=img)
        self.login(self.owner)
        page = self.client.get("/owner/messages/").content.decode()
        self.assertIn("پیام قبلی آزمون", page)
        self.assertIn('data-viewer="m.png"', page)

    def test_viewer_and_pull_to_refresh_are_in_the_script(self):
        js = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
        css = (STATIC / "css" / "app.css").read_text(encoding="utf-8")
        for s in ('a[data-viewer]', 'history.pushState({ viewer: true }', '"popstate"', '"Escape"',
                  '"touchstart"', "window.location.reload()", 't.closest("form")', "dirtyForm", "data-no-ptr"):
            self.assertIn(s, js)
        for s in (".viewer__close", ".ptr", "overscroll-behavior-y: contain"):
            self.assertIn(s, css)

    def test_page_answering_a_form_submit_has_no_pull_to_refresh(self):
        """finance-reviewer WARN: a reload of a POST answer would offer to send the form again (possible double save)."""
        self.login(self.mgr["shahin"])
        self.assertNotIn("data-no-ptr", self.client.get("/branch/shahin/files/").content.decode())
        r = self.client.post("/branch/shahin/files/", {"title": "بدون فایل"})      # invalid: page shown again
        self.assertEqual(r.status_code, 200)
        self.assertIn("data-no-ptr", r.content.decode())


class StripNoAllowedTotalTests(MtdBase):
    def test_strip_hides_allowed_total_alert_unchanged(self):
        for code in BRANCHES:
            src = self.card(code)
            ShortageAllowance.objects.create(location=self.locs[code], source=src, amount=500_000)   # × 3 = 1,500,000
            self.real(code, src, M1, OPENING - 1_000_000)
            msgs = self.real(code, src, M3, OPENING - 2_000_000)               # cumulative 2,000,000 > 1,500,000
            # T-066 (D-085): the manager gets no warning and no red / green colour any more
            self.assertFalse(any("هشدار کسری کارت" in m for m in msgs), msgs)
            page = self.client.get(f"/branch/{code}/cards/{src.pk}/?date={jalali.format_input(M3)}").content.decode()
            strip = page.split('<section class="mtd"', 1)[1].split("</section>", 1)[0]
            self.assertNotIn("mtd__cell--bad", strip)
            self.assertNotIn("مجاز", strip)
        self.login(self.owner)
        page = self.client.get(f"/owner/?date={jalali.format_input(M3)}").content.decode()
        strip = page.split('<section class="mtd mtd--owner"', 1)[1].split("</section>", 1)[0]
        self.assertEqual(strip.count("mtd__cell--bad"), len(BRANCHES))
        self.assertNotIn("مجاز", strip)
        self.assertIn("کسری تجمعی کارت‌ها", page)                             # owner alert unchanged (shows its allowance)
