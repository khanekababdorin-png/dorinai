"""T-093c part C: the pages of the messages (rules: apps.files.messaging). Every signed-in role; a message the user may not
see is 404, its files too."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from apps.branch.services import BusinessError
from . import messaging
from .forms import NewMessageForm, ReplyMessageForm
from .models import MessageFile
from .views import serve_file

PER_PAGE = 30


def _row(m, *, box, unread=False, seen=()):
    """One line of a list. Only the sender and the owner see the names of the recipients (a branch manager never learns
    that another branch got the same message)."""
    people = [messaging.person_label(r.user) for r in m.recipients.all()] if box != "inbox" else []
    return {"m": m, "from": messaging.person_label(m.sender), "to": people, "unread": unread, "seen": seen,
            "url": reverse("msgs:detail", args=[m.pk])}


def _list(request, box, title, page, rows):
    return render(request, "files/msg_list.html", {"box": box, "title": title, "page": page, "rows": rows,
                                                   "all_tab": request.user.is_partner})      # T-100: partners


@login_required
@never_cache
def inbox(request):
    page = Paginator(messaging.inbox(request.user), PER_PAGE).get_page(request.GET.get("page"))
    return _list(request, "inbox", "پیام‌ها", page,
                 [_row(r.message, box="inbox", unread=r.read_at is None) for r in page])


@login_required
@never_cache
def sent(request):
    page = Paginator(messaging.sent(request.user).select_related("sender__location"), PER_PAGE).get_page(request.GET.get("page"))
    return _list(request, "sent", "پیام‌های فرستاده‌شده", page, [_row(m, box="sent", seen=messaging.seen(request.user, m)) for m in page])


@login_required
@never_cache
def everyone(request):
    """«همه‌ی پیام‌ها»: the owner and (T-100) the partners; everyone else 404."""
    if not messaging.sees_all(request.user):
        raise Http404
    page = Paginator(messaging.others(request.user), PER_PAGE).get_page(request.GET.get("page"))
    return _list(request, "all", "همه‌ی پیام‌ها", page, [_row(m, box="all") for m in page])


@login_required
@never_cache
def new(request):
    form = NewMessageForm(request.POST or None, request.FILES or None, sender=request.user,
                          initial={"to": [p for p in request.GET.getlist("to") if p.isdigit()]})
    if request.method == "POST" and form.is_valid():
        try:
            messaging.send(request, to=form.cleaned_data["to"], text=form.cleaned_data["text"], files=form.cleaned_data["files"])
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, "پیام فرستاده شد.")
            return redirect("msgs:sent")
    return render(request, "files/msg_new.html", {"form": form})


def _visible_or_404(request, pk):
    return get_object_or_404(messaging.visible_to(request.user).select_related("sender__location"), pk=pk)


@login_required
@never_cache
def detail(request, pk):
    """The conversation (only the messages this user may see) with the reply form; opening it = read."""
    m = _visible_or_404(request, pk)
    form = ReplyMessageForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if not messaging.can_reply(request.user, m):
            raise Http404
        if form.is_valid():
            try:
                messaging.reply(request, m, text=form.cleaned_data["text"], files=form.cleaned_data["files"])
            except BusinessError as e:
                form.add_error(None, str(e))
            else:
                messages.success(request, "پاسخ فرستاده شد.")
                return redirect("msgs:detail", pk=pk)
    talk = list(messaging.conversation(request.user, m))
    for x in talk:
        messaging.mark_read(request.user, x)
        x.mine = x.sender_id == request.user.pk
        x.seen = messaging.seen(request.user, x)                       # T-107c: «دیده شد», for the sender only
        x.from_label = messaging.person_label(x.sender)
        x.to_labels = ([messaging.person_label(r.user) for r in x.recipients.all()]
                       if x.mine or messaging.sees_all(request.user) else [])
    # the reply answers the newest message somebody else sent me in this conversation
    last = next((x for x in reversed(talk) if messaging.can_reply(request.user, x)), None)
    return render(request, "files/msg_detail.html", {
        "talk": talk, "form": form if last else None, "reply_url": reverse("msgs:detail", args=[last.pk]) if last else "",
        "reply_to": messaging.person_label(last.sender) if last else "",
        "back": reverse("msgs:inbox" if any(r.user_id == request.user.pk for x in talk for r in x.recipients.all())
                        else "msgs:sent" if any(x.mine for x in talk) else "msgs:all")})


@login_required
def file(request, pk):
    f = get_object_or_404(MessageFile.objects.select_related("message"), pk=pk)
    if not messaging.can_see(request.user, f.message):
        raise Http404
    return serve_file(request, f)
