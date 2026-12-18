from django import forms
from django.contrib.auth import password_validation

from apps.core.models import Location
from .models import Role, User


class LoginForm(forms.Form):
    username = forms.CharField(label="نام کاربری", max_length=150,
                               widget=forms.TextInput(attrs={"autocomplete": "username", "dir": "ltr",
                                                             "autocapitalize": "none", "spellcheck": "false"}))
    password = forms.CharField(label="رمز عبور", strip=False,
                               widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "dir": "ltr"}))


def _branch_choices():
    return Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True)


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


class UserCreateForm(_PasswordPairMixin, forms.Form):
    """Owner creates branch managers (and, later, the central manager)."""
    username = forms.RegexField(label="نام کاربری (لاتین)", max_length=150, regex=r"^[A-Za-z0-9_.-]{3,150}$",
                                error_messages={"invalid": "فقط حروف لاتین، عدد و . _ - (حداقل ۳ حرف)."},
                                widget=forms.TextInput(attrs={"dir": "ltr", "autocomplete": "off",
                                                              "autocapitalize": "none", "spellcheck": "false"}))
    display_name = forms.CharField(label="نام نمایشی", max_length=100, required=False)
    role = forms.ChoiceField(label="نقش", choices=[(Role.BRANCH_MANAGER, Role.BRANCH_MANAGER.label),
                                                   (Role.CENTRAL_MANAGER, Role.CENTRAL_MANAGER.label),   # T-024
                                                   (Role.PARTNER, Role.PARTNER.label)],                  # T-059
                             help_text="شریک: مثل مدیر هر سه شعبه و مدیر مرکزی؛ بدون دسترسی به صفحه‌های مالک.")
    location = forms.ModelChoiceField(label="شعبه", queryset=Location.objects.none(), empty_label="— انتخاب شعبه —",
                                      required=False, help_text="فقط برای مدیر شعبه لازم است.")
    password1 = forms.CharField(label="رمز عبور", strip=False, help_text=PASSWORD_HELP,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "dir": "ltr"}))
    password2 = forms.CharField(label="تکرار رمز عبور", strip=False,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "dir": "ltr"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["location"].queryset = _branch_choices()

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
        elif self.cleaned_data.get("role") in (Role.CENTRAL_MANAGER, Role.PARTNER):   # T-059: no single branch
            self.cleaned_data["location"] = None
        self._clean_password_pair(User(username=self.cleaned_data.get("username", ""),
                                       display_name=self.cleaned_data.get("display_name", "")))
        return self.cleaned_data


class UserEditForm(forms.Form):
    display_name = forms.CharField(label="نام نمایشی", max_length=100, required=False)
    # T-059 (owner, D-071): the role is selectable on edit too (e.g. manager -> «شریک»); a branch manager needs a branch
    role = forms.ChoiceField(label="نقش", choices=UserCreateForm.base_fields["role"].choices,
                             help_text=UserCreateForm.base_fields["role"].help_text)
    location = forms.ModelChoiceField(label="شعبه", queryset=Location.objects.none(), empty_label="— انتخاب شعبه —",
                                      required=False, help_text="فقط برای مدیر شعبه لازم است.")

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["location"].queryset = _branch_choices()

    def clean(self):
        super().clean()
        if self.cleaned_data.get("role") == Role.BRANCH_MANAGER:
            if not self.cleaned_data.get("location"):
                self.add_error("location", "برای مدیر شعبه، انتخاب شعبه الزامی است.")
        else:
            self.cleaned_data["location"] = None
        return self.cleaned_data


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
