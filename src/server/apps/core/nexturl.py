"""T-029: «return to the page I came from». A record opened from the cards page (✎ ویرایش / ابطال) carries
?next=<card page>; after the save the existing view's redirect is replaced by that page. Only a local URL is accepted."""
from functools import wraps

from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme


def safe_next(request):
    nxt = request.GET.get("next") or request.POST.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return nxt
    return ""


def follow_next(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        response = view(request, *args, **kwargs)
        nxt = safe_next(request)
        if nxt and request.method == "POST" and getattr(response, "status_code", 200) in (301, 302):
            return redirect(nxt)
        return response
    return wrapped
