from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST
from django.views.decorators.debug import sensitive_post_parameters

from apps.core import audit
from apps.core.daily import today_sentence
from apps.core.models import AuditLog
from .forms import (DisplayNameForm, ExitNamesForm, LoginForm, OwnPasswordChangeForm, PasswordResetByOwnerForm,
                    UserCreateForm, UserEditForm)
from .models import LoginAttempt, Role, User
from .permissions import owner_required
from .services import login_lock_minutes_left


def _user_snapshot(u):
    return {"username": u.username, "display_name": u.display_name, "role": u.role,
            "location": u.location.code if u.location_id else None, "is_active": u.is_active,
            "exit_access": u.exit_access, "exit_letter": u.exit_letter,                  # T-074 (D-093)
            "central_debt_accounts": sorted(u.central_debt_accounts.values_list("pk", flat=True)) if u.pk else []}  # T-092b


@sensitive_post_parameters("password")
@csrf_protect
@never_cache
def login_view(request):
    if request.user.is_authenticated:
        return redirect("core:home")
    form = LoginForm(request.POST or None)
    error = None
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"].strip()
        ip = audit.client_ip(request)
        minutes_left = login_lock_minutes_left(username, ip)
        if minutes_left:
            audit.log(request, "auth.login_locked", summary=f"نام کاربری: {username}")
            error = (f"به دلیل چند رمز اشتباه، ورود با این نام کاربری از این دستگاه برای {minutes_left} دقیقه "
                     "متوقف شده است. بعد از آن دوباره امتحان کنید.")
        else:
            user = authenticate(request, username=username, password=form.cleaned_data["password"])
            LoginAttempt.objects.create(username=username, ip_address=ip, success=user is not None)
            if user is None:
                audit.log(request, "auth.login_failed", summary=f"نام کاربری: {username}")
                error = "نام کاربری یا رمز عبور درست نیست."
            else:
                login(request, user)
                audit.log(request, "auth.login", actor=user,
                          location=user.location, summary=f"{user.label} وارد شد.")
                nxt = request.GET.get("next", "")
                if nxt.startswith("/") and not nxt.startswith("//"):
                    return redirect(nxt)
                return redirect("core:home")
    return render(request, "accounts/login.html", {"form": form, "error": error,
                                                   "daily_sentence": today_sentence()})   # T-041


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        audit.log(request, "auth.logout", summary=f"{request.user.label} خارج شد.")
    logout(request)
    return redirect("accounts:login")


# ------------------------------------------------------------------ owner-only user management

@owner_required
def user_list(request):
    users = User.objects.select_related("location").order_by("-is_active", "role", "location__sort_order", "username")
    return render(request, "accounts/user_list.html", {
        "users": users, "online_minutes": User.ONLINE_MINUTES,
        "online_count": sum(1 for u in users if u.is_active and u.is_online)})


@owner_required
@sensitive_post_parameters("password1", "password2")
def user_create(request):
    form = UserCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        with transaction.atomic():
            user = User(username=d["username"], display_name=d["display_name"], role=d["role"],
                        location=d["location"], exit_access=d["exit_access"], exit_letter=d["exit_letter"])
            user.set_password(d["password1"])
            user.full_clean()
            user.save()
            user.central_debt_accounts.set(d["central_debt_accounts"])          # T-092b (default none)
            audit.log(request, "user.create", obj=user, location=user.location,
                      summary=f"کاربر {user.username} ({user.get_role_display()} {user.location}) ایجاد شد.",
                      after=_user_snapshot(user))
        messages.success(request, f"کاربر «{user.username}» ایجاد شد.")
        return redirect("accounts:user_list")
    return render(request, "accounts/user_form.html", {"form": form, "title": "ایجاد کاربر جدید"})


