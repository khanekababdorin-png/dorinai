"""T-093c part C (owner, D-111): messages between people, all three branches. Every pair of roles (allowed and refused),
also with a forged form and by direct address; who sees a message and its files; replies; the unread mark; the owner's
«همه‌ی پیام‌ها»; and the OLD messages (T-009), seen only by the owner as before. Invented data only."""
import re
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.models import ProtectedError
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch.services import BusinessError
from apps.branch.tests import PW
from apps.core.models import AuditLog, Location
from apps.core.templatetags.fa import jdatetime
from apps.files import messaging, services
from apps.files.models import BranchMessage, Message, MessageFile

BRANCHES = ("shahin", "shahrara", "fatemi")
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class MsgBase(TestCase):
    def setUp(self):
        mk = User.objects.create_user
        self.owner = mk("m_owner", password=PW, role=Role.OWNER)
        self.p1, self.p2 = (mk(f"m_partner{i}", password=PW, role=Role.PARTNER) for i in (1, 2))
        self.cm = mk("m_central", password=PW, role=Role.CENTRAL_MANAGER)
        self.acct = mk("m_acct", password=PW, role=Role.ACCOUNTANT)
        self.locs = {c: Location.objects.get(code=c) for c in BRANCHES}
        self.mgr = {c: mk(f"m_{c}", password=PW, role=Role.BRANCH_MANAGER, location=loc) for c, loc in self.locs.items()}
        self.everyone = [self.owner, self.p1, self.p2, self.cm, self.acct, *self.mgr.values()]

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"),
                                          {"username": user.username, "password": PW}).status_code, 302)

    def may(self, sender, to):
        """The owner's rule, written again here independently of the code."""
        if sender == to:
            return False
        s, t = sender.role, to.role
        if s in ("owner", "partner"):
            return True
        if s == "accountant":
            return t in ("owner", "branch_manager", "central_manager")      # T-110 part C (D-130)
        if s == "central_manager":
            return t in ("owner", "partner", "branch_manager")
        return t in ("owner", "partner", "central_manager")

    def body(self, url):
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200, url)
        return r.content.decode()


