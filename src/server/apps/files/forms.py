from django import forms

from .services import ACCEPT_ATTR


class UploadForm(forms.Form):
    file = forms.FileField(label="فایل یا عکس", widget=forms.ClearableFileInput(attrs={"accept": ACCEPT_ATTR}))
    title = forms.CharField(label="توضیح (اختیاری)", max_length=200, required=False,
                            widget=forms.TextInput(attrs={"autocomplete": "off", "data-suggest": "file.title"}))
