"""T-039 (owner, D-049): the app version from src/server/VERSION (deployed with the code). Bumped only when the owner
deploys to the server; «آزمایشی» is shown while pilot=true (removed only with the owner's approval;
T-083, 1405/10/03: removed from 1.6 — pilot=false; the pilot rules themselves are unchanged)."""
from functools import lru_cache
from pathlib import Path

from apps.core import jalali

VERSION_FILE = Path(__file__).resolve().parents[2] / "VERSION"


def read_version(path=VERSION_FILE):
    """(version, pilot) from the VERSION file; ("", False) when it is missing."""
    data = {}
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                data[k.strip()] = v.strip()
    except OSError:
        return "", False
    return data.get("version", ""), data.get("pilot", "").lower() in ("1", "true", "yes")


def version_label(version, pilot):
    if not version:
        return ""
    return f"نسخه {jalali.to_fa_digits(version)}" + (" آزمایشی" if pilot else "")


@lru_cache(maxsize=1)
def app_version_label():
    return version_label(*read_version())
