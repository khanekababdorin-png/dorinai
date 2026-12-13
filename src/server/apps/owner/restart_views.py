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
    rows = [{"t": t, "op": t.current(), "balance": t.balance(), "can_undo": svc.can_undo(t)} for t in svc.all_targets()]
    groups = [("منابع اصلی شعب", [r for r in rows if r["t"].kind == "source"]),
              ("حساب شعبه‌ها با مرکزی", [r for r in rows if r["t"].kind == "central"]),
              ("حساب طرف‌حساب‌ها (مرکزی و هر شعبه جدا)", [r for r in rows if r["t"].kind == "party"])]
    return render(request, "owner/restart_list.html", {"groups": groups})


@owner_required
def restart_detail(request, kind, pk):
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
