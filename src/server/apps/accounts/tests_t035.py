"""T-035: login lockout per username + IP; HSTS settings for check --deploy."""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditLog
from .models import LoginAttempt, Role, User
from .services import login_lock_minutes_left

PW = "Test-Only-Pass-9182"   # test database only
IP_A = "192.0.2.10"           # documentation addresses (RFC 5737), not real
IP_B = "198.51.100.20"


class LoginLockoutTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("t_owner", password=PW, role=Role.OWNER)

    def post(self, password, ip=IP_A, username="t_owner"):
        return self.client.post(reverse("accounts:login"), {"username": username, "password": password},
                                REMOTE_ADDR=ip)

    def fail(self, n, ip=IP_A, username="t_owner"):
        for _ in range(n):
            self.assertContains(self.post("wrong", ip, username), "نام کاربری یا رمز عبور درست نیست")

    def test_five_failures_lock_this_device_with_persian_message(self):
        self.fail(5)
        r = self.post(PW)
        self.assertContains(r, "متوقف شده است")
        self.assertContains(r, "15 دقیقه")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(AuditLog.objects.filter(action="auth.login_locked").exists())

    def test_four_failures_do_not_lock(self):
        self.fail(4)
        self.assertEqual(self.post(PW).status_code, 302)

    def test_owner_can_still_sign_in_from_another_device(self):
        self.fail(5, IP_A)
        self.assertContains(self.post(PW, IP_A), "متوقف شده است")
        self.client.logout()
        self.assertEqual(self.post(PW, IP_B).status_code, 302)      # other network → signed in
        self.assertIn("_auth_user_id", self.client.session)

    def test_other_user_on_same_ip_not_locked(self):
        User.objects.create_user("t_mgr", password=PW, role=Role.OWNER)
        self.fail(5, IP_A, "t_owner")
        self.assertEqual(self.post(PW, IP_A, "t_mgr").status_code, 302)

    def test_lock_ends_after_15_minutes_from_last_failure(self):
        self.fail(5)
        LoginAttempt.objects.update(created_at=timezone.now() - timedelta(minutes=14))
        self.assertEqual(login_lock_minutes_left("t_owner", IP_A), 1)
        LoginAttempt.objects.update(created_at=timezone.now() - timedelta(minutes=15, seconds=1))
        self.assertEqual(login_lock_minutes_left("t_owner", IP_A), 0)
        self.assertEqual(self.post(PW).status_code, 302)

    def test_attempts_while_locked_do_not_extend_the_lock(self):
        self.fail(5)
        n = LoginAttempt.objects.count()
        self.post("wrong")
        self.post(PW)
        self.assertEqual(LoginAttempt.objects.count(), n)

    def test_failures_spread_over_more_than_15_minutes_do_not_lock(self):
        self.fail(4)
        LoginAttempt.objects.update(created_at=timezone.now() - timedelta(minutes=20))
        self.fail(1)
        self.assertEqual(login_lock_minutes_left("t_owner", IP_A), 0)

    def test_success_resets_the_count(self):
        self.fail(4)
        self.assertEqual(self.post(PW).status_code, 302)
        self.client.logout()
        self.fail(4)
        self.assertEqual(self.post(PW).status_code, 302)

    def test_password_spraying_from_one_ip_is_locked(self):
        for i in range(20):
            self.post("wrong", IP_A, f"nobody{i}")
        self.assertGreater(login_lock_minutes_left("t_owner", IP_A), 0)
        self.assertEqual(login_lock_minutes_left("t_owner", IP_B), 0)


class DeploySettingsTests(TestCase):
    def test_hsts_settings_from_env(self):
        """Production settings in a fresh interpreter: W005/W021 gone, preload switchable from the env."""
        import os
        import secrets
        import subprocess
        import sys
        from django.conf import settings

        code = ("import django,os;os.environ.setdefault('DJANGO_SETTINGS_MODULE','dorin.settings');django.setup();"
                "from django.conf import settings as s;"
                "print(s.SECURE_HSTS_INCLUDE_SUBDOMAINS, s.SECURE_HSTS_PRELOAD, getattr(s,'SILENCED_SYSTEM_CHECKS',[]))")
        base = {**os.environ, "DORIN_ENV": "production", "DORIN_SECRET_KEY": secrets.token_urlsafe(50),
                "DORIN_DEBUG": "0", "DORIN_DB_ENGINE": "sqlite"}
        run = lambda extra: subprocess.run([sys.executable, "-c", code], env={**base, **extra}, cwd=settings.BASE_DIR,
                                           capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(run({}), "True False ['security.W021']")
        self.assertEqual(run({"DORIN_HSTS_PRELOAD": "1", "DORIN_HSTS_INCLUDE_SUBDOMAINS": "0"}), "False True []")
