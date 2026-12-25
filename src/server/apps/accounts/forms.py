from django import forms
from django.contrib.auth import password_validation

from apps.core.models import Location
from apps.core.names import LETTERS, letter_name
from .models import ExitAccess, Role, User


class LoginForm(forms.Form):
    username = forms.CharField(label="نام کاربری", max_length=150,
                               widget=forms.TextInput(attrs={"autocomplete": "username", "dir": "ltr",
                                                             "autocapitalize": "none", "spellcheck": "false"}))
    password = forms.CharField(label="رمز عبور", strip=False,
                               widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "dir": "ltr"}))


def _branch_choices():
    return Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True)


# T-074 (owner, D-093): a branch manager's exit access, chosen by the owner (rule: finance.services.exit_scope)
def _partner_letters():      # finance.SourceExit.Title without «خروج مرکزی»; T-093c: the letter + its display name
    return [(c, c if letter_name(c) == c else f"{letter_name(c)} ({c})") for c in LETTERS]


PARTNER_OWN_LETTERS = ("A", "F", "M")       # T-084 (owner): the partners' shared letters (= finance APPROVED home rule)


class _ExitAccessMixin:
    def _add_exit_fields(self):
        self.fields["exit_access"] = forms.ChoiceField(
            label="دسترسی خروج‌ها (فقط مدیر شعبه)", choices=ExitAccess.choices, initial=ExitAccess.NONE, required=False,
            widget=forms.RadioSelect,
            help_text="شریک همیشه «همه‌ی خروج‌ها» را دارد. مدیر مرکزی و حسابدار: «هیچ».")
        self.fields["exit_letter"] = forms.ChoiceField(
            label="خروج خودش (برای «فقط خروج خودش»، یا حرف شریک)", choices=[("", "— انتخاب —"), *_partner_letters()],
            required=False,
            help_text="مثلاً فاطمی: H — شاهین: O. فقط خروجی که در همان شعبه تعریف شده است. "
                      "شریک: حرف خود او (A، F یا M) فقط برای «خروج شما» در داشبورد؛ دسترسی‌اش عوض نمی‌شود.")

    def _clean_exit_fields(self):
        d = self.cleaned_data
        d["exit_access"] = d.get("exit_access") or ExitAccess.NONE      # empty = «هیچ» (the safe default)
        if d.get("role") == Role.PARTNER:
            # T-084 (owner): a partner's OWN letter (A / F / M) — display only, for «خروج شما» on the home page.
            # A partner still sees every exit (exit_scope ignores both fields for a partner); access unchanged.
            # T-089 (owner): the REAL cause of «saved, came back, old value there» — this line stored «هیچ» for a
            # partner whatever the owner chose. A partner always sees and records every exit (exit_scope), so the
            # stored value is now «همه» and the form shows exactly that (the choice is not editable for a partner).
            d["exit_access"] = ExitAccess.FULL
            if d.get("exit_letter") and d["exit_letter"] not in PARTNER_OWN_LETTERS:
                self.add_error("exit_letter", "برای شریک فقط یکی از A، F یا M.")
            return
        if d.get("role") != Role.BRANCH_MANAGER:
            d["exit_access"], d["exit_letter"] = ExitAccess.NONE, ""
            return
        if d.get("exit_access") != ExitAccess.OWN:
            d["exit_letter"] = ""
            return
        loc = d.get("location")
        if not d.get("exit_letter"):
            self.add_error("exit_letter", "برای «فقط خروج خودش» حرف خروج را انتخاب کنید.")
        elif loc is not None and d["exit_letter"] not in (loc.exit_titles or ""):
            self.add_error("exit_letter", f"خروج «{d['exit_letter']}» در شعبه‌ی {loc.name} تعریف نشده است.")


class _CentralDebtField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return obj.counterparty.name