def effective_exit_access(user):
    """T-089: what the form shows = what the user really has (finance.services.exit_scope): a partner always «همه»,
    the central manager and the accountant «هیچ»; a branch manager its stored choice."""
    from .models import ExitAccess
    if user.role == Role.PARTNER:
        return ExitAccess.FULL
    if user.role != Role.BRANCH_MANAGER:
        return ExitAccess.NONE
    return user.exit_access


def _save_debt_ticks(user, form):
    """T-092b (owner): the ticked central counterparties of a branch manager. A tick on an account that is inactive
    now (not offered in the form) is kept, so an unrelated save never drops it; any other role keeps none."""
    chosen = list(form.cleaned_data["central_debt_accounts"])
    if user.role == Role.BRANCH_MANAGER:
        offered = form.fields["central_debt_accounts"].queryset
        chosen += list(user.central_debt_accounts.exclude(pk__in=offered.values("pk")))
    user.central_debt_accounts.set(chosen)


def _managed_user(pk):
    # The owner manages non-owner accounts here. The owner's own password has its own page.
    return get_object_or_404(User.objects.exclude(role=Role.OWNER), pk=pk)


def _owner_name_edit(request, user):
    """T-093c (owner): the owner's own account in the user form = the display name only."""
    form = DisplayNameForm(request.POST or None, initial={"display_name": user.display_name})
    if request.method == "POST" and form.is_valid():
        before = _user_snapshot(user)
        with transaction.atomic():
            user.display_name = form.cleaned_data["display_name"].strip()
            user.save(update_fields=["display_name"])
            audit.log(request, "user.update", obj=user, summary=f"نام نمایشی کاربر {user.username} ویرایش شد.",
                      before=before, after=_user_snapshot(user))
        messages.success(request, "تغییرات ذخیره شد.")
        return redirect("accounts:user_list")
    return render(request, "accounts/user_form.html",
                  {"form": form, "title": f"نام نمایشی {user.username}", "target": user})


@owner_required
def exit_names(request):
    """T-093c (owner): «نام نمایشی» of the exit letters A, F, M, O, H (display only, whole app, past days too)."""
    from apps.branch.services import BusinessError
    from apps.finance.models import ExitName
    from apps.finance.services import set_exit_names
    form = ExitNamesForm(request.POST or None, initial={f"exit_{n.letter}": n.name for n in ExitName.objects.all()})
    if request.method == "POST" and form.is_valid():
        try:
            set_exit_names(request, form.names())
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, "تغییرات ذخیره شد.")
            return redirect("accounts:user_list")
    return render(request, "accounts/user_form.html", {
        "form": form, "title": "نام نمایشی خروج‌ها",
        "note": "این نام‌ها در کل برنامه و روزهای گذشته هم دیده می‌شوند. خالی = همان حرف. حساب‌ها عوض نمی‌شوند."})


@owner_required
def user_edit(request, pk):
    target = get_object_or_404(User, pk=pk)
    if target.role == Role.OWNER:
        return _owner_name_edit(request, target)
    user = _managed_user(pk)
    form = UserEditForm(request.POST or None, user=user,
                        initial={"display_name": user.display_name, "role": user.role, "location": user.location,
                                 "exit_access": effective_exit_access(user), "exit_letter": user.exit_letter,
                                 "central_debt_accounts": list(user.central_debt_accounts.all())})       # T-092b
    if request.method == "POST" and form.is_valid():
        before = _user_snapshot(user)
        with transaction.atomic():
            user.display_name = form.cleaned_data["display_name"]
            user.role = form.cleaned_data["role"]                    # T-059 (D-071)
            user.location = form.cleaned_data["location"]
            user.exit_access = form.cleaned_data["exit_access"]      # T-074 (D-093)
            user.exit_letter = form.cleaned_data["exit_letter"]
            user.full_clean()
            user.save()
            _save_debt_ticks(user, form)                             # T-092b
            audit.log(request, "user.update", obj=user, location=user.location,
                      summary=f"اطلاعات کاربر {user.username} ویرایش شد.",
                      before=before, after=_user_snapshot(user))
        messages.success(request, "تغییرات ذخیره شد.")
        return redirect("accounts:user_list")
    return render(request, "accounts/user_form.html",
                  {"form": form, "title": f"ویرایش کاربر {user.username}", "target": user})


