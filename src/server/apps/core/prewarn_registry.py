"""T-104 part 3e (owner, D-123) — the list of EVERY page that writes data, with its state in the warning-before-saving
mechanism (core.prewarn). Standing rule (AGENTS.md §4a, docs/UI_RULES.md): every new form that writes data uses the
mechanism. `apps/core/tests_t104_prewarn.py` fails when a writing view is missing here, or when a view marked USES does
not call core.prewarn.

States:
  USES ....... the page asks core.prewarn before saving (one window, server checked)
  OWN ........ the page has its OWN warning before saving from before T-104 (kept; to be moved — BACKLOG)
  NONE ....... no money or warehouse figure to warn about (settings, messages, login, look-only actions, approvals,
               voids / deletes with a reason, owner tools) — nothing to warn
  PENDING .... a money or warehouse form not yet connected (BACKLOG «هشدار پیش از ثبت — مرحله ۲»)
A writing view = a URL whose view function reads request.POST or is decorated with require_POST."""
import inspect

from django.urls import URLPattern, URLResolver, get_resolver

USES, OWN, NONE, PENDING = "uses", "own", "none", "pending"


def _walk(patterns, prefix=""):
    for p in patterns:
        if isinstance(p, URLResolver):
            ns = f"{p.namespace}:" if p.namespace else prefix
            yield from _walk(p.url_patterns, ns if p.namespace else prefix)
        elif isinstance(p, URLPattern) and p.name:
            yield prefix + p.name, p.callback


def _source(fn):
    seen = set()
    while fn is not None and id(fn) not in seen:
        seen.add(id(fn))
        try:
            src = inspect.getsource(fn)
        except (TypeError, OSError):
            src = ""
        if "request.POST" in src or "require_POST" in src or 'method == "POST"' in src:
            return src
        fn = getattr(fn, "__wrapped__", None)
    return None


def _all(state, names):
    return {n: state for n in names.split()}


REGISTRY = {
    **_all(USES, "finance:card_save exits:goods"),
    **_all(OWN, """branch:expense_create office:purchases office:purchase_edit warehouse:item_new warehouse:quick_item
                   office:quick_party parties:quick_party personnel:quick
                   parties:supplier_new owner:party_new owner:salary_fix_person"""),   # T-106: its own preview
    **_all(PENDING, """branch:cash_save branch:closing_edit branch:closing_new branch:expense_edit branch:staff_payment branch:receivable_create
                       branch:cash_day_tools central:invoice_new central:invoice_edit central:pay_direct
                       central:payment_new central:payment_edit central:return_new central:return_edit finance:exit_new
                       finance:exit_edit finance:real_balance finance:supplier_payment loans:new loans:edit
                       loans:return_new office:branch office:goods_edit office:invoice_edit office:purchase_amount
                       office:purchase_return owner:central_opening owner:party_central_open owner:source_opening
                       owner:start_balance owner:central_transfer owner:closing_override record_edit owner:record_edit
                       personnel:pay personnel:adjustments personnel:days personnel:new personnel:edit warehouse:item
                       warehouse:items warehouse:complete warehouse:cm_items warehouse:item_yield warehouse:group
                       warehouse:groups exits:share_settings home:contest_sales"""),
    **_all(NONE, """accounts:login accounts:logout accounts:my_password accounts:password_change accounts:user_create
                    accounts:user_edit accounts:user_exit_names accounts:user_password accounts:user_toggle_active
                    branch:cash_note branch:expense_resolve branch:expense_void branch:payment_void
                    branch:receivable_void central:change_approve central:change_reject central:invoice_confirm
                    central:invoice_reject central:invoice_void central:payment_void central:return_void
                    exits:goods_void files:branch_list files:void finance:exit_void finance:person_edit
                    finance:person_new finance:person_toggle home:contest_announce home:contest_announce_void
                    home:contest_period loans:approve loans:cancel loans:change_approve loans:change_reject loans:reject
                    msgs:detail msgs:new office:change_approve office:change_reject office:goods_void
                    office:invoice_confirm office:invoice_reject office:invoice_void office:purchase_void
                    owner:allowances owner:bonus_decide owner:card_reset owner:closing_restore owner:closing_void
                    owner:deleted_list owner:invoice_clear owner:message_read owner:party_delete owner:party_detail
                    owner:party_edit owner:party_toggle owner:record_delete owner:restart_detail owner:shortage_seen
                    owner:source_add owner:source_delete owner:source_exit_titles owner:source_rename
                    owner:source_toggle owner:warnings owner:party_soft owner:soft_list owner:soft_limit
                    parties:supplier_soft office:soft_settle office:soft_void personnel:deactivate personnel:document_void
                    personnel:reactivate personnel:resign sales:day_decide sales:day_upload sales:drop sales:files
                    sales:owner_date sales:owner_restore sales:void warehouse:pending warehouse:switches
                    website:discard website:info website:menu website:packs website:publish
                    website:save website:upload"""),
}


def writing_views() -> dict:
    """{url name: source of its view} for every view that handles a POST."""
    out = {}
    for name, cb in _walk(get_resolver().url_patterns):
        src = _source(cb)
        if src is not None:
            out[name] = src
    return out
