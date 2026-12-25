"""T-024: remembers when each signed-in user was last active, so the owner sees who is online now.
T-077 (owner, D-097): AccountantGuard — the accountant is VIEW ONLY, enforced on the server for every URL."""
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.utils import timezone

THROTTLE = timedelta(seconds=60)

# T-077 (D-097): THE ONE list of pages the accountant may open (GET only). Everything else -> 404 (personnel, salaries,
# goods loans, messages, files, website, users, resets, owner pages, exit pages, suggestions, ✎ editor, …).
# NOTE: User.can_view_location is True for the accountant on Central too; the central kitchen's own branch pages
# (personnel) are closed ONLY by this list — never add a kitchen page here without checking what it shows.
ACCOUNTANT_PAGES = frozenset({
    "core:home", "core:manifest", "core:sw", "core:offline",
    "accounts:login", "accounts:logout", "accounts:password_change", "accounts:my_password",
    "branch:cash",              # گزارش صندوق
    "finance:cards", "finance:card",          # کارت‌ها و موجودی (exits only as ONE total «مجموع خروج‌ها»)
    "branch:expense_list",      # خرج‌کرد
    "parties:suppliers", "parties:supplier",  # بدهی شعبه به طرف‌حساب‌هایش
    # T-091: «انبار» — the stock pages only (the warehouse views apply their own rule too: apps.warehouse.access)
    "warehouse:home", "warehouse:places", "warehouse:stock", "warehouse:stock_item",
    # T-093c (owner, D-111): its own messages (to the owner; the rules are in apps.files.messaging) — no business data
    "msgs:inbox", "msgs:sent", "msgs:new", "msgs:detail", "msgs:file",
})
ACCOUNTANT_NAMESPACES = ("accountant",)      # its own view-only pages (central debts, central invoices, picker)
# The only POSTs: sign out, changing ITS OWN password (account security, not business data) and, since T-093c (D-111),
# sending / answering a message.
ACCOUNTANT_POSTS = frozenset({"accounts:login", "accounts:logout", "accounts:password_change", "accounts:my_password",
                              "msgs:new", "msgs:detail"})


class AccountantGuard:
    """Refuses (403) every change request of the accountant and hides (404) every page not in ACCOUNTANT_PAGES."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated or not getattr(user, "is_accountant", False):
            return None
        rm = request.resolver_match
        name = f"{rm.namespace}:{rm.url_name}" if rm else ""
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if name in ACCOUNTANT_POSTS:
                return None
            raise PermissionDenied
        if name in ACCOUNTANT_PAGES or (rm and rm.namespace in ACCOUNTANT_NAMESPACES):
            return None
        raise Http404


class LastSeenMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            now = timezone.now()
            if user.last_seen is None or now - user.last_seen >= THROTTLE:
                # one small UPDATE at most once a minute per user; no audit (not business data)
                from .models import User          # request.user is a lazy wrapper: use the model directly
                User.objects.filter(pk=user.pk).update(last_seen=now)
        return response
