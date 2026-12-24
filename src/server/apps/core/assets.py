"""T-041 (owner): cache-busting for the app's CSS/JS. Every asset URL carries ?v=<short content hash>, and the service
worker's cache name carries the same hash, so a deploy that changes a static file always loads fresh on every phone
(the browser sees a new sw.js, installs it and deletes the old cache). In production the file names are also hashed by
whitenoise; the query string is harmless there."""
import hashlib
from functools import lru_cache

from django.conf import settings
from django.contrib.staticfiles import finders
from django.templatetags.static import static

BUSTED = ("css/app.css", "js/app.js", "css/home.css", "js/home.js")      # T-084: the home page's own files


@lru_cache(maxsize=None)
def file_hash(path):
    """First 10 hex chars of the file's SHA-256; "0" when the file cannot be found."""
    found = finders.find(path)
    if not found:
        return "0"
    with open(found, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:10]


def asset_url(path):
    if settings.DEBUG:              # development: a CSS/JS edit shows without restarting (production restarts on deploy)
        file_hash.cache_clear()
        assets_version.cache_clear()
    return f"{static(path)}?v={file_hash(path)}"


@lru_cache(maxsize=1)
def assets_version():
    """One short hash over all cache-busted files AND the app version (used in the service worker cache name).
    T-088 (owner): with the version in it, every release (1.6 → 1.6.1 → …) installs a new worker that deletes every
    older device cache, even when no CSS / JS file changed."""
    from apps.core.version import read_version
    version = "|".join(str(x) for x in read_version())
    return hashlib.sha256(("".join(file_hash(p) for p in BUSTED) + version).encode()).hexdigest()[:10]