class _CentralDebtMixin:
    """T-092b (owner): which central counterparties' current debt a branch manager sees (name + debt only, where they
    pay them). Default none; only the owner (this form is owner_required). Rule: parties.services.manager_central_debts."""
    def _add_debt_field(self):
        from apps.parties.services import central_purchase_accounts
        self.fields["central_debt_accounts"] = _CentralDebtField(
            label="بدهی مرکزی به این طرف‌حساب‌ها را ببیند (فقط مدیر شعبه)", queryset=central_purchase_accounts(),
            required=False, widget=forms.CheckboxSelectMultiple,   # page: accounts/_debt_ticks.html
            help_text="فقط نام و بدهی فعلی مرکزی، کنار پرداخت به آن طرف‌حساب؛ بدون فاکتور و سابقه. پیش‌فرض: هیچ‌کدام.")

    def _clean_debt_field(self):
        if self.cleaned_data.get("role") != Role.BRANCH_MANAGER:
            self.cleaned_data["central_debt_accounts"] = []


class _PasswordPairMixin:
    def _clean_password_pair(self, user):
        p1 = self.cleaned_data.get("password1")
        p2 = self.cleaned_data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "دو رمز واردشده یکسان نیستند.")
        elif p1:
            try:
                password_validation.validate_password(p1, user)
            except forms.ValidationError as e:
                self.add_error("password1", e)


PASSWORD_HELP = "حداقل ۱۰ کاراکتر؛ فقط عدد یا رمزهای رایج پذیرفته نمی‌شوند."


class UserCreateForm(_ExitAccessMixin, _CentralDebtMixin, _PasswordPairMixin, forms.Form):
    """Owner creates branch managers (and, later, the central manager)."""
    username = forms.RegexField(label="نام کاربری (لاتین)", max_length=150, regex=r"^[A-Za-z0-9_.-]{3,150}$",
                                error_messages={"invalid": "فقط حروف لاتین، عدد و . _ - (حداقل ۳ حرف)."},
                                widget=forms.TextInput(attrs={"dir": "ltr", "autocomplete": "off",
                                                              "autocapitalize": "none", "spellcheck": "false"}))
    display_name = forms.CharField(label="نام نمایشی", max_length=100, required=False)
    role = forms.ChoiceField(label="نقش", choices=[(Role.BRANCH_MANAGER, Role.BRANCH_MANAGER.label),
                                                   (Role.CENTRAL_MANAGER, Role.CENTRAL_MANAGER.label),   # T-024
                                                   (Role.PARTNER, Role.PARTNER.label),                   # T-059
                                                   (Role.ACCOUNTANT, Role.ACCOUNTANT.label)],            # T-077
                             help_text="شریک: مثل مدیر هر سه شعبه و مدیر مرکزی؛ بدون دسترسی به صفحه‌های مالک. "
                                       "حسابدار: فقط مشاهده‌ی سه شعبه و مرکزی (هیچ ثبت و تغییری ندارد).")
    location = forms.ModelChoiceField(label="شعبه", queryset=Location.objects.none(), empty_label="— انتخاب شعبه —",
                                      required=False, help_text="فقط برای مدیر شعبه لازم است.")
    password1 = forms.CharField(label="رمز عبور", strip=False, help_text=PASSWORD_HELP,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "dir": "ltr"}))
    password2 = forms.CharField(label="تکرار رمز عبور", strip=False,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "dir": "ltr"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["location"].queryset = _branch_choices()
        self._add_exit_fields()                     # T-074 (D-093)
        self._add_debt_field()                      # T-092b

    def clean_username(self):
        u = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=u).exists():
            raise forms.ValidationError("این نام کاربری قبلاً ثبت شده است.")
        return u

    def clean(self):
        super().clean()
        # T-024: a branch manager needs a branch; the central manager has none.
        if self.cleaned_data.get("role") == Role.BRANCH_MANAGER and not self.cleaned_data.get("location"):
            self.add_error("location", "برای مدیر شعبه، انتخاب شعبه الزامی است.")
        elif self.cleaned_data.get("role") in (Role.CENTRAL_MANAGER, Role.PARTNER, Role.ACCOUNTANT):   # T-059 / T-077
            self.cleaned_data["location"] = None
        self._clean_exit_fields()                   # T-074 (D-093)
        self._clean_debt_field()                    # T-092b
        self._clean_password_pair(User(username=self.cleaned_data.get("username", ""),
                                       display_name=self.cleaned_data.get("display_name", "")))
        return self.cleaned_data