class RecipientRuleTests(MsgBase):
    def test_every_pair_of_people_in_the_list_and_by_a_forged_form(self):
        for s in self.everyone:
            self.login(s)
            page = self.body("/messages/new/").split("<main", 1)[1]
            for t in self.everyone:
                ok = self.may(s, t)
                self.assertEqual(f'value="{t.pk}"' in page, ok, (s.username, t.username))
                if not ok and t != s:
                    self.assertNotIn(t.username, page)
                n = Message.objects.count()
                r = self.client.post("/messages/new/", {"to": [t.pk], "text": f"{s.username}>{t.username}"})
                self.assertEqual((r.status_code, Message.objects.count() - n), (302, 1) if ok else (200, 0), (s, t))
                if not ok:
                    with self.assertRaises(BusinessError):
                        messaging.send(req(s), to=[t], text="x")
        # one refused person among allowed ones: nothing is sent
        self.login(self.mgr["shahin"])
        n = Message.objects.count()
        self.client.post("/messages/new/", {"to": [self.owner.pk, self.mgr["fatemi"].pk], "text": "x"})
        self.assertEqual(Message.objects.count(), n)

    def test_a_branch_manager_never_sees_another_branch(self):
        for code, m in self.mgr.items():
            self.login(m)
            page = self.body("/messages/new/").split("<main", 1)[1]
            for other in BRANCHES:
                if other != code:
                    self.assertNotIn(self.locs[other].name, page)
        # a message of central to several branches: a manager does not see the other recipients
        m = messaging.send(req(self.cm), to=self.mgr.values(), text="برای همه‌ی شعبه‌ها")
        self.login(self.mgr["shahin"])
        for url in ("/messages/", f"/messages/{m.pk}/"):
            page = self.body(url).split("<main", 1)[1]
            self.assertNotIn("m_fatemi", page)
            self.assertNotIn("m_shahrara", page)
        self.login(self.cm)
        self.assertIn("m_fatemi", self.body(f"/messages/{m.pk}/"))                 # the sender sees whom they chose

    def test_inactive_people_and_bad_input(self):
        User.objects.filter(pk=self.p2.pk).update(is_active=False)
        self.login(self.cm)
        self.assertNotIn(f'value="{self.p2.pk}"', self.body("/messages/new/"))
        for data in ({"to": [self.p2.pk], "text": "x"}, {"text": "x"}, {"to": [self.owner.pk], "text": "  "},
                     {"to": [self.owner.pk], "text": "x" * 2001}, {"to": ["abc"], "text": "x"}, {"to": [99999], "text": "x"}):
            self.assertEqual(self.client.post("/messages/new/", data).status_code, 200, data)
        self.assertFalse(Message.objects.exists())

    def test_signed_out_is_sent_to_login(self):
        m = messaging.send(req(self.cm), to=[self.owner], text="x")
        self.client.logout()
        for url in ("/messages/", "/messages/sent/", "/messages/all/", "/messages/new/", f"/messages/{m.pk}/"):
            self.assertIn("/accounts/login/", self.client.get(url)["Location"])


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="dorin-test-"))
class VisibilityTests(MsgBase):
    def test_only_sender_recipients_and_owner_see_text_and_files(self):
        pairs = [(self.mgr["shahin"], [self.p1, self.cm]), (self.cm, [self.mgr["fatemi"]]), (self.p1, [self.p2, self.acct]),
                 (self.acct, [self.owner]), (self.p2, [self.mgr["shahrara"], self.mgr["shahin"]]), (self.owner, [self.cm])]
        for i, (s, to) in enumerate(pairs):
            self.login(s)
            r = self.client.post("/messages/new/", {"to": [u.pk for u in to], "text": f"راز {i}",
                                                    "files": [SimpleUploadedFile("a.png", PNG), SimpleUploadedFile("b.png", PNG)]})
            self.assertEqual(r.status_code, 302)
            m = Message.objects.get(text=f"راز {i}")
            self.assertEqual(m.files.count(), 2)
            allowed = {s, self.owner, self.p1, self.p2, *to}       # T-100 (D-117): partners see every message
            for u in self.everyone:
                self.login(u)
                want = 200 if u in allowed else 404
                self.assertEqual(self.client.get(f"/messages/{m.pk}/").status_code, want, (i, u.username))
                for f in m.files.all():
                    r = self.client.get(f"/messages/file/{f.pk}/?inline=1")
                    self.assertEqual(r.status_code, want, (i, u.username))
                    if want == 200:
                        self.assertEqual(b"".join(r.streaming_content), PNG)
                        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
                for url in ("/messages/", "/messages/sent/"):
                    shown = f"راز {i}" in self.body(url)
                    self.assertEqual(shown, u in to if url == "/messages/" else u == s, (i, u.username, url))
                if u not in allowed or (u.is_partner and u not in to):     # a partner who only reads cannot reply
                    self.assertEqual(self.client.post(f"/messages/{m.pk}/", {"text": "نفوذ"}).status_code, 404)
        self.assertFalse(Message.objects.filter(text="نفوذ").exists())
        for code in BRANCHES:                                                     # never in a branch's file list
            self.login(self.mgr[code])
            self.assertNotIn("a.png", self.body(f"/branch/{code}/files/"))

    def test_owner_section_of_messages_between_others_without_unread_mark(self):
        between = messaging.send(req(self.cm), to=[self.p1], text="بین دیگران")
        messaging.send(req(self.cm), to=[self.owner, self.p1], text="برای خودم هم")
        self.login(self.owner)
        page = self.body("/messages/all/")
        self.assertIn("بین دیگران", page)
        self.assertNotIn("برای خودم هم", page)
        self.assertNotIn("msg-row--new", page)
        self.assertEqual(messaging.unread_count(self.owner), 1)                   # only the one sent to the owner
        detail = self.body(f"/messages/{between.pk}/")
        self.assertNotIn("<textarea", detail)                                     # the owner only looks
        self.assertEqual(self.client.post(f"/messages/{between.pk}/", {"text": "x"}).status_code, 404)
        self.assertEqual(messaging.unread_count(self.p1), 2)                      # looking never marks it read for others
        for u in self.everyone[1:]:
            self.login(u)
            if u.is_partner:                  # T-100 (D-117): partners see every message, without an unread mark
                # p1 got it (its own inbox); p2 reads it among the others' messages
                self.assertEqual("بین دیگران" in self.body("/messages/all/"), u != self.p1, u.username)
                self.assertIn("/messages/all/", self.body("/messages/"))
                continue
            self.assertIn(self.client.get("/messages/all/").status_code, (403, 404), u.username)
            self.assertNotIn("/messages/all/", self.body("/messages/"))
        self.assertEqual(messaging.unread_count(self.p1), 2)                      # partners looking changed nothing

    def test_no_text_about_who_else_can_read(self):
        messaging.send(req(self.cm), to=[self.p1], text="سلام")
        for u in self.everyone:
            self.login(u)
            for url in ("/messages/new/", "/messages/", "/messages/sent/"):
                page = self.body(url).split("<main", 1)[1].split("</main>", 1)[0]
                for bad in ("محرمانه", "فقط گیرنده", "مالک می‌بیند", "مالک هم", "خصوصی"):
                    self.assertNotIn(bad, page)

    def test_bad_file_sends_nothing(self):
        self.login(self.cm)
        for f in (SimpleUploadedFile("a.exe", b"MZ"), SimpleUploadedFile("a.png", b"not a png"), SimpleUploadedFile("a.png", b"")):
            r = self.client.post("/messages/new/", {"to": [self.owner.pk], "text": "x", "files": [SimpleUploadedFile("ok.png", PNG), f]})
            self.assertEqual(r.status_code, 200)
        r = self.client.post("/messages/new/", {"to": [self.owner.pk], "text": "x",
                                                "files": [SimpleUploadedFile(f"{i}.png", PNG) for i in range(6)]})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Message.objects.exists() or MessageFile.objects.exists())


