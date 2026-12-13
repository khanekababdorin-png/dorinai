from django import forms

from .services import ACCEPT_ATTR


class UploadForm(forms.Form):
    file = forms.FileField(label="فایل یا عکس", widget=forms.ClearableFileInput(attrs={"accept": ACCEPT_ATTR}))
    title = forms.CharField(label="توضیح (اختیاری)", max_length=200, required=False,
                            widget=forms.TextInput(attrs={"autocomplete": "off", "data-suggest": "file.title"}))


class MessageForm(forms.Form):
    """«پیام به مالک» (T-009): text required; optionally one file already uploaded for this branch."""
    text = forms.CharField(label="متن پیام", max_length=2000,
                           widget=forms.Textarea(attrs={"rows": 4, "maxlength": "2000", "dir": "auto"}))
    attachment = forms.ModelChoiceField(label="فایل پیوست (اختیاری، از فایل‌های بارگذاری‌شده)", queryset=None,
                                        required=False, empty_label="— بدون فایل —")

    def __init__(self, *args, files_qs=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["attachment"].queryset = files_qs
        self.fields["attachment"].label_from_instance = lambda a: a.title or a.original_name


class ReplyForm(forms.Form):
    reply = forms.CharField(label="پاسخ مالک", max_length=2000,
                            widget=forms.Textarea(attrs={"rows": 3, "maxlength": "2000", "dir": "auto"}))
