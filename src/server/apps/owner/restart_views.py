"""T-020 B: owner pages «شروع از صفر» (list + one account). Logic in apps/owner/restart.py; owner only."""
from django import forms
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.permissions import owner_required
from apps.branch.services import BusinessError
from apps.core import jalali
from apps.core.fields import AmountField, JalaliDateField
from . import restart as svc

_TXT = {"autocomplete": "off"}
DIRECTIONS = [("settled", "تسویه (صفر)"), ("we_owe", "دُرین / شعبه بدهکار است"), ("party_owes", "طرف مقابل بدهکار است")]


class RestartForm(forms.Form):
    start_date = JalaliDateField(label="تاریخ شروع از صفر")
    direction = forms.ChoiceField(label="وضعیت مانده‌ی اول", choices=DIRECTIONS, initial="settled", required=False,
                                  widget=forms.RadioSelect)
    amount = AmountField(label="مانده‌ی اول (اختیاری، ریال)", required=False)
    reason = forms.CharField(label="دلیل", max_length=250, widget=forms.TextInput(attrs=_TXT))
    confirm = forms.CharField(label=f"برای تأیید بنویسید: {svc.CONFIRM_RESTART}", max_length=40,
                              widget=forms.TextInput(attrs=_TXT))


class UndoForm(forms.Form):
    reason = forms.CharField(label="دلیل برگشت", max_length=250, widget=forms.TextInput(attrs=_TXT))
    confirm = forms.CharField(label=f"برای تأیید بنویسید: {svc.CONFIRM_UNDO}", max_length=40,
                              widget=forms.TextInput(attrs=_TXT))


def _target(kind, pk):
    if kind not in svc.KINDS:
        raise Http404
    try:
        return svc.get_target(kind, pk)
    except Exception:
        raise Http404


# direction codes per account kind (central uses its own names)
_CENTRAL_DIR = {"settled": "settled", "we_owe": "branch_owes", "party_owes": "central_owes"}


@owner_required
def restart_list(request):
    rows = svc.list_rows(svc.all_targets())
    groups = [("منابع اصلی شعب", [r for r in rows if r["t"].kind == "source"]),
              ("حساب شعبه‌ها با مرکزی", [r for r in rows if r["t"].kind == "central"]),
              ("حساب طرف‌حساب‌ها (مرکزی و هر شعبه جدا)", [r for r in rows if r["t"].kind == "party"])]
    return render(request, "owner/restart_list.html", {"groups": groups})


class CardResetForm(forms.Form):
    reason = forms.CharField(label="دلیل", max_length=250, widget=forms.TextInput(attrs=_TXT))
    confirm = forms.CharField(label="برای تأیید عبارت بالا را بنویسید", max_length=40, widget=forms.TextInput(attrs=_TXT))


@owner_required
def card_reset(request, pk):
    """T-066 (owner, D-082): the two reset buttons of ONE card (owner dashboard): preview, typed confirmation,
    history, undo. Logic in restart.reset_preview / card_reset / undo_restart."""
    t = _target("source", pk)
    url = reverse("owner:card_reset", args=[pk])
    action = request.POST.get("action", "")
    start = None
    raw = request.POST.get("start") or request.GET.get("start")
    if raw:
        try:
            start = jalali.parse(raw)
        except ValueError:
            start = None
    forms_ = {m: CardResetForm(request.POST if action == m else None, prefix=m) for m in (svc.RESET_FULL, svc.RESET_REAL)}
    undo = UndoForm(request.POST if action == "undo" else None)
    if request.method == "POST":
        try:
            if action in forms_ and forms_[action].is_valid():
                d = forms_[action].cleaned_data
                op = svc.card_reset(request, t, mode=action, start_date=start, reason=d["reason"], confirm=d["confirm"])
                messages.success(request, f"{svc.RESET_LABELS[action]} «{t.obj.card_label}» از "
                                          f"{jalali.format_date(op.start_date)} انجام شد؛ سوابق قبلی فقط‌نمایش ماند.")
                return redirect(url)
            if action == "undo" and undo.is_valid():
                svc.undo_restart(request, t, reason=undo.cleaned_data["reason"], confirm=undo.cleaned_data["confirm"])
                messages.success(request, f"ریست «{t.obj.card_label}» برگشت داده شد.")
                return redirect(url)
        except BusinessError as e:
            (forms_.get(action) or undo).add_error(None, str(e))
    return render(request, "owner/card_reset.html", {
        "t": t, "op": t.current(), "balance": t.balance(), "can_undo": svc.can_undo(t), "undo": undo,
        "full": svc.reset_preview(t, svc.RESET_FULL, start), "real": svc.reset_preview(t, svc.RESET_REAL),
        "full_form": forms_[svc.RESET_FULL], "real_form": forms_[svc.RESET_REAL], "start": start,
        "phrases": svc.CONFIRM_RESET, "log": svc.reset_log(t), "archived": svc.archived_records(t)})


