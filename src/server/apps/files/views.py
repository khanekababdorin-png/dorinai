"""Branch files. Every view is scoped to ONE branch on the server (branch_access / owner_required).
There is no public URL for a stored file: downloads are streamed by `download` after the access check."""
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.permissions import branch_access, owner_required
from apps.branch.forms import VoidForm
from apps.branch.services import BusinessError
from apps.core import jalali
from apps.core.models import Location
from . import services
from .forms import MessageForm, ReplyForm, UploadForm
from .models import Attachment, BranchMessage


def _detail_url(loc, obj):
    """Where to go back after uploading a file for a record."""
    key = services.link_key(obj).split(":")[0]
    name = {"closing": "branch:closing_detail",
            "invoice": "central:invoice_detail", "central_payment": "central:payment_detail"}[key]
    if key == "expense":   # the expense list of that day (the edit page is only open inside the edit window)
        return f"{reverse('branch:expense_list', kwargs={'location_code': loc.code})}?date={jalali.format_input(obj.expense_date)}"
    return reverse(name, kwargs={"location_code": loc.code, "pk": obj.pk})


@branch_access()
def branch_files(request):
    loc = request.location
    link_raw = request.GET.get("link") or request.POST.get("link", "")
    linked = services.resolve_link(loc, link_raw)
    form = UploadForm(request.POST or None, request.FILES or None) if request.can_write else None
    if request.method == "POST":
        if not request.can_write:
            raise Http404
        if form.is_valid():
            try:
                att = services.save_upload(request, location=loc, f=form.cleaned_data["file"],
                                           title=form.cleaned_data["title"], linked=linked)
            except BusinessError as e:
                form.add_error("file", str(e))
            else:
                messages.success(request, f"فایل «{att.original_name}» بارگذاری شد.")
                if linked is not None:
                    return redirect(_detail_url(loc, linked))
                return redirect("files:branch_list", location_code=loc.code)
    qs = Attachment.objects.filter(location=loc, is_void=False).select_related("created_by", "linked_type")
    page = Paginator(qs, 30).get_page(request.GET.get("page"))
    for a in page:
        a.link_label = services.link_label(a)
    return render(request, "files/branch_list.html", {
        **_message_context(request, loc),
        "form": form, "page": page, "linked": linked, "link_raw": services.link_key(linked) if linked else "",
        "linked_label": services.LINK_LABELS[services.link_key(linked).split(":")[0]] if linked else "",
        "max_mb": services.max_bytes() // (1024 * 1024)})


def _message_form(request, loc, data=None):
    """«پیام به مالک» is sent only by the branch's own manager (not by the owner viewing the branch page)."""
    if not request.user.manages_branch(loc):       # T-059: the branch's manager or a partner
        return None
    files_qs = Attachment.objects.filter(location=loc, is_void=False).order_by("-created_at")[:30]
    files_qs = Attachment.objects.filter(pk__in=[a.pk for a in files_qs]).order_by("-created_at")
    return MessageForm(data, files_qs=files_qs, auto_id="id_msg_%s")


def _message_context(request, loc, form=None):
    """T-009: this branch's messages (never another branch's) with the owner's replies, newest first."""
    msgs = BranchMessage.objects.filter(location=loc).select_related("created_by", "attachment")
    return {"message_form": form or _message_form(request, loc),
            "branch_messages": Paginator(msgs, 20).get_page(request.GET.get("mpage"))}


@branch_access(write=True)
def message_send(request):
    loc = request.location
    form = _message_form(request, loc, request.POST if request.method == "POST" else None)
    if form is None:
        raise Http404
    if request.method == "POST" and form.is_valid():
        try:
            services.create_message(request, location=loc, text=form.cleaned_data["text"],
                                    attachment=form.cleaned_data["attachment"])
        except BusinessError as e:
            form.add_error("text", str(e))
        else:
            messages.success(request, "پیام برای مالک فرستاده شد.")
            return redirect(f"{reverse('files:branch_list', kwargs={'location_code': loc.code})}#messages")
    if request.method != "POST":
        return redirect("files:branch_list", location_code=loc.code)
    # invalid: show the files page again with the errors kept in the message box
    qs = Attachment.objects.filter(location=loc, is_void=False).select_related("created_by", "linked_type")
    page = Paginator(qs, 30).get_page(None)
    for a in page:
        a.link_label = services.link_label(a)
    return render(request, "files/branch_list.html", {
        **_message_context(request, loc, form), "form": UploadForm(), "page": page, "linked": None, "link_raw": "",
        "linked_label": "", "max_mb": services.max_bytes() // (1024 * 1024)})


@branch_access()
def download(request, pk):
    att = get_object_or_404(Attachment, pk=pk, location=request.location)
    if att.is_void and not request.user.is_owner:
        raise Http404
    inline = request.GET.get("inline") == "1" and att.content_type in services.INLINE_TYPES
    try:
        fh = att.file.open("rb")
    except FileNotFoundError:
        raise Http404
    resp = FileResponse(fh, as_attachment=not inline, filename=att.original_name, content_type=att.content_type)
    resp["X-Content-Type-Options"] = "nosniff"
    if inline and att.content_type.startswith("image/"):
        # A viewed image can never run scripts in our origin. (PDFs are shown by the browser's own viewer.)
        resp["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'"
    return resp


@branch_access(write=True)
def void(request, pk):
    loc = request.location
    att = get_object_or_404(Attachment, pk=pk, location=loc)
    back = reverse("files:branch_list", kwargs={"location_code": loc.code})
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.void_attachment(request, att, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "فایل باطل شد (حذف نشده و در سوابق باقی می‌ماند).")
        return redirect(back)
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "ابطال فایل", "what": att.original_name, "back_url": back})


@owner_required
def owner_files(request):
    """The owner sees the files of every branch."""
    qs = Attachment.objects.filter(is_void=False).select_related("location", "created_by", "linked_type")
    code = request.GET.get("branch", "")
    branches = Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True)
    if code:
        qs = qs.filter(location__code=code)
    page = Paginator(qs, 50).get_page(request.GET.get("page"))
    for a in page:
        a.link_label = services.link_label(a)
    return render(request, "files/owner_list.html", {"page": page, "branches": branches, "branch": code})


# ------------------------------------------------------------------ owner: «پیام‌های شعب» (T-009)

@owner_required
def owner_messages(request):
    qs = BranchMessage.objects.select_related("location", "created_by", "attachment", "replied_by")
    code = request.GET.get("branch", "")
    status = request.GET.get("status", "")
    if code:
        qs = qs.filter(location__code=code)
    if status == "unread":
        qs = qs.filter(read_by_owner_at__isnull=True)
    branches = Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True)
    return render(request, "files/owner_messages.html", {
        "page": Paginator(qs, 30).get_page(request.GET.get("page")), "branches": branches, "branch": code,
        "status": status, "unread": services.unread_message_count(), "reply_form": ReplyForm()})


def _owner_back(request):
    nxt = request.POST.get("next", "")
    return nxt if nxt.startswith("/owner/messages/") else reverse("owner:messages")


@owner_required
@require_POST
def owner_message_read(request, pk):
    services.mark_message_read(request, get_object_or_404(BranchMessage, pk=pk))
    messages.success(request, "پیام خوانده‌شده علامت خورد.")
    return redirect(_owner_back(request))


@owner_required
@require_POST
def owner_message_reply(request, pk):
    m = get_object_or_404(BranchMessage, pk=pk)
    form = ReplyForm(request.POST)
    if form.is_valid():
        try:
            services.reply_message(request, m, form.cleaned_data["reply"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, f"پاسخ برای شعبه {m.location.name} ثبت شد.")
    else:
        messages.error(request, "متن پاسخ را بنویسید (حداکثر ۲۰۰۰ نویسه).")
    return redirect(_owner_back(request))
