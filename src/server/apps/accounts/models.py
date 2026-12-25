"""Users and roles. There is no public sign-up: only the owner creates accounts."""
from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.db import models


class Role(models.TextChoices):
    OWNER = "owner", "مالک"
    BRANCH_MANAGER = "branch_manager", "مدیر شعبه"
    CENTRAL_MANAGER = "central_manager", "مدیر مرکزی"   # T-012: central dashboard (invoices to branches only)
    PARTNER = "partner", "شریک"     # T-059 (owner, D-071): manager of ALL branches + central manager; never owner pages
    ACCOUNTANT = "accountant", "حسابدار"   # T-077 (owner, D-097): VIEW ONLY, 3 branches + central; exits only as a total


class ExitAccess(models.TextChoices):
    """T-074 (owner, D-093): a branch manager's access to «خروج‌ها» (owner / partner: always every exit). The rule that
    reads it: apps.finance.services.exit_scope."""
    FULL = "full", "همه‌ی خروج‌ها، جدا جدا"
    OWN = "own", "فقط خروج خودش (بقیه فقط جمع «خروج درین»)"
    NONE = "none", "هیچ خروجی نمی‌بیند و ثبت نمی‌کند"


class User(AbstractUser):
    role = models.CharField("نقش", max_length=32, choices=Role.choices)
    # T-074 (owner, D-093): set by the owner in the user form; only used for a branch manager
    exit_access = models.CharField("دسترسی خروج‌ها", max_length=8, choices=ExitAccess.choices, default=ExitAccess.NONE)
    exit_letter = models.CharField("خروج خودش", max_length=1, blank=True, default="")
    location = models.ForeignKey("core.Location", verbose_name="شعبه", null=True, blank=True,
                                 on_delete=models.PROTECT, related_name="users")
    display_name = models.CharField("نام نمایشی", max_length=100, blank=True)
    # T-092b (owner): the CENTRAL counterparty accounts whose current debt this branch manager may see (name + debt
    # only) where they pay central's counterparties. Default none; only the owner sets it (user form). The rule that
    # reads it: apps.parties.services.manager_central_debts.
    central_debt_accounts = models.ManyToManyField("parties.PartyAccount", blank=True, related_name="debt_viewers",
                                                   verbose_name="بدهی مرکزی قابل دیدن",
                                                   limit_choices_to={"location__isnull": True})
    # T-024: last request time (updated at most once a minute by LastSeenMiddleware); owner sees who is online
    last_seen = models.DateTimeField("آخرین فعالیت", null=True, blank=True)

    objects = UserManager()

    class Meta:
        verbose_name = "کاربر"
        constraints = [
            models.CheckConstraint(
                name="branch_manager_has_location",
                condition=~models.Q(role="branch_manager") | models.Q(location__isnull=False),
            ),
        ]

    def clean(self):
        super().clean()
        if self.role == Role.BRANCH_MANAGER and not self.location_id:
            raise ValidationError({"location": "برای مدیر شعبه، انتخاب شعبه الزامی است."})
        if self.role != Role.BRANCH_MANAGER:
            self.location = None

    @property
    def is_owner(self):
        return self.is_active and self.role == Role.OWNER

    @property
    def is_branch_manager(self):
        return self.is_active and self.role == Role.BRANCH_MANAGER

    @property
    def is_partner(self):
        """T-059 (owner, D-071): EXACTLY the branch manager's rights in every branch (Shahrara, Fatemi, Shahin) and the
        central manager's on the central side; no owner page, alert, user management or owner-only action."""
        return self.is_active and self.role == Role.PARTNER

    @property
    def is_accountant(self):
        """T-077 (owner, D-097): VIEW ONLY of the 3 branches and Central (cash reports, cards, expenses, exits as ONE
        total, counterparty debts, central invoices). Never writes anything: accounts.middleware.AccountantGuard refuses
        every change and every page outside ACCOUNTANT_PAGES on the server; can_write_location is always False."""
        return self.is_active and self.role == Role.ACCOUNTANT

    @property
    def sees_shortage_alerts(self):
        """T-066 (owner, D-085): THE ONE rule for the old shortage alerts — «هشدار کسری صندوق» (D-065), «هشدار کسری
        کارت» (D-073) and the green colour of the month strip: owner and partners only. A shortage is red for every role
        that sees it (T-093c, D-111). Display only — no figure, threshold or owner alert changes."""
        return self.is_owner or self.is_partner

    def manages_branch(self, location) -> bool:
        """T-059: the branch's own manager, or a partner (every branch). THE ONE «manager of this branch» test."""
        if location is None or location.kind != location.Kind.BRANCH:
            return False
        return (self.is_branch_manager and self.location_id == location.id) or self.is_partner

    @property
    def acts_central(self) -> bool:
        """T-059: acting as the CENTRAL side now — the central manager, or a partner on a central-office page
        (permissions.central_office_required sets `acting_as`)."""
        return self.is_central_manager or (self.is_partner and getattr(self, "acting_as", "") == "central")

    @property
    def is_central_manager(self):
        """T-012: the central manager's dashboard (central invoices of every branch; no balances)."""
        return self.is_active and self.role == Role.CENTRAL_MANAGER

    ONLINE_MINUTES = 5

    @property
    def is_online(self):
        """T-024: active in the last ONLINE_MINUTES minutes (and signed in at least once)."""
        from datetime import timedelta
        from django.utils import timezone
        return bool(self.last_seen and self.last_seen >= timezone.now() - timedelta(minutes=self.ONLINE_MINUTES))

    @property
    def label(self):
        return self.display_name or self.username

    def can_view_location(self, location) -> bool:
        if not self.is_active:
            return False
        if self.role == Role.OWNER:
            return True
        if self.role == Role.CENTRAL_MANAGER:          # T-049 (D-058): the central kitchen's own pages (personnel)
            return location.kind == location.Kind.KITCHEN
        if self.role in (Role.PARTNER, Role.ACCOUNTANT):   # T-059 (D-071) / T-077 (D-097, view only)
            return location.kind in (location.Kind.BRANCH, location.Kind.KITCHEN)
        return self.role == Role.BRANCH_MANAGER and self.location_id == location.id

    def can_write_location(self, location) -> bool:
        """The owner may create/edit/void in every branch (no date limit); a branch manager only in their own
        branch, within the edit window (apps/branch/services.py → can_edit_day). The central manager: never in a branch;
        T-049 (D-058): the central kitchen (its personnel), within the same edit window."""
        if self.is_owner:
            return True
        if self.is_central_manager:
            return location.kind == location.Kind.KITCHEN
        if self.is_partner:                            # T-059 (D-071): as each branch's manager / the central manager
            return location.kind in (location.Kind.BRANCH, location.Kind.KITCHEN)
        return self.is_branch_manager and self.location_id == location.id


class LoginAttempt(models.Model):
    """Used for brute-force protection. Successful and failed logins are also in the audit log."""
    username = models.CharField(max_length=150, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True, db_index=True)
    success = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