@owner_required
def restart_detail(request, kind, pk):
    if kind == "employee":          # finance-reviewer WARN: employees only through «شروع از این موجودی»
        raise Http404
    t = _target(kind, pk)
    url = reverse("owner:restart_detail", args=[kind, pk])
    form = RestartForm(request.POST if request.POST.get("action") == "restart" else None,
                       initial={"start_date": timezone.localdate(), "direction": "settled"})
    undo = UndoForm(request.POST if request.POST.get("action") == "undo" else None)
    if request.method == "POST":
        try:
            if request.POST.get("action") == "restart" and form.is_valid():
                d = form.cleaned_data
                direction = d["direction"] or "settled"
                if kind == "central":
                    direction = _CENTRAL_DIR[direction]
                svc.restart(request, t, start_date=d["start_date"], amount=d["amount"] or 0, direction=direction,
                            reason=d["reason"], confirm=d["confirm"])
                messages.success(request, f"«{t.label}» از {jalali.format_date(d['start_date'])} از صفر شروع شد؛ "
                                          f"سوابق قبلی حفظ شد.")
                return redirect(url)
            if request.POST.get("action") == "undo" and undo.is_valid():
                svc.undo_restart(request, t, reason=undo.cleaned_data["reason"], confirm=undo.cleaned_data["confirm"])
                messages.success(request, f"شروع از صفر «{t.label}» برگشت داده شد.")
                return redirect(url)
        except BusinessError as e:
            (form if request.POST.get("action") == "restart" else undo).add_error(None, str(e))
    return render(request, "owner/restart_detail.html", {
        "t": t, "op": t.current(), "balance": t.balance(), "can_undo": svc.can_undo(t), "form": form, "undo": undo,
        "archived": svc.archived_records(t)})


# ------------------------------------------------------------------ T-089 (owner, D-105): «شروع از این موجودی»

class StartForm(forms.Form):
    day = JalaliDateField(label="روز")
    direction = forms.ChoiceField(label="چه کسی به چه کسی بدهکار است", choices=(), required=False,
                                  widget=forms.RadioSelect)
    amount = AmountField(label="مبلغ درست (ریال)")
    reason = forms.CharField(label="توضیح (اختیاری)", max_length=250, required=False, widget=forms.TextInput(attrs=_TXT))

    def __init__(self, *args, target=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.target = target
        if target is None or not target.has_direction:
            del self.fields["direction"]
        else:
            self.fields["direction"].choices = target.directions()
            self.fields["direction"].required = True
        if target is not None and target.kind == "source":
            self.fields["day"].label = "روز (موجودی پایان همین روز)"


@owner_required
def start_list(request):
    groups = svc.start_targets()
    rows = iter(svc.list_rows([t for _, targets in groups for t in targets]))       # T-109: read together, same order
    groups = [(title, [{"t": t, "op": r["op"], "started": r["can_undo"]} for t, r in zip(targets, rows)])
              for title, targets in groups]
    return render(request, "owner/start_list.html", {"groups": groups})


@owner_required
def start_balance(request, kind, pk):
    """One account: choose the day, type the correct amount (and who owes whom), see the old and new balance, confirm.
    Undo of the last start on the same page. Logic: restart.start_preview / start_from_balance / undo_restart."""
    t = _target(kind, pk)
    url = reverse("owner:start_balance", args=[kind, pk])
    action = request.POST.get("action", "")
    # T-092 (owner): «اصلاح» on the preview returns to the SAME filled form (action "edit": nothing is checked or saved)
    form = StartForm(request.POST if action in ("preview", "confirm", "edit") else None, target=t,
                     initial={"day": timezone.localdate()})
    undo = UndoForm(request.POST if action == "undo" else None)
    preview = None
    if request.method == "POST":
        try:
            if action in ("preview", "confirm") and form.is_valid():
                d = form.cleaned_data
                kw = {"day": d["day"], "amount": d["amount"], "direction": d.get("direction") or None}
                if action == "confirm":
                    svc.start_from_balance(request, t, reason=d["reason"], **kw)
                    messages.success(request, f"«{t.label}» از این موجودی شروع شد؛ سوابق قبلی دست نخورد و قابل برگشت است.")
                    return redirect(url)
                preview = svc.start_preview(request, t, **kw)
            if action == "undo" and undo.is_valid():
                svc.undo_restart(request, t, reason=undo.cleaned_data["reason"], confirm=undo.cleaned_data["confirm"])
                messages.success(request, f"آخرین شروع «{t.label}» برگشت داده شد.")
                return redirect(url)
        except BusinessError as e:
            (undo if action == "undo" else form).add_error(None, str(e))
    return render(request, "owner/start_balance.html", {
        "t": t, "op": t.current(), "balance": t.balance(), "form": form, "preview": preview, "undo": undo,
        "can_undo": svc.can_undo(t), "help": svc.START_HELP[t.kind], "log": svc.reset_log(t)[:10]})
