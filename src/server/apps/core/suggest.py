"""
Smart autocomplete: ONE registry and ONE lookup for every repeated text field of the project (owner request 1405/09/21).

A field opts in by carrying `data-suggest="<key>"` (Django widget attrs or template markup); static/js/app.js does the
rest. Suggestions are built ONLY from records that were actually saved (void/cancelled records excluded) — never from
text being typed — and they are scoped on the server:
  - "branch" keys: asked through a branch URL by a user who may write in that branch (branch_access). Since owner
    request 1405/09/22 they are SHARED: the saved texts of ALL branches are suggested in every branch (e.g. «نان سنگک»
    recorded in Shahin is suggested in Shahrara and Fatemi too). Only text is shared, never amounts or records.
    Exception: `shared=False` keys (customer names = personal data) stay limited to the branch in the URL.
  - "owner"  keys: only for the owner (owner_required)
To add a field: add one entry here and `data-suggest` to the input.
"""
import re
from dataclasses import dataclass

from django.apps import apps
from django.db.models import Count, Max

MAX_SUGGESTIONS = 5          # T-024 (owner): up to 5 suggestions after 1–2 letters
SCAN_LIMIT = 3000          # distinct values scanned per lookup (most recent first)


@dataclass(frozen=True)
class Source:
    model: str              # "app_label.Model"
    field: str
    filters: tuple = ()     # ((lookup, value), ...)
    location_field: str | None = "location"    # None = not branch-scoped (owner keys only)


@dataclass(frozen=True)
class SuggestField:
    scope: str              # "branch" | "owner"
    sources: tuple
    shared: bool = True     # branch keys: True = texts of every branch (owner 1405/09/22); False = this branch only
    extra: str | None = None   # "module.function"(location) -> texts generated from saved records of THIS branch
    restrict: str | None = None  # T-074: "module.function"(qs, user, location) -> only the rows this user may see


_NOT_VOID = (("is_void", False),)
REGISTRY = {
    # branch forms
    # T-011: employee-linked expenses («مساعده/تسویه حقوق {نام}») are left out of the SHARED texts (names are personal
    # data); instead each branch gets its OWN active employees' texts from apps.personnel.
    "expense.description": SuggestField("branch", (Source("branch.Expense", "description",
                                                          _NOT_VOID + (("employee__isnull", True),)),),
                                        extra="apps.personnel.services.expense_suggestions"),
    # T-029: the mandatory expense category (cards page), saved on first use, shared by all branches like the texts
    "expense.category": SuggestField("branch", (Source("branch.Expense", "category", _NOT_VOID),)),
    "expense.source_note": SuggestField("branch", (Source("branch.Expense", "source_note", _NOT_VOID),)),
    "closing.note": SuggestField("branch", (Source("branch.CashClosing", "note"),)),
    # customer names are personal data: never shown to another branch
    "receivable.customer_name": SuggestField("branch", (Source("branch.Receivable", "customer_name", _NOT_VOID),),
                                             shared=False),
    "receivable.note": SuggestField("branch", (Source("branch.Receivable", "note", _NOT_VOID),)),
    "invoice.description": SuggestField("branch", (Source("central.CentralInvoice", "description", _NOT_VOID),)),
    "return.description": SuggestField("branch", (Source("central.CentralReturn", "description", _NOT_VOID),)),
    "invoice.note": SuggestField("branch", (Source("central.CentralInvoice", "note", _NOT_VOID),)),
    "central_payment.note": SuggestField("branch", (Source("central.CentralPayment", "note", _NOT_VOID),)),
    "exit.note": SuggestField("branch", (Source("finance.SourceExit", "note", _NOT_VOID),),
                              restrict="apps.finance.services.restrict_exit_rows"),      # T-074 (D-093)
    "file.title": SuggestField("branch", (Source("files.Attachment", "title", _NOT_VOID),)),
    # T-058 (owner, D-070): job roles already used (all branches + central; a role is not personal data)
    "employee.role": SuggestField("branch", (Source("personnel.RoleChange", "title", location_field="employee__location"),)),
    # supplier accounts with a branch (never the central accounts' texts) and barats
    "party_entry.description": SuggestField("branch", (Source("parties.CounterpartyEntry", "description",
                                                              _NOT_VOID + (("location__isnull", False),)),)),
    "barat.description": SuggestField("branch", (Source("parties.Barat", "description", _NOT_VOID),)),
    # reasons given when something was voided
    "void.reason": SuggestField("branch", tuple(
        Source(m, "void_reason", (("is_void", True),)) for m in (
            "branch.Expense", "branch.Receivable", "branch.ReceivablePayment", "central.CentralInvoice",
            "central.CentralPayment", "finance.SourceExit", "files.Attachment"))),
    # owner forms (the owner sees every branch anyway)
    "party_entry.description_all": SuggestField("owner", (Source("parties.CounterpartyEntry", "description", _NOT_VOID,
                                                                 location_field=None),)),
    "source.name": SuggestField("owner", (Source("branch.PaymentSource", "name", location_field=None),)),
    "opening.note": SuggestField("owner", (Source("finance.SourceOpening", "note", location_field=None),
                                           Source("central.CentralOpening", "note", location_field=None))),
}

