from django import forms

from .services import ACCEPT_ATTR


class UploadForm(forms.Form):
    file = forms.FileField(label="فایل یا عکس", widget=forms.ClearableFileInput(attrs={"accept": ACCEPT_ATTR}))
    title = forms.CharField(label="توضیح (اختیاری)", max_length=200, required=False,
                            widget=forms.TextInput(attrs={"autocomplete": "off", "data-suggest": "file.title"}))


class MultiFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultiFileField(forms.FileField):
    """Several files in one field; `cleaned_data` = a list (T-093c)."""
    def __init__(self, *args, accept=ACCEPT_ATTR, **kwargs):
        kwargs.setdefault("widget", MultiFileInput(attrs={"accept": accept}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        files = [f for f in (data if isinstance(data, (list, tuple)) else [data]) if f]
        if not files:
            super().clean(None, initial)            # «required»
            return []
        return [super(MultiFileField, self).clean(f, initial) for f in files]


class ReplyMessageForm(forms.Form):
    text = forms.CharField(label="متن پیام", max_length=2000,
                           widget=forms.Textarea(attrs={"rows": 4, "maxlength": "2000", "dir": "auto"}))
    files = MultiFileField(label="عکس یا فایل (اختیاری)", required=False)


class NewMessageForm(ReplyMessageForm):
    """T-093c: the sender ticks one or several recipients; only the people this sender may write to are listed
    (messaging.allowed_recipients), the service checks them again."""
    to = forms.ModelMultipleChoiceField(label="گیرنده", queryset=None, widget=forms.CheckboxSelectMultiple,
                                        error_messages={"required": "گیرنده را انتخاب کنید.",
                                                        "invalid_choice": "این گیرنده مجاز نیست.",
                                                        "invalid_pk_value": "این گیرنده مجاز نیست."})
    field_order = ["to", "text", "files"]

    def __init__(self, *args, sender, **kwargs):
        from .messaging import allowed_recipients, person_label
        super().__init__(*args, **kwargs)
        self.fields["to"].queryset = allowed_recipients(sender)
        self.fields["to"].label_from_instance = person_label
