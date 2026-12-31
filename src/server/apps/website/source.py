"""The source of the public site (src/website): read only. Nothing in the app ever writes there."""
import fnmatch
import hashlib
import json
import re
from pathlib import Path

from django.conf import settings

DATA_NAMES = ("site", "menu", "branches", "packs")
PAGE_LABELS = {"index": "صفحه اصلی", "menu": "منو", "vip": "پک‌های VIP", "branches": "شعب", "order": "ثبت سفارش",
               "rice": "مواد اولیه", "about": "درباره ما", "reviews": "ثبت نظرات", "404": "صفحه‌ی پیدا نشد"}
# Files that belong to the live host and must never be replaced by a release package: the reviews form (submit.php),
# the review inbox (inbox.php), the visit counter (track.php) and the host configuration (.htaccess). The messages
# they store live outside the site folder on the host (dorin-messages/) and are never part of a package either.
HOST_ONLY_PATTERNS = ("*.php", ".htaccess", ".user.ini", "dorin-messages")
# Owner (follow-up after T-049): working files of the website sessions — screenshots (.shots/), the session
# instructions (CLAUDE.md) and earlier upload packages (upload-ready/) — are never exported, zipped or served.
# T-081 (owner, D-098): + «host-only» — host PHP (site-feed.php) and its contract live ONLY in src/website/host-only/
# and that folder is never exported, zipped or served by the preview (the owner uploads site-feed.php by hand).
# T-108: + the local settings of the website sessions (.claude, .gitignore) — they were never part of the site.
DEV_ONLY_PATTERNS = (".shots", "CLAUDE.md", "upload-ready", "host-only", ".claude", ".gitignore")
EXPORT_EXCLUDE = HOST_ONLY_PATTERNS + DEV_ONLY_PATTERNS


def excluded(rel: Path) -> bool:
    """True when any part of the path (a folder or the file) matches EXPORT_EXCLUDE."""
    return any(fnmatch.fnmatch(part, p) for part in rel.parts for p in EXPORT_EXCLUDE)


def source_dir() -> Path:
    return Path(settings.WEBSITE_SOURCE_DIR)


def source_ready() -> bool:
    """T-029: the source folder with its data/*.json exists (on the server it is copied by dorin-update)."""
    d = source_dir()
    return all((d / "data" / f"{name}.json").is_file() for name in DATA_NAMES)


def pages():
    """Source pages that have editable content (those with a <main>)."""
    out = [p.stem for p in sorted(source_dir().glob("*.html")) if "<main" in p.read_text(encoding="utf-8")]
    order = list(PAGE_LABELS)
    return sorted(out, key=lambda s: order.index(s) if s in order else 99)


def source_html(page: str) -> str:
    return (source_dir() / f"{page}.html").read_text(encoding="utf-8")


def source_json(name: str):
    return json.loads((source_dir() / "data" / f"{name}.json").read_text(encoding="utf-8"))


def source_file(path: str):
    """A file of the public site inside the source folder, or None (outside, missing, host-only or dev-only)."""
    root = source_dir().resolve()
    f = (root / path).resolve()
    if root not in f.parents or not f.is_file() or excluded(f.relative_to(root)):
        return None
    return f


def is_source_image(path) -> bool:
    return bool(re.fullmatch(r"assets/(?:img|video)/[^?#]+\.(?:jpe?g|png|webp)", str(path or ""))) \
        and source_file(path) is not None


# Raise it when the BUILDER of the site changes, so packages made by an older version are rebuilt at the next download.
BUILD_VERSION = "T-108"


def fingerprint() -> str:
    """Changes whenever a public file of the source, or the builder itself, changes."""
    root, h = source_dir(), hashlib.sha256(BUILD_VERSION.encode())
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root)
        if f.is_file() and not excluded(rel):
            h.update(rel.as_posix().encode("utf-8") + b"\0" + hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()
