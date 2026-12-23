"""T-081 (owner, D-098): the last good copy of the website feed (host endpoint site-feed.php, contract
src/website/host-only/SITE-FEED-CONTRACT.md). Website data only — no money, no business record. The secret key is
NEVER stored here (it lives only in the server's .env)."""
from django.db import models


class SiteFeedState(models.Model):
    """ONE row (pk=1): when the feed was last asked / last answered, the last error code and the last good statistics."""
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=40, blank=True)          # a short code only, never a message or the key
    stats = models.JSONField(default=dict, blank=True)                 # the feed's «stats» object, validated
    comments_total = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "وضعیت دریافت از سایت"


class SiteComment(models.Model):
    """A customer comment from the website (text written by strangers — shown only as plain text)."""
    remote_id = models.PositiveIntegerField(unique=True)               # the feed's `id` (never changes)
    sent_at = models.DateTimeField(null=True, blank=True)              # the feed's `time` (Asia/Tehran)
    kind = models.CharField(max_length=20, blank=True)
    branch = models.CharField(max_length=100, blank=True)
    name = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    message = models.TextField()
    fetched_at = models.DateTimeField(auto_now_add=True)
    seen_at = models.DateTimeField(null=True, blank=True, db_index=True)   # set when the owner opens the comments

    class Meta:
        ordering = ["-remote_id"]
        verbose_name = "نظر سایت"
