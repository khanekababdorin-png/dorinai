"""T-095 part A (owner): ONE rule for moving around, used by every menu and switcher.

* Switching branch keeps the same page and section; only the branch changes (`same_page`).
* The owner's active menu heading stays the one the owner came from when a page belongs to more than one heading
  (`remember_group` / `remembered_group`), e.g. «بیشتر» → «تحلیل فروش» → «فایل فروش شاهین» stays under «تحلیل فروش».

Display only: no data, no calculation, no permission. The target page checks access itself as always."""
from urllib.parse import quote

from django.urls import Resolver404, resolve

# query keys that describe the view (day, period, month, group, tab) — kept when the branch changes
KEEP_KEYS = ("date", "period", "m", "g", "tab", "month", "f", "q")
# url names that are a single record or an action: the switch goes to their list page instead
_ACTION_ENDS = ("_new", "_edit", "_void", "_confirm", "_reject", "_approve", "_detail", "_download", "_drop",
                "_decide", "_upload", "check", "detail", "download", "void", "drop")
_CODE_KWARGS = ("location_code", "code")


def _resolve(path):
    try:
        return resolve(path)
    except Resolver404:
        return None


def code_of(path):
    """The branch / place code in this address, else None."""
    m = _resolve(path)
    if m is None:
        return None
    for k in _CODE_KWARGS:
        if k in m.kwargs:
            return str(m.kwargs[k])
    return None


def same_page(path, query, code, fallback):
    """The same page of another branch: the code in the address is swapped; a record or action page becomes its
    list page (a record of one branch never exists in another). `query` = request.GET; only view keys are kept.
    No branch code in the address, or nothing that resolves = `fallback`."""
    old = code_of(path)
    if old is None or old == code:
        return fallback if old is None else _with_query(path, query)
    parts = path.strip("/").split("/")
    out = []
    for seg in parts:
        if seg.isdigit():              # a record id: stop at its list
            break
        out.append(code if seg == old else seg)
    while out:
        cand = "/" + "/".join(out) + "/"
        m = _resolve(cand)
        if m is not None and not m.url_name.endswith(_ACTION_ENDS) and code_of(cand) == code:
            return _with_query(cand, query)
        out.pop()
    return fallback


def _with_query(path, query):
    kept = [(k, query.get(k)) for k in KEEP_KEYS if query is not None and query.get(k)]
    # the same spelling as the app's other links («?date=۱۴۰۵/۰۹/۲۱»): only the characters that would break the address
    # are escaped
    return path + ("?" + "&".join(f"{k}={_safe(v)}" for k, v in kept) if kept else "")


def _safe(v):
    return "".join(quote(c) if c in "&#?%+ \"'<>" else c for c in str(v))


SESSION_KEY = "nav_g"


def remembered_group(request):
    s = getattr(request, "session", None)
    return s.get(SESSION_KEY) if s is not None else None


def remember_group(request, label):
    s = getattr(request, "session", None)
    if s is not None and label and s.get(SESSION_KEY) != label:
        s[SESSION_KEY] = label
