"""T-024 (owner pilot policy, 1405/09/24): «work never stops». Former BLOCKING rules become WARNINGS shown on the
page; the record is saved. Owner: no blocks at all. Kept everywhere: audit log, soft delete, access separation.

Switch: settings.PILOT_SOFT_RULES (env DORIN_PILOT_SOFT_RULES, default on). Off = every softened rule blocks again,
so the rules can be added back gradually. Every softened rule calls apps.branch.services.soft(message)."""
import contextvars

from django.conf import settings

_request = contextvars.ContextVar("dorin_request", default=None)


def soft_rules() -> bool:
    return bool(getattr(settings, "PILOT_SOFT_RULES", True))


def current_request():
    return _request.get()


def warn(message: str):
    """Shows `message` once as a warning on the next page of the current request (no-op outside a request)."""
    request = _request.get()
    if request is None or not hasattr(request, "_messages"):
        return
    seen = getattr(request, "_dorin_warned", set())
    if message in seen:
        return
    seen.add(message)
    request._dorin_warned = seen
    from django.contrib import messages
    messages.warning(request, f"هشدار (دوره‌ی آزمایشی، ثبت انجام شد): {message}")


class CurrentRequestMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _request.set(request)
        try:
            return self.get_response(request)
        finally:
            _request.reset(token)