# T-024 (B10, owner): suggestions on EVERY remaining free-text field (not amounts, dates, names, phones, IDs, numbers,
# addresses). static/js/app.js gives such fields a generic key by their purpose (reason / note / message ...).
_REASONS = tuple(Source(m, "void_reason", (("is_void", True),)) for m in (
    "branch.Expense", "branch.Receivable", "branch.ReceivablePayment", "branch.CashClosing", "central.CentralInvoice",
    "central.CentralPayment", "central.CentralReturn", "finance.SourceExit", "files.Attachment",
    "parties.CounterpartyEntry", "parties.Barat")) + (
    Source("central.CentralInvoice", "review_note"), Source("personnel.Employee", "deactivation_reason"),
    Source("personnel.EmploymentPeriod", "end_reason", location_field="employee__location"))
_NOTES = (Source("branch.CashClosing", "note"), Source("branch.Receivable", "note"),
          Source("central.CentralInvoice", "note"), Source("central.CentralReturn", "note"),
          Source("central.CentralPayment", "note"), Source("finance.SourceExit", "note"),
          Source("personnel.Attendance", "note", location_field="employee__location"))
_OWNER_NOTES = (Source("finance.SourceOpening", "note", location_field=None),
                Source("central.CentralOpening", "note", location_field=None),
                Source("parties.CounterpartyOpening", "note", location_field=None),
                Source("finance.ExitReview", "note", location_field=None),
                Source("branch.ClosingOverride", "reason", location_field=None))
REGISTRY.update({
    # per branch: reasons / notes may hold personal data (finance-reviewer T-024)
    "reason.text": SuggestField("branch", _REASONS, shared=False),
    "note.text": SuggestField("branch", _NOTES, shared=False),
    "message.text": SuggestField("branch", (Source("files.BranchMessage", "text"),), shared=False),
    # owner pages (no branch in the URL): the same texts of every branch + the owner's own notes
    "reason.text.all": SuggestField("owner", tuple(Source(s.model, s.field, s.filters, None) for s in _REASONS)
                                    + _OWNER_NOTES),
    "note.text.all": SuggestField("owner", tuple(Source(s.model, s.field, s.filters, None) for s in _NOTES)
                                  + _OWNER_NOTES),
    "message.reply": SuggestField("owner", (Source("files.BranchMessage", "owner_reply", location_field=None),)),
    "party.note": SuggestField("owner", (Source("parties.Counterparty", "note", location_field=None),)),
    "party.reason": SuggestField("owner", _OWNER_NOTES),
    "override.reason": SuggestField("owner", _OWNER_NOTES),
})
# ReceivablePayment has no direct location field: it belongs to its receivable's branch.
_LOCATION_PATHS = {"branch.ReceivablePayment": "receivable__location"}
# T-024 (B10): free-text fields that are NEVER suggested (personal data or unique values)
NEVER_SUGGEST = ("username", "password", "first_name", "last_name", "national_id", "doc_number", "phone",
                 "relative_phone", "customer_phone", "card_number", "sheba", "address", "external_ref", "number",
                 "transfer_no", "name", "new_name", "customer_name", "pos_name", "country", "amount", "q")

_ARABIC_TO_PERSIAN = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه", "ۀ": "ه", "أ": "ا", "إ": "ا",
                                    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7",
                                    "٨": "8", "٩": "9", "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4", "۵": "5",
                                    "۶": "6", "۷": "7", "۸": "8", "۹": "9", "‌": " ", "‏": "", "‎": "",
                                    "ـ": ""})
_SPACES = re.compile(r"\s+")


def normalize(text: str) -> str:
    """For MATCHING only (stored text is returned unchanged): Arabic → Persian letters, any digits → Latin,
    ZWNJ → space, tatweel and direction marks removed, spaces collapsed, lower case."""
    return _SPACES.sub(" ", str(text or "").translate(_ARABIC_TO_PERSIAN)).strip().lower()


def suggest(key: str, query: str, location=None, user=None) -> list[str]:
    """Up to MAX_SUGGESTIONS saved values for `key` that contain `query`.
    Order: values starting with the query first, then the most used, then the most recent."""
    spec = REGISTRY[key]
    q = normalize(query)
    if not q:
        return []
    candidates = {}      # normalized -> [text, count, last_pk]
    for src in spec.sources:
        Model = apps.get_model(src.model)
        qs = Model.objects.filter(**dict(src.filters))
        if spec.scope == "branch" and not spec.shared:
            qs = qs.filter(**{_LOCATION_PATHS.get(src.model, src.location_field): location})
        if spec.restrict:
            import importlib
            mod, fn = spec.restrict.rsplit(".", 1)
            qs = getattr(importlib.import_module(mod), fn)(qs, user, location)
        rows = (qs.exclude(**{src.field: ""}).values(src.field)
                .annotate(n=Count("pk"), last=Max("pk")).order_by("-last")[:SCAN_LIMIT])
        for r in rows:
            text = _SPACES.sub(" ", r[src.field]).strip()
            norm = normalize(text)
            if not norm or q not in norm or norm == q:
                continue
            cur = candidates.get(norm)
            if cur is None:
                candidates[norm] = [text, r["n"], r["last"]]
            else:            # the same text in several records/models: add up, keep the most used spelling
                if r["n"] > cur[1]:
                    cur[0] = text
                cur[1] += r["n"]
                cur[2] = max(cur[2], r["last"])
    if spec.extra:
        import importlib
        mod, fn = spec.extra.rsplit(".", 1)
        for text in getattr(importlib.import_module(mod), fn)(location):
            norm = normalize(text)
            if norm and q in norm and norm != q and norm not in candidates:
                candidates[norm] = [text, 0, 0]
    ranked = sorted(candidates.items(), key=lambda kv: (not kv[0].startswith(q), -kv[1][1], -kv[1][2]))
    return [v[0] for _, v in ranked[:MAX_SUGGESTIONS]]
