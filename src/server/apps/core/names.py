"""T-093c part B (owner, D-111) — THE ONE place of the names shown in the app.

The owner writes a «نام نمایشی» for every person (User.display_name, user form) and for the five exit letters
(finance.ExitName, users page). Changing one changes it everywhere, for every role and also on past days, because names
are read when a page is drawn, never stored in a record. Empty = the old label. Display only: usernames, passwords,
access, the stored letters, calculations and the order A, F, M, O, H never change.

* a person ............. `user.label` (as before)
* an exit letter ........ `exit_label("A")` «خروج علی» / «خروج A»; `letter_name("A")` «علی» / «A»
* the words «مالک», «مدیر مرکزی», «حسابدار» in the app's own texts name ONE person, so they show that person's name:
    - template text: automatic (NamesLoader below; write the plain word in the template)
    - Python text without data: `named("فقط مالک.")`; an f-string with data: f"… {OWNER} …" (never `named` on a text
      that contains data the user typed: a counterparty «مالک ساختمان» must stay as it is)
  «مدیر شعبه» and «شریک» are roles of several people and stay roles; the people themselves show by their own name.
"""
import re
import threading

from django.core.signals import request_finished, request_started
from django.template.loaders.app_directories import Loader as AppLoader
from django.template.loaders.filesystem import Loader as FileLoader
from django.utils.functional import lazy

LETTERS = ("A", "F", "M", "O", "H")
ROLE_WORDS = {"owner": "مالک", "central_manager": "مدیر مرکزی", "accountant": "حسابدار"}      # one person each
_WORD_ROLE = {w: r for r, w in ROLE_WORDS.items()}
# a whole word: no letter or half-space on either side («مالکیت», «مالک‌ها» are other words)
_WORDS = re.compile(r"(?<![\w‌])(" + "|".join(sorted(_WORD_ROLE, key=len, reverse=True)) + r")(?![\w‌])")

_state = threading.local()


def clear(**kwargs):
    _state.names = None


def _start(**kwargs):
    _state.active, _state.names = True, None


def _finish(**kwargs):
    _state.active, _state.names = False, None


request_started.connect(_start, dispatch_uid="names_start")
request_finished.connect(_finish, dispatch_uid="names_finish")


def _load():
    """{"owner": name, …, "A": name, …} — read once per request; outside a request always fresh."""
    names = getattr(_state, "names", None)
    if names is not None and getattr(_state, "active", False):
        return names
    from apps.accounts.models import User
    from apps.finance.models import ExitName
    found = {}
    for role, name in User.objects.filter(is_active=True, role__in=ROLE_WORDS).values_list("role", "display_name"):
        found.setdefault(role, []).append(name.strip())
    names = {r: v[0] for r, v in found.items() if len(v) == 1 and v[0]}       # several people: the role word stays
    names.update({n.letter: n.name for n in ExitName.objects.all() if n.name})
    _state.names = names
    return names


def role_name(role):
    return _load().get(role) or ROLE_WORDS[role]


def letter_name(code):
    return _load().get(code) or code if code in LETTERS else code


def exit_label(code):
    from apps.finance.models import SourceExit
    name = _load().get(code) if code in LETTERS else None
    return f"خروج {name}" if name else dict(SourceExit.Title.choices).get(code, code)


def exit_labels():
    """{letter: label} of every exit title, in the fixed order (A, F, M, O, H, «خروج مرکزی»)."""
    from apps.finance.models import SourceExit
    return {c: exit_label(c) for c, _ in SourceExit.Title.choices}


def named_now(text):
    return _WORDS.sub(lambda m: role_name(_WORD_ROLE[m[1]]), str(text)) if text else text


named = lazy(named_now, str)              # the app's own text (no user data): the names are read each time it is shown
_role = lazy(role_name, str)
OWNER, CENTRAL, ACCOUNTANT = _role("owner"), _role("central_manager"), _role("accountant")

# ------------------------------------------------------------------ audit page
# Old audit summaries are never rewritten; the page shows today's names in the app's own phrases inside them. Only these
# exact phrases (a summary also holds typed text).
_AUDIT = re.compile(r"(?<![\w‌])(مقدار|حذف|توسط|پاسخ|تأیید|تصمیم|ثبت|حساب) مالک(?![\w‌])")
_AUDIT_EXIT = re.compile(r"(?<![\w‌])خروج ([AFMOH])(?![\w‌])")


def audit_text(text):
    text = _AUDIT.sub(lambda m: f"{m[1]} {role_name('owner')}", text or "")
    text = text.replace("به مالک:", f"به {role_name('owner')}:")
    text = text.replace("قیمت‌ها را مالک وارد می‌کند", f"قیمت‌ها را {role_name('owner')} وارد می‌کند")      # T-092 seed note
    return _AUDIT_EXIT.sub(lambda m: exit_label(m[1]), text)


# ------------------------------------------------------------------ templates
_TAGS = re.compile(r"({%.*?%}|{{.*?}}|{#.*?#})", re.S)
NO_NAMES = ("accounts/user_form.html", "accounts/user_list.html")      # the role itself is meant there


def template_source(source):
    """The role words of a template's own text (never inside a tag or a variable) become {% person_word %}."""
    if not _WORDS.search(source):
        return source
    parts = _TAGS.split(source)
    for i in range(0, len(parts), 2):
        parts[i] = _WORDS.sub(lambda m: '{% person_word "' + _WORD_ROLE[m[1]] + '" %}', parts[i])
    return "".join(parts)


class _NamesMixin:
    def get_contents(self, origin):
        source = super().get_contents(origin)
        return source if origin.template_name in NO_NAMES else template_source(source)


class NamesFileLoader(_NamesMixin, FileLoader):
    pass


class NamesAppLoader(_NamesMixin, AppLoader):
    """App templates of this project; Django's own (admin …) contain none of the words."""