class ReplyAndUnreadTests(MsgBase):
    def test_reply_goes_to_the_sender_only_and_unread_mark(self):
        m = messaging.send(req(self.p1), to=[self.mgr["fatemi"], self.acct, self.cm], text="سؤال")
        for u in (self.mgr["fatemi"], self.acct, self.cm):
            self.login(u)
            home = self.client.get("/", follow=True).content.decode()
            self.assertIn('aria-label="1 پیام تازه"', home, u.username)            # the mark on the dashboard
            self.assertIn("msg-row--new", self.body("/messages/"))
            self.assertIn("<textarea", self.body(f"/messages/{m.pk}/"))
            self.assertEqual(messaging.unread_count(u), 0)                        # opened = read
            self.assertNotIn("پیام تازه\"", self.client.get("/", follow=True).content.decode())
            r = self.client.post(f"/messages/{m.pk}/", {"text": f"پاسخ {u.username}"})
            self.assertEqual(r.status_code, 302)                                  # the accountant too: the partner wrote first
            a = Message.objects.get(text=f"پاسخ {u.username}")
            self.assertEqual([x.user for x in a.recipients.all()], [self.p1])
            self.assertEqual((a.reply_to, a.root), (m, m))
        self.assertEqual(messaging.unread_count(self.p1), 3)
        self.login(self.mgr["fatemi"])                                            # never another person's answer
        page = self.body(f"/messages/{m.pk}/")
        self.assertIn("پاسخ m_fatemi", page)
        self.assertNotIn("پاسخ m_central", page)
        self.login(self.p1)
        page = self.body(f"/messages/{m.pk}/")
        for name in ("m_fatemi", "m_acct", "m_central"):
            self.assertIn(f"پاسخ {name}", page)
        with self.assertRaises(BusinessError):                                    # no reply to one's own message
            messaging.reply(req(self.p1), m, text="x")
        self.assertTrue(AuditLog.objects.filter(action="message.reply", actor=self.acct).exists())

    def test_accountant_stays_view_only_elsewhere(self):
        self.login(self.acct)
        self.assertEqual(self.client.post("/branch/shahin/expenses/new/", {}).status_code, 403)
        self.assertEqual(self.client.get("/owner/messages/").status_code, 404)

    def test_messages_are_never_deleted(self):
        m = messaging.send(req(self.cm), to=[self.p1], text="ماندگار")
        for obj in (self.cm, self.p1, m):
            with self.assertRaises(ProtectedError):
                obj.delete()


class OldMessagesTests(MsgBase):
    def setUp(self):
        super().setUp()
        self.old = {c: BranchMessage.objects.create(location=self.locs[c], created_by=self.mgr[c], text=f"قدیمی {c}",
                                                    owner_reply="دریافت شد") for c in BRANCHES}

    def test_only_the_owner_sees_them_as_before(self):
        self.login(self.owner)
        page = self.body("/owner/messages/")
        for c in BRANCHES:
            self.assertIn(f"قدیمی {c}", page)
        self.assertNotIn("<textarea", page)                                       # look only; a new message instead
        page = self.body("/owner/messages/?branch=shahrara")
        self.assertNotIn("قدیمی shahin", page)
        self.assertIn("بیشتر (۳)", {i["label"] for i in self.client.get("/owner/").context["nav_items"]})
        self.assertEqual(self.client.post(f"/owner/messages/{self.old['shahin'].pk}/read/").status_code, 302)
        self.assertIn("بیشتر (۲)", {i["label"] for i in self.client.get("/owner/").context["nav_items"]})
        self.assertTrue(AuditLog.objects.filter(action="message.read").exists())
        for u in self.everyone[1:]:
            self.login(u)
            self.assertIn(self.client.get("/owner/messages/").status_code, (403, 404), u.username)
            self.assertIn(self.client.post(f"/owner/messages/{self.old['fatemi'].pk}/read/").status_code, (403, 404))
            for url in ("/messages/", "/messages/sent/"):
                self.assertNotIn("قدیمی", self.body(url))
            with self.assertRaises(BusinessError):
                services.mark_message_read(req(u), self.old["fatemi"])
        for c in BRANCHES:                                                        # no suggestion of an old text either
            self.login(self.mgr[c])
            self.assertNotIn("قدیمی", self.client.get(f"/branch/{c}/suggest/?field=message.text&q=قد").content.decode())
            self.assertEqual(self.client.post(f"/branch/{c}/files/messages/new/", {"text": "x"}).status_code, 404)


