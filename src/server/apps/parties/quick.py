"""T-107b part 9 (owner, D-127) — «+ تعریف جدید» of a counterparty on the money pages, on the window of
warehouse.quick. NOBODY gets a new right: opening a counterparty stays owner only (T-005), checked here and in
parties.services. Only name and side; the opening balance is recorded later on the counterparty's own page."""
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from apps.accounts.permissions import branch_access, central_office_required
from apps.branch.services import BusinessError
from apps.warehouse.quick import rank
from . import services
from .models import Counterparty


def _similar(q, ids):
    """[{id, name, group, on, usable}] — `ids` = {counterparty pk: the value this list uses}; a name that is not in the
    list of this page is shown too (so nobody is defined twice) but cannot be chosen here."""
    return [{"id": ids.get(c.pk), "name": c.name, "group": "", "on": c.is_active, "usable": c.pk in ids}
            for c in rank(q, ((c.name, c) for c in Counterparty.objects.all()))]


def _answer(request, ids, create):
    if not request.user.is_owner:
        raise PermissionDenied
    if request.method == "GET":
        return JsonResponse({"similar": _similar(request.GET.get("q", ""), ids())})
    try:
        return JsonResponse({"item": create()})
    except BusinessError as e:
        return JsonResponse({"error": str(e)}, status=400)


@central_office_required
@require_http_methods(["GET", "POST"])
def central_party(request):
    """The supplier of a central purchase / return: the value is the central ACCOUNT."""
    def create():
        cp = services.create_counterparty(request, name=request.POST.get("name") or "", scope="central")
        return {"id": services.central_account(cp).pk, "name": cp.name}
    return _answer(request, lambda: {a.counterparty_id: a.pk for a in services.central_purchase_accounts()}, create)


@branch_access(write=True)
@require_http_methods(["GET", "POST"])
def branch_party(request):
    """«پرداخت به تأمین‌کننده» of a branch: the value is the COUNTERPARTY, on the chosen side («مرکزی» / «شعبه»)."""
    loc = request.location

    def ids():
        side = request.GET.get("scope")
        pks = list(services.supplier_choices(loc).values_list("pk", flat=True))
        return {pk: pk for pk, sides in services.supplier_sides(loc, pks).items() if side in sides}

    def create():
        scope = request.POST.get("scope") or ""
        acc = services.open_account_from_branch(request, location=loc, scope=scope, name=request.POST.get("name") or "")
        return {"id": acc.counterparty_id, "name": acc.counterparty.name, "side": scope}
    return _answer(request, ids, create)