@owner_required
@sensitive_post_parameters("password1", "password2")
def user_password(request, pk=None):
    """Owner sets a new password for a manager (pk) or for the owner's own account (pk=None)."""
    user = request.user if pk is None else _managed_user(pk)
    form = PasswordResetByOwnerForm(request.POST or None, user=user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user.set_password(form.cleaned_data["password1"])
            user.save(update_fields=["password"])
            audit.log(request, "user.password_change" if pk is None else "user.password_reset", obj=user,
                      location=user.location, summary=f"رمز عبور کاربر {user.username} تغییر کرد.")
        if pk is None:
            update_session_auth_hash(request, user)  # keep the owner logged in on this device
        messages.success(request, "رمز عبور تغییر کرد. نشست‌های قبلی این کاربر بسته شد.")
        return redirect("accounts:user_list")
    return render(request, "accounts/user_password.html", {"form": form, "target": user})


@login_required
@never_cache
@sensitive_post_parameters("current_password", "password1", "password2")
def password_change(request):
    """Any signed-in user (owner, central manager, branch manager, staff) changes their OWN password only.
    There is no user id in the URL, so no one can reach another account's password here. Passwords are stored
    as PBKDF2 hashes and are never shown to anyone."""
    user = request.user
    form = OwnPasswordChangeForm(request.POST or None, user=user)
    since = timezone.now() - timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
    failures = AuditLog.objects.filter(actor=user, action="user.password_change_failed", created_at__gte=since).count()
    if request.method == "POST" and failures >= settings.LOGIN_MAX_FAILURES:
        # Same limit as the login page: too many wrong current passwords -> wait.
        form.is_valid()
        form.errors.clear()
        form.add_error(None, f"تلاش‌های ناموفق زیاد بود. {settings.LOGIN_LOCK_MINUTES} دقیقه‌ی دیگر دوباره امتحان کنید.")
    elif request.method == "POST":
        if form.is_valid():
            with transaction.atomic():
                user.set_password(form.cleaned_data["password1"])
                user.save(update_fields=["password"])
                audit.log(request, "user.password_change", obj=user, location=user.location,
                          summary=f"کاربر {user.username} رمز عبور خودش را تغییر داد.")
            update_session_auth_hash(request, user)   # stay signed in here; other sessions of this user end
            messages.success(request, "رمز عبور شما با موفقیت تغییر کرد. از این پس با رمز جدید وارد شوید.")
            return redirect("core:home")
        if form.has_error("current_password", "wrong_current"):
            audit.log(request, "user.password_change_failed", obj=user, location=user.location,
                      summary=f"تلاش ناموفق تغییر رمز برای {user.username} (رمز فعلی نادرست).")
    return render(request, "accounts/password_change.html", {"form": form})


@owner_required
@require_POST
def user_toggle_active(request, pk):
    user = _managed_user(pk)
    before = _user_snapshot(user)
    with transaction.atomic():
        user.is_active = not user.is_active
        user.save(update_fields=["is_active"])
        if not user.is_active:
            # Close every open session of this user immediately.
            from django.contrib.sessions.models import Session
            for s in Session.objects.filter(expire_date__gte=timezone.now()):
                if str(s.get_decoded().get("_auth_user_id")) == str(user.pk):
                    s.delete()
        audit.log(request, "user.activate" if user.is_active else "user.deactivate", obj=user,
                  location=user.location, before=before, after=_user_snapshot(user),
                  summary=f"کاربر {user.username} {'فعال' if user.is_active else 'غیرفعال'} شد.")
    messages.success(request, f"کاربر «{user.username}» {'فعال' if user.is_active else 'غیرفعال'} شد.")
    return redirect("accounts:user_list")
