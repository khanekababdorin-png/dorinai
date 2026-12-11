"""
Content of the public website (khanekababdorin.ir), managed by the owner (owner request 1405/09/21).

ONE controlled content source for the public site and the dashboard:
- SiteDraft   — the single working copy. Every change is saved here first; it never reaches the public site.
- SiteRelease — an immutable published version, created only when the owner explicitly chooses «انتشار در سایت».
                The public site is always built from the LATEST release (apps/website/services.export_release).
- SiteImage   — images uploaded by the owner for the site (private until a release uses them).

Content document (same shape in draft and release; prices are integers in rial, shown on the site in toman):
    {"site": {...}, "menu": {...}, "branches": {...}, "packs": {...},     # the site's own data/*.json files
     "texts":  {"<page>.<n>": {"orig": "<text in the source page>", "value": "<new text>"}},
     "images": {"<page>.img<n>": {"orig": "<src in the source page>", "value": "assets/img/u/<id>.<ext>"}}}
"""
from django.conf import settings
from django.db import models

USER = settings.AUTH_USER_MODEL


class SiteDraft(models.Model):
    content = models.JSONField()
    base_release = models.ForeignKey("SiteRelease", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)


class SiteRelease(models.Model):
    number = models.PositiveIntegerField(unique=True)
    content = models.JSONField()
    note = models.CharField("توضیح انتشار", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]


def _image_path(instance, filename):
    import os
    import uuid
    return f"website/{uuid.uuid4().hex}{os.path.splitext(filename)[1].lower()}"


class SiteImage(models.Model):
    file = models.FileField(upload_to=_image_path, max_length=255)
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=50)
    size = models.PositiveIntegerField()
    title = models.CharField("توضیح تصویر", max_length=200, blank=True)
    uploaded_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at", "-id"]

    @property
    def ext(self):
        return {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}.get(self.content_type, ".bin")

    @property
    def site_path(self):
        """The path the image has inside the public site."""
        return f"assets/img/u/{self.pk}{self.ext}"
