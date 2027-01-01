"""
DORIN AI — Django settings.

All environment-specific values come from environment variables (or a local
`.env` file next to manage.py, never committed to Git). See `.env.example`.

DORIN_ENV:
  - "production"  real business data. DEBUG off, secure cookies, HTTPS required.
  - "development"  local testing with a SEPARATE database file (never real data).
"""
from pathlib import Path
import os
import sys

BASE_DIR = Path(__file__).resolve().parent.parent          # src/server
PROJECT_ROOT = BASE_DIR.parent.parent                       # D:\dorinai


def _load_env_file(path: Path) -> None:
    """Minimal .env reader (KEY=VALUE per line, UTF-8). Existing env vars win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file(BASE_DIR / ".env")


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return str(env(name, str(default))).lower() in ("1", "true", "yes", "on")


def env_list(name, default=""):
    return [x.strip() for x in str(env(name, default)).split(",") if x.strip()]


DORIN_ENV = env("DORIN_ENV", "development")
IS_PRODUCTION = DORIN_ENV == "production"

SECRET_KEY = env("DORIN_SECRET_KEY")
if not SECRET_KEY:
    if IS_PRODUCTION:
        raise RuntimeError("DORIN_SECRET_KEY must be set in production.")
    SECRET_KEY = "dev-only-insecure-key-never-use-in-production"

DEBUG = env_bool("DORIN_DEBUG", not IS_PRODUCTION)
if IS_PRODUCTION and DEBUG:
    raise RuntimeError("DEBUG must be off in production.")

ALLOWED_HOSTS = env_list("DORIN_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DORIN_CSRF_TRUSTED_ORIGINS", "")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "apps.core",
    "apps.accounts",
    "apps.branch",
    "apps.owner",
    "apps.central",
    "apps.files",
    "apps.finance",
    "apps.parties",
    "apps.personnel",
    "apps.website",
    "apps.loans",          # T-076 (D-096): «قرض کالا» — goods and quantity only, never money
    "apps.accountant",     # T-077 (D-097): the accountant's pages; T-110: its marks and questions
    "apps.sitefeed",       # T-081 (D-098): website comments + statistics for the owner (read only, no money)
    "apps.home",           # T-084: the new home page of owner / partner / branch managers (display only, no models)
    "apps.warehouse",      # T-091: «انبار» preview — look only, no models, no migrations, every part switched off
    "apps.salesfiles",     # T-093c (D-111): Sepidz sales files in their own tables — never touches money or stock
]
# Note: django.contrib.admin is intentionally NOT installed. All management is done
# through owner-only pages that write audit records.

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "apps.accounts.middleware.LastSeenMiddleware",
    "apps.accounts.middleware.AccountantGuard",          # T-077 (D-097): the accountant is view only (server-side)
    "apps.core.pilot.CurrentRequestMiddleware",         # T-024 pilot: warnings instead of blocks
    "apps.core.dayselect.SelectedDayMiddleware",        # T-100: the chosen day stays on every page (display only)
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
    "apps.core.prewarn.PrewarnMiddleware",              # T-107d: the one window before saving (last = next to the view)
]

ROOT_URLCONF = "dorin.urls"
WSGI_APPLICATION = "dorin.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "OPTIONS": {
            # T-093c (owner): the words «مالک» / «مدیر مرکزی» / «حسابدار» in a template show that person's display name
            # (apps.core.names). Same search order as APP_DIRS; compiled templates are cached, the names are not.
            "loaders": [("django.template.loaders.cached.Loader",
                         ["apps.core.names.NamesFileLoader", "apps.core.names.NamesAppLoader"])],
            "builtins": ["apps.core.templatetags.names"],
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.nav",
                "apps.core.context_processors.clock",
                "apps.core.context_processors.app_version",   # T-039
                "apps.core.context_processors.warn_back",     # T-111: the way back to «ثبت با وجود هشدار» (owner)
            ],
        },
    },
]

# ---------------------------------------------------------------- database
# PostgreSQL is the target for the online server (DORIN_DB_ENGINE=postgresql).
# SQLite is used only until a server exists. The code uses the Django ORM only,
# so switching needs a settings change + data migration, not a rewrite.
DB_ENGINE = env("DORIN_DB_ENGINE", "sqlite")
if DB_ENGINE == "postgresql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("DORIN_DB_NAME", "dorin"),
            "USER": env("DORIN_DB_USER", "dorin"),
            "PASSWORD": env("DORIN_DB_PASSWORD", ""),
            "HOST": env("DORIN_DB_HOST", "127.0.0.1"),
            "PORT": env("DORIN_DB_PORT", "5432"),
            "CONN_MAX_AGE": 60,
            "OPTIONS": {"client_encoding": "UTF8"},
        }
    }
else:
    default_db = "data/live/dorin.sqlite3" if IS_PRODUCTION else "data/dev/dorin-dev.sqlite3"
    db_path = Path(env("DORIN_SQLITE_PATH", str(PROJECT_ROOT / default_db)))
    db_path.parent.mkdir(parents=True, exist_ok=True)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": db_path,
            "OPTIONS": {"timeout": 20, "transaction_mode": "IMMEDIATE"},
        }
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

# ---------------------------------------------------------------- passwords
# PBKDF2-SHA256 with Django's default (high) iteration count. Plain text is never stored.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.PBKDF2PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:home"
LOGOUT_REDIRECT_URL = "accounts:login"

# Branch managers may create/edit records dated today and this many calendar days earlier.
# The owner has no date limit. Owner decision 1405/09/20: 1 day.
BRANCH_EDIT_WINDOW_DAYS = int(env("DORIN_BRANCH_EDIT_WINDOW_DAYS", "1"))

# T-054 (owner, D-065; amount D-066): cash shortage («کسری» of the day's «جمع» after «کل فیش» is entered) above this amount (rial)
# = a warning to the manager on save and an alert to the owner until seen. Up to it: acceptable, no alert.
# (Superseded 1405/09/26 (2026-12-17), T-055 / D-066: 200,000 rial.) Now 1,500,000 rial = 150,000 toman.
# The ONE place for this threshold.
CASH_SHORTAGE_ALERT_RIAL = int(env("DORIN_CASH_SHORTAGE_ALERT_RIAL", "1500000"))

# Backfill period (owner decision 1405/09/22, T-006 / D-024): until BRANCH_BACKFILL_UNTIL (inclusive) a branch manager
# may also create/edit records dated from BRANCH_BACKFILL_FROM up to today. After that date the rule above applies
# again by itself. Jalali (1405/09/27) or ISO (2026-12-18); an empty value switches the backfill off.
# (Superseded 1405/09/28 (2026-12-19), owner D-079 / T-063: default "open" = no end date — the period stays open until
# the owner explicitly closes it (an end date, or empty = off, in DORIN_BRANCH_BACKFILL_UNTIL). Was 1405/09/27.)
BRANCH_BACKFILL_FROM = env("DORIN_BRANCH_BACKFILL_FROM", "1405/09/01")
BRANCH_BACKFILL_UNTIL = env("DORIN_BRANCH_BACKFILL_UNTIL", "open")

# Login lockout (T-035, rule: apps.accounts.services.login_lock_minutes_left): LOGIN_MAX_FAILURES wrong passwords for
# the same username FROM THE SAME IP within LOGIN_LOCK_MINUTES lock that pair for LOGIN_LOCK_MINUTES after the last
# one; the same user from another device/network can still sign in. One IP is also locked after 4x that many
# failures for any usernames (password spraying).
LOGIN_MAX_FAILURES = int(env("DORIN_LOGIN_MAX_FAILURES", "5"))
LOGIN_LOCK_MINUTES = int(env("DORIN_LOGIN_LOCK_MINUTES", "15"))

# ---------------------------------------------------------------- sessions & cookies
SESSION_COOKIE_AGE = 60 * 60 * 12          # 12 hours
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

if IS_PRODUCTION:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = env_bool("DORIN_SSL_REDIRECT", True)
    SECURE_HSTS_SECONDS = int(env("DORIN_HSTS_SECONDS", "2592000"))
    # T-035 (check --deploy W005): HSTS sent by the app host covers only ITS sub-domains (e.g. *.app.<domain>),
    # never the public website on the main domain, so ON by default.
    SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("DORIN_HSTS_INCLUDE_SUBDOMAINS", True)
    # T-035 (W021): the browser preload list accepts only a main domain, submitted by hand (hstspreload.org); the
    # app runs on a sub-domain, so OFF by default and that one check is silenced while it is off.
    SECURE_HSTS_PRELOAD = env_bool("DORIN_HSTS_PRELOAD", False)
    if not SECURE_HSTS_PRELOAD:
        SILENCED_SYSTEM_CHECKS = ["security.W021"]
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ---------------------------------------------------------------- i18n
LANGUAGE_CODE = "fa"
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True
DEFAULT_CHARSET = "utf-8"
FILE_CHARSET = "utf-8"

# ---------------------------------------------------------------- uploaded files (apps/files)
# Stored on DORIN's own server, outside the code and outside any public folder. There is NO MEDIA_URL route:
# every download goes through an access-checked view. Back this folder up together with the database.
MEDIA_ROOT = Path(env("DORIN_UPLOAD_DIR", str(PROJECT_ROOT / ("data/live/uploads" if IS_PRODUCTION else "data/dev/uploads"))))
UPLOAD_MAX_MB = int(env("DORIN_UPLOAD_MAX_MB", "10"))
DATA_UPLOAD_MAX_MEMORY_SIZE = 2_621_440           # form fields only (files are not counted)
FILE_UPLOAD_PERMISSIONS = 0o640

# ---------------------------------------------------------------- public website content (apps/website)
# Source of the public site (pages, styles, images). Published versions are exported to WEBSITE_EXPORT_DIR as a
# complete static site; nothing is uploaded to the live host by the application.
WEBSITE_SOURCE_DIR = Path(env("DORIN_WEBSITE_SOURCE", str(BASE_DIR.parent / "website")))
# T-081 (owner, D-098): the website feed (host site-feed.php). BOTH only from .env — never in code, git, logs or pages.
# Empty = «هنوز وصل نشده». The address must be https://… (anything else is refused).
SITE_FEED_URL = (env("DORIN_SITE_FEED_URL", "") or "").strip()
SITE_FEED_KEY = (env("DORIN_SITE_FEED_KEY", "") or "").strip()
WEBSITE_EXPORT_DIR =Path(env("DORIN_WEBSITE_EXPORT", str(PROJECT_ROOT / ("data/live/website" if IS_PRODUCTION else "data/dev/website"))))

# ---------------------------------------------------------------- static files
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = PROJECT_ROOT / "data" / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "whitenoise.storage.CompressedManifestStaticFilesStorage"
            if IS_PRODUCTION else "django.contrib.staticfiles.storage.StaticFilesStorage"
        )
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
}

# T-024 (owner pilot policy): former blocking rules become warnings (apps/core/pilot.py). "0" = block again.
# The test suite runs with it OFF by default (so the older tests keep proving every rule still blocks when switched
# back); T-024 tests switch it on with override_settings.
_TESTING = len(sys.argv) > 1 and sys.argv[1] == "test"
PILOT_SOFT_RULES = os.environ.get("DORIN_PILOT_SOFT_RULES", "0" if _TESTING else "1") == "1"
# T-105 (D-122): migration warehouse/0016 loads the owner's dry goods / disposables / drinks list into every real
# database (server, dev). The test database starts without them (older tests count the items of a group); the load
# itself is tested by calling it directly (apps/warehouse/tests_t105.py).
WAREHOUSE_LOAD_T105 = os.environ.get("DORIN_WAREHOUSE_LOAD_T105", "0" if _TESTING else "1") == "1"
# T-104 (D-123): the warning-before-saving window (apps/core/prewarn.py) is ON in every real database. The test
# database starts with it off (older tests post entries on old days without the second tap); the warning tests switch it
# on with override_settings(PREWARN_ENABLED=True) (apps/core/tests_t104_prewarn.py and the updated T-036 test).
PREWARN_ENABLED = os.environ.get("DORIN_PREWARN", "0" if _TESTING else "1") == "1"

# T-083: tests do not depend on the hour (home 15:00 rule); only `manage.py test` uses this.
TEST_RUNNER = "apps.core.test_runner.DorinTestRunner"
