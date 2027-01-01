"""Core shared models: business locations and the append-only audit log."""
from django.conf import settings
from django.db import models


class Location(models.Model):
    """A business location (branch or central kitchen). Every branch-level record points to one."""

    class Kind(models.TextChoices):
        BRANCH = "branch", "شعبه"
        KITCHEN = "kitchen", "آشپزخانه مرکزی"

    code = models.SlugField("کد", max_length=32, unique=True)
    name = models.CharField("نام", max_length=100)
    kind = models.CharField("نوع", max_length=16, choices=Kind.choices)
    sort_order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)
    # True when the branch-manager dashboard (expenses + cash closing) is in operation for this branch.
    branch_ops_enabled = models.BooleanField("داشبورد شعبه فعال", default=False)
    # «خروج» titles this branch may use, as letters of apps.finance.SourceExit.Title in display order
    # (owner 1405/09/23: شاهین AFMO، شهرآرا AFM، فاطمی AFMH). Configuration only; the exit logic is shared.
    exit_titles = models.CharField("عنوان‌های خروج", max_length=16, blank=True, default="")
    # T-049 (owner, D-058): this branch's cards may pay CENTRAL staff (مساعده / تسویه حقوق) — such a payment also lowers
    # the branch's debt to central. Configuration only (فاطمی = True by migration); the logic is shared (D-023).
    pays_central_staff = models.BooleanField("پرداخت به پرسنل مرکزی", default=False)

    class Meta:
        ordering = ["sort_order", "id"]
        verbose_name = "محل"

    def __str__(self):
        return self.name


class AuditLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionError("Audit log is append-only.")

    def delete(self):
        raise PermissionError("Audit log is append-only.")


class AuditLog(models.Model):
    """Append-only record of every important action. Never edited or deleted by the application."""

    created_at = models.DateTimeField("زمان", auto_now_add=True, db_index=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                              on_delete=models.PROTECT, related_name="+")
    actor_username = models.CharField(max_length=150, blank=True)   # snapshot, survives renames
    # T-059 (owner, D-071): the actor's role AT THAT TIME (manager vs partner), a snapshot like the username
    actor_role = models.CharField("نقش کاربر", max_length=32, blank=True)

    ROLE_LABELS = {"owner": "مالک", "branch_manager": "مدیر شعبه", "central_manager": "مدیر مرکزی", "partner": "شریک"}

    @property
    def actor_role_label(self):
        """T-093c: for a role held by one person who has a display name the name (shown next to it) is enough: ""."""
        from apps.core.names import named_now
        label = self.ROLE_LABELS.get(self.actor_role, "")
        return label if named_now(label) == label else ""
    action = models.CharField("عملیات", max_length=64, db_index=True)
    object_type = models.CharField(max_length=64, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    location = models.ForeignKey(Location, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    summary = models.CharField("شرح", max_length=300, blank=True)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionError("Audit log is append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Audit log is append-only.")


class WarningDetail(models.Model):
    """T-111 (owner, request 38): what stood on the screen when a record was saved in spite of a warning — what was
    entered (`record`, see apps.owner.warned.describe) and the figures behind every warning (`facts`, in the order of the
    log line's codes). Read ONLY by the owner's page «ثبت با وجود هشدار»; the edit log itself (read by other roles too)
    keeps its sentences without hidden figures. Written once with its log line; no calculation reads it."""
    log = models.OneToOneField(AuditLog, on_delete=models.PROTECT, related_name="warning_detail")
    record = models.JSONField(default=dict)
    facts = models.JSONField(default=list)

    class Meta:
        verbose_name = "جزئیات هشدار ثبت‌شده"


class DeletedRecord(models.Model):
    """T-090 (owner, D-106): «حذف مالک». One row per record the owner deleted (the chosen record and every record that
    goes with it, e.g. an expense + its central payment + its barat), grouped by `batch`. The records themselves stay in
    the database, VOIDED (so no total counts them); this row only hides them from every list
    (apps.core.deleted.hide_deleted). Restore («برگشت») = the owner un-voids the whole batch and sets `restored_at`.
    Never deleted; every delete / restore also has its AuditLog entry."""
    batch = models.CharField(max_length=32, db_index=True)
    model = models.CharField(max_length=64, db_index=True)       # model label, e.g. "branch.expense"
    object_id = models.BigIntegerField(db_index=True)
    main = models.BooleanField(default=False)                     # the record the owner chose (others go with it)
    summary = models.CharField(max_length=300, blank=True)        # date — amount — description (for the restore list)
    location = models.ForeignKey(Location, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    deleted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    deleted_at = models.DateTimeField(auto_now_add=True)
    restored_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+")
    restored_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-deleted_at", "-id"]
        indexes = [models.Index(fields=["model", "object_id"], name="deleted_record_obj")]


class AppSetting(models.Model):
    """T-107a / T-107b (D-126, D-127): one small value per key for the whole group (no branch code). Written only by the
    function that owns the key; read live. Keys: see apps/core/appsettings.py."""
    key = models.CharField(max_length=60, unique=True)
    value = models.CharField(max_length=200)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="+")

    class Meta:
        verbose_name = "تنظیم"
        verbose_name_plural = "تنظیم‌ها"

    def __str__(self):
        return self.key

    def snapshot(self):
        return {"key": self.key, "value": self.value}
