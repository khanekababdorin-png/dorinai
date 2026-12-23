"""T-009 (owner 1405/09/23): text messages from branch managers to the owner, on ALL THREE branches (shared code).
The manager sees only its own branch's messages and the owner's replies; the owner lists all, filters by branch,
marks read and replies; unread count in the owner menu; central manager has no access; create/read/reply audited."""
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch.services import BusinessError
from apps.branch.tests import PW
from apps.core.models import AuditLog, Location
from apps.files import services
from apps.files.models import Attachment, BranchMessage

BRANCHES = ("shahin", "shahrara", "fatemi")


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class MessageTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("t9_owner", password=PW, role=Role.OWNER)
        self.locs = {c: Location.objects.get(code=c) for c in BRANCHES}
        self.mgrs = {c: User.objects.create_user(f"t9_{c}", password=PW, role=Role.BRANCH_MANAGER, location=loc)
                     for c, loc in self.locs.items()}
        self.central = User.objects.create_user("t9_central", password=PW, role=Role.CENTRAL_MANAGER,
                                                location=Location.objects.get(code="central_kitchen"))

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"),
                                          {"username": user.username, "password": PW}).status_code, 302)

    def send(self, code, text, **extra):
        return self.client.post(f"/branch/{code}/files/messages/new/", {"text": text, **extra})

    def attachment(self, code, name="a.png"):
        return Attachment.objects.create(location=self.locs[code], file=f"{code}/x/{name}", original_name=name,
                                         content_type="image/png", size=10, created_by=self.mgrs[code])

    def test_each_branch_manager_sends_and_sees_only_own_messages(self):
        for code in BRANCHES:
            self.login(self.mgrs[code])
            page = self.client.get(f"/branch/{code}/files/").content.decode()
            # T-063 (owner): the «پیام به مالک» box is gone from the files page (UI only; the endpoint and data stay)
            self.assertNotIn("پیام به مالک", page, code)
            self.assertNotIn('name="text"', page, code)
            r = self.send(code, f"پیام آزمایشی {code}")
            self.assertEqual(r.status_code, 302, code)
            m = BranchMessage.objects.get(text=f"پیام آزمایشی {code}")
            self.assertEqual((m.location, m.created_by, m.kind, m.read_by_owner_at), (self.locs[code], self.mgrs[code], "text", None))
            self.assertTrue(AuditLog.objects.filter(action="message.create", object_id=str(m.pk)).exists())
        for code in BRANCHES:
            self.login(self.mgrs[code])
            page = self.client.get(f"/branch/{code}/files/").content.decode()
            for other in BRANCHES:
                self.assertNotIn(f"پیام آزمایشی {other}", page, (code, other))   # T-063: no message list on this page
                if other != code:
                    self.assertEqual(self.client.get(f"/branch/{other}/files/").status_code, 404)
                    self.assertEqual(self.send(other, "نفوذ").status_code, 404)
        self.assertFalse(BranchMessage.objects.filter(text="نفوذ").exists())

    def test_text_required_and_max_length(self):
        self.login(self.mgrs["shahrara"])
        self.assertEqual(self.send("shahrara", "   ").status_code, 200)
        self.assertEqual(self.send("shahrara", "x" * 2001).status_code, 200)
        self.assertFalse(BranchMessage.objects.exists())
        self.assertEqual(self.send("shahrara", "x" * 2000).status_code, 302)

    def test_attachment_must_be_own_branch(self):
        own, foreign = self.attachment("fatemi"), self.attachment("shahin")
        self.login(self.mgrs["fatemi"])
        self.assertEqual(self.send("fatemi", "با فایل", attachment=own.pk).status_code, 302)
        self.assertEqual(BranchMessage.objects.get(text="با فایل").attachment, own)
        self.assertEqual(self.send("fatemi", "فایل دیگران", attachment=foreign.pk).status_code, 200)   # not in the list
        self.assertFalse(BranchMessage.objects.filter(text="فایل دیگران").exists())
        with self.assertRaises(BusinessError):          # the service refuses too
            services.create_message(req(self.mgrs["fatemi"]), location=self.locs["fatemi"], text="x", attachment=foreign)

    def test_owner_lists_filters_marks_read_and_replies(self):
        for code in BRANCHES:
            services.create_message(req(self.mgrs[code]), location=self.locs[code], text=f"سلام از {code}")
        self.login(self.owner)
        nav = {i["label"] for i in self.client.get("/owner/").context["nav_items"]}
        self.assertIn("بیشتر (۳)", nav)               # T-086: the heading moved under «بیشتر»; the badge stays on the bar
        tabs = {i["label"] for i in self.client.get("/owner/messages/").context["owner_tabs"]}
        self.assertEqual(tabs, set())                 # T-087: «پیام‌ها» has one page only → no tab row
        page = self.client.get("/owner/messages/").content.decode()
        for code in BRANCHES:
            self.assertIn(f"سلام از {code}", page)
        self.assertLess(page.index("سلام از fatemi"), page.index("سلام از shahin"))   # newest first
        page = self.client.get("/owner/messages/?branch=shahrara").content.decode()
        self.assertIn("سلام از shahrara", page)
        self.assertNotIn("سلام از shahin", page)
        m = BranchMessage.objects.get(text="سلام از shahin")
        self.assertEqual(self.client.post(f"/owner/messages/{m.pk}/read/").status_code, 302)
        m.refresh_from_db()
        self.assertIsNotNone(m.read_by_owner_at)
        self.assertIn("بیشتر (۲)", {i["label"] for i in self.client.get("/owner/").context["nav_items"]})   # T-087
        m2 = BranchMessage.objects.get(text="سلام از fatemi")
        self.assertEqual(self.client.post(f"/owner/messages/{m2.pk}/reply/", {"reply": "دریافت شد"}).status_code, 302)
        m2.refresh_from_db()
        self.assertEqual((m2.owner_reply, m2.replied_by), ("دریافت شد", self.owner))
        self.assertIsNotNone(m2.owner_replied_at)
        self.assertIsNotNone(m2.read_by_owner_at)                   # a reply also marks it read
        self.assertTrue(AuditLog.objects.filter(action="message.reply", object_id=str(m2.pk)).exists())
        self.assertTrue(AuditLog.objects.filter(action="message.read", object_id=str(m.pk)).exists())
        # T-063 (owner): the message box (with the replies) is no longer on the branch files page; other branches never
        self.login(self.mgrs["fatemi"])
        self.assertNotIn("دریافت شد", self.client.get("/branch/fatemi/files/").content.decode())
        self.login(self.mgrs["shahin"])
        self.assertNotIn("دریافت شد", self.client.get("/branch/shahin/files/").content.decode())

    def test_owner_does_not_send_and_others_cannot_use_owner_pages(self):
        self.login(self.owner)
        page = self.client.get("/branch/shahin/files/").content.decode()
        self.assertNotIn('action="/branch/shahin/files/messages/new/"', page)
        self.assertEqual(self.send("shahin", "از طرف مالک").status_code, 404)
        self.assertFalse(BranchMessage.objects.exists())
        m = services.create_message(req(self.mgrs["shahin"]), location=self.locs["shahin"], text="x")
        for user in (self.mgrs["shahin"], self.central):
            self.login(user)
            code = 404 if user is self.central else 403      # T-012: central manager -> 404 on owner pages
            self.assertEqual(self.client.get("/owner/messages/").status_code, code)
            self.assertEqual(self.client.post(f"/owner/messages/{m.pk}/read/").status_code, code)
            self.assertEqual(self.client.post(f"/owner/messages/{m.pk}/reply/", {"reply": "x"}).status_code, code)
        for code in BRANCHES:                                        # central manager: no branch page either
            self.assertEqual(self.client.get(f"/branch/{code}/files/").status_code, 404)
        with self.assertRaises(BusinessError):
            services.reply_message(req(self.mgrs["shahin"]), m, "x")
        m.refresh_from_db()
        self.assertEqual((m.owner_reply, m.read_by_owner_at), ("", None))

    def test_messages_are_never_deleted(self):
        m = services.create_message(req(self.mgrs["shahin"]), location=self.locs["shahin"], text="ماندگار")
        from django.db.models import ProtectedError
        with self.assertRaises(ProtectedError):                      # its branch / author cannot be removed under it
            self.mgrs["shahin"].delete()
        self.assertTrue(BranchMessage.objects.filter(pk=m.pk).exists())