class UserEditForm(_ExitAccessMixin, _CentralDebtMixin, forms.Form):
    display_name = forms.CharField(label="نام نمایشی", max_length=100, required=False,
                                   help_text="در کل برنامه برای همه دیده می‌شود؛ خالی = مثل قبل.")
    # T-059 (owner, D-071): the role is selectable on edit too (e.g. manager -> «شریک»); a branch manager needs a branch
    role = forms.ChoiceField(label="نقش", choices=UserCreateForm.base_fields["role"].choices,
                             help_text=UserCreateForm.base_fields["role"].help_text)
    location = forms.ModelChoiceField(label="شعبه", queryset=Location.objects.none(), empty_label="— انتخاب شعبه —",
                                      required=False, help_text="فقط برای مدیر شعبه لازم است.")

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["location"].queryset = _branch_choices()
        self._add_exit_fields()                     # T-074 (D-093)
        self._add_debt_field()                      # T-092b

    def clean(self):
        super().clean()
        if self.cleaned_data.get("role") == Role.BRANCH_MANAGER:
            if not self.cleaned_data.get("location"):
                self.add_error("location", "برای مدیر شعبه، انتخاب شعبه الزامی است.")
        else:
            self.cleaned_data["location"] = None
        self._clean_exit_fields()                   # T-074 (D-093)
        self._clean_debt_field()                    # T-092b
        return self.cleaned_data


class DisplayNameForm(forms.Form):
    """T-093c (owner): the owner's own account — only the display name (role, access, username stay as they are)."""
    display_name = forms.CharField(label="نام نمایشی", max_length=100, required=False,
                                   help_text="در کل برنامه برای همه دیده می‌شود. خالی = «مالک».")


class ExitNamesForm(forms.Form):
    """T-093c (owner): «نام نمایشی» of the five exit letters. Display only (finance.services.set_exit_names)."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for c in LETTERS:
            self.fields[f"exit_{c}"] = forms.CharField(
                label=f"خروج {c}", max_length=30, required=False,
                widget=forms.TextInput(attrs={"autocomplete": "off", "placeholder": f"خروج {c}"}))

    def names(self):
        return {c: self.cleaned_data[f"exit_{c}"] for c in LETTERS}


class OwnPasswordChangeForm(_PasswordPairMixin, forms.Form):
    """Every signed-in user (all roles) changes THEIR OWN password: the current password is checked first."""
    current_password = forms.CharField(label="رمز عبور فعلی", strip=False,
                                       widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "dir": "ltr"}))
    password1 = forms.CharField(label="رمز عبور جدید", strip=False, help_text=PASSWORD_HELP,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "dir": "ltr"}))
    password2 = forms.CharField(label="تکرار رمز عبور جدید", strip=False,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "dir": "ltr"}))

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_current_password(self):
        p = self.cleaned_data.get("current_password")
        if not self.user.check_password(p):
            raise forms.ValidationError("رمز عبور فعلی درست نیست.", code="wrong_current")
        return p

    def clean(self):
        super().clean()
        self._clean_password_pair(self.user)
        p1, cur = self.cleaned_data.get("password1"), self.cleaned_data.get("current_password")
        if p1 and cur and p1 == cur:
            self.add_error("password1", "رمز جدید باید با رمز فعلی فرق داشته باشد.")
        return self.cleaned_data


class PasswordResetByOwnerForm(_PasswordPairMixin, forms.Form):
    password1 = forms.CharField(label="رمز عبور جدید", strip=False, help_text=PASSWORD_HELP,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "dir": "ltr"}))
    password2 = forms.CharField(label="تکرار رمز عبور جدید", strip=False,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "dir": "ltr"}))

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        super().clean()
        self._clean_password_pair(self.user)
        return self.cleaned_data