class SeenTests(MsgBase):
    """T-107c part 3 (owner, D-128): the sender sees «دیده شد» with the time, or «هنوز دیده نشده»."""

    def seen(self, sender, m):
        """(sent list, conversation) as the sender sees them; both pages say the same."""
        self.login(sender)
        cut = lambda page: re.findall(r'(?s)<span class="msg-seen">(.*?)</span>\s*(?:</a>|</li>)', page)
        a, b = cut(self.body("/messages/sent/")), cut(self.body(f"/messages/{m.pk}/"))
        self.assertEqual(a, b)
        self.assertEqual(len(a), 1)
        return a[0]

    def test_one_recipient_every_role(self):
        for sender, to in ((self.owner, self.cm), (self.p1, self.mgr["fatemi"]), (self.cm, self.mgr["shahin"]),
                           (self.mgr["shahrara"], self.cm), (self.acct, self.owner)):
            m = messaging.send(req(sender), to=[to], text=f"سلام {sender.username}")
            self.assertEqual(self.seen(sender, m).strip(), "هنوز دیده نشده")
            self.login(to)
            page = self.body(f"/messages/{m.pk}/")
            self.assertNotIn("msg-seen", page)                               # the receiver sees nothing of it
            at = m.recipients.get().read_at
            self.assertIn("دیده شد · " + jdatetime(at), self.seen(sender, m))
            self.login(to)
            self.body(f"/messages/{m.pk}/")
            self.assertEqual(m.recipients.get().read_at, at)                  # the first time stays

    def test_several_recipients_by_name(self):
        m = messaging.send(req(self.cm), to=[self.mgr["shahin"], self.mgr["fatemi"], self.p1], text="به چند نفر")
        self.login(self.mgr["fatemi"])
        self.assertNotIn("شاهین", self.body(f"/messages/{m.pk}/").split('class="msg-list"')[1])
        html = self.seen(self.cm, m)
        rows = dict(re.findall(r'<bdi dir="rtl">(.*?)</bdi>: (.*?)</span>', html + "</span>"))
        self.assertEqual(set(rows), {messaging.person_label(u) for u in (self.mgr["shahin"], self.mgr["fatemi"], self.p1)})
        for u in (self.mgr["shahin"], self.p1):
            self.assertEqual(rows[messaging.person_label(u)], "هنوز دیده نشده")
        self.assertIn("دیده شد", rows[messaging.person_label(self.mgr["fatemi"])])

    def test_a_reply_and_reading_by_the_owner_or_a_partner(self):
        m = messaging.send(req(self.cm), to=[self.mgr["shahin"]], text="سؤال")
        for u in (self.owner, self.p2):
            self.login(u)
            self.body("/messages/all/")
            self.assertNotIn("msg-seen", self.body(f"/messages/{m.pk}/") + self.body("/messages/all/"))
        self.assertEqual(self.seen(self.cm, m).strip(), "هنوز دیده نشده")
        self.login(self.mgr["shahin"])
        self.client.post(f"/messages/{m.pk}/", {"text": "جواب"})
        reply = Message.objects.get(text="جواب")
        page = self.body(f"/messages/{reply.pk}/")
        self.assertEqual(page.count('class="msg-seen"'), 1)                   # only under my own message
        self.assertIn("هنوز دیده نشده", page)
        self.login(self.cm)
        self.body(f"/messages/{reply.pk}/")
        self.login(self.mgr["shahin"])
        self.assertIn("دیده شد ·", self.body(f"/messages/{reply.pk}/"))
        self.assertEqual(messaging.seen(self.owner, reply), [])

    def test_the_list_needs_no_query_per_row(self):
        self.login(self.cm)
        counts = []
        for n in (1, 8):
            for i in range(n):
                messaging.send(req(self.cm), to=[self.mgr["shahin"], self.p1], text=f"x{n}{i}")
            with CaptureQueriesContext(connection) as q:
                self.body("/messages/sent/")
            counts.append(len(q))
        self.assertEqual(counts[0], counts[1])
