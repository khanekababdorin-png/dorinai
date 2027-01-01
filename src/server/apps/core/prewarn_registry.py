"""T-104 part 3e (owner, D-123) — the list of EVERY page that writes data, with its state in the warning-before-saving
mechanism (core.prewarn). Standing rule (AGENTS.md §4a, docs/UI_RULES.md): every new form that writes data uses the
mechanism. `apps/core/tests_t104_prewarn.py` fails when a writing view is missing here, or when a view marked USES does
not call core.prewarn.

States:
  USES ....... the page asks core.prewarn before saving (one window, server checked)
  OWN ........ the page shows its own check before saving, better suited than the window (the reason stands beside it)
  NONE ....... no money or warehouse figure to warn about (settings, messages, login, look-only actions, approvals,
               voids / deletes with a reason, owner tools) — nothing to warn
  PENDING .... a money or warehouse form not yet connected. T-107d: none is left, and the test keeps it so.
A writing view = a URL whose view function reads request.POST or is decorated with require_POST; a view that only hands
the request to a helper (`_opening_page`, the warehouse pages) is followed into that helper."""
import importlib.util
import inspect
import types

from django.urls import URLPattern, URLResolver, get_resolver

USES, OWN, NONE, PENDING = "uses", "own", "none", "pending"


def _walk(patterns, prefix=""):
    for p in patterns:
        if isinstance(p, URLResolver):
            ns = f"{p.namespace}:" if p.namespace else prefix
            yield from _walk(p.url_patterns, ns if p.namespace else prefix)
        elif isinstance(p, URLPattern) and p.name:
            yield prefix + p.name, p.callback


def _own(fn):
    """The source of one function when it handles a POST itself (decorators are looked through)."""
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


def _names(code):
    """Every name a function uses, also inside its inner functions."""
    out = set(code.co_names) if code is not None else set()
    for c in getattr(code, "co_consts", ()):
        if isinstance(c, types.CodeType):
            out |= _names(c)
    return out


def _helpers(fn):
    """The functions of the app's view modules `fn` hands its request to."""
    fn = inspect.unwrap(fn)
    names = _names(getattr(fn, "__code__", None))
    scope = dict(getattr(fn, "__globals__", {}))
    package = scope.get("__package__") or ""
    for n in names:                                  # `from . import dish_views` inside the function
        if n.endswith("views") and package.startswith("apps."):
            path = n if n.startswith("apps.") else f"{package}.{n}"
            if importlib.util.find_spec(path) is not None:
                scope.setdefault(n, importlib.import_module(path))
    pools = [scope] + [vars(m) for n, m in scope.items() if n in names and isinstance(m, types.ModuleType)]
    for pool in pools:
        for n in names:
            f = pool.get(n)
            if isinstance(f, types.FunctionType) and "views" in f.__module__ and f.__module__.startswith("apps.") \
                    and next(iter(inspect.signature(f).parameters), "") == "request":
                yield f


def _reach(fn, depth=3, seen=None):
    """`fn`'s helpers and theirs, each once."""
    seen = {} if seen is None else seen
    for f in _helpers(fn):
        if inspect.unwrap(f) not in seen:
            seen[inspect.unwrap(f)] = inspect.getsource(inspect.unwrap(f))
            if depth > 1:
                _reach(f, depth - 1, seen)
    return seen


def _source(fn):
    """The source that writes: the view and the helpers it hands the request to; None = it never writes. A helper alone
    makes a view a writing one only when it handles the POST itself (`method == "POST"`)."""
    if fn is None:
        return None
    own, helped = _own(fn), list(_reach(fn).values())
    if own is None and not any('method == "POST"' in x for x in helped):
        return None
    return "\n".join([own or ""] + helped)


def _all(state, names):
    return {n: state for n in names.split()}


REGISTRY = {
    **_all(USES, """owner:party_account_opening owner:party_entry_edit owner:party_entry_new owner:party_opening
                    parties:supplier_entry_edit parties:supplier_entry_new parties:supplier_opening
                    branch:cash_save branch:closing_edit branch:closing_new branch:expense_create branch:expense_edit
                    branch:receivable_create branch:staff_payment central:invoice_edit
                    central:invoice_new central:pay_direct central:payment_edit central:payment_new
                    central:return_edit central:return_new exits:goods exits:share_settings
                    finance:card_save finance:exit_edit finance:exit_new finance:real_balance
                    finance:supplier_payment home:contest_sales loans:edit loans:new
                    loans:return_new office:branch office:goods_edit office:invoice_edit
                    office:purchase_amount office:purchase_edit office:purchase_return
                    office:purchases owner:central_opening owner:central_transfer
                    owner:closing_override owner:party_detail owner:record_edit owner:source_opening
                    personnel:adjustments personnel:edit personnel:new personnel:pay record_edit
                    warehouse:cm_items warehouse:complete warehouse:count warehouse:dish
                    warehouse:dish_new warehouse:packs warehouse:dishes warehouse:group warehouse:groups
                    warehouse:item warehouse:item_new warehouse:item_yield warehouse:waste
                    warehouse:waste_edit sales:gaps warehouse:bought_new warehouse:bought_edit warehouse:bought_money"""),
    # the small «+ تعریف جدید» windows and «تأمین‌کننده‌ی تازه» show the similar names while the name is typed;
    # «شروع از این موجودی» and «مانده‌ی شروع» show the old and the new figure of every line and save only on «تأیید»;
    # the salary correction shows its whole effect first (T-106)
    **_all(OWN, """warehouse:quick_item office:quick_party parties:quick_party personnel:quick parties:supplier_new
                   owner:party_new owner:salary_fix_person owner:start_balance warehouse:start warehouse:start_item"""),
    # tools and choices without a typed amount: copy / clear of a day's empty form, opening an account at zero,
    # attendance days, on / off switches, interchangeable items
    **_all(NONE, """branch:cash_day_tools owner:party_central_open personnel:days warehouse:items warehouse:swaps
                    office:goods_calc owner:party_account_toggle owner:party_entry_void parties:supplier_entry_void
                    parties:supplier_toggle"""),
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
                    owner:deleted_list owner:invoice_clear owner:message_read owner:party_delete
                    owner:party_edit owner:party_toggle owner:record_delete owner:restart_detail owner:shortage_seen
                    owner:source_add owner:source_delete owner:source_exit_titles owner:source_rename
                    owner:source_toggle owner:warnings owner:party_soft owner:soft_list owner:soft_limit
                    parties:supplier_soft office:soft_settle office:soft_void personnel:deactivate personnel:document_void
                    personnel:reactivate personnel:resign sales:day_decide sales:day_upload sales:drop sales:files
                    sales:owner_date sales:owner_restore sales:void warehouse:pending warehouse:switches
                    website:discard website:info website:menu website:packs website:publish
                    website:save website:upload"""),
    # T-110 (D-130): void with a reason, marks without a figure, a link to an existing record (its figure is not changed),
    # the owner's switch and the accountant's «کامل تا تاریخ»
    **_all(NONE, """warehouse:bought_void warehouse:bought_mark warehouse:bought_paper warehouse:bought_link
                    warehouse:bought_same warehouse:bought_setting warehouse:bought_upto
                    accountant:start accountant:mark accountant:mark_invoice accountant:ask accountant:question_close sales:analysis_settings"""),
}


def writing_views() -> dict:
    """{url name: source of its view} for every view that handles a POST."""
    out = {}
    for name, cb in _walk(get_resolver().url_patterns):
        src = _source(cb)
        if src is not None:
            out[name] = src
    return out
