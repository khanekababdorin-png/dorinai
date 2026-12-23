from django import forms

from apps.core.fields import JalaliDateField

UNITS = ("کارتن", "کیلو", "عدد", "بسته", "شانه", "حلب", "لیتر", "گالن", "کیسه")


class LoanForm(forms.Form):
    """T-076: the LENDING place records goods it gives. Quantity only — no amount field exists."""
    borrower = forms.ChoiceField(label="به کدام مکان می‌دهید؟")
    loan_date = JalaliDateField(label="تاریخ")
    goods = forms.CharField(label="نام کالا", max_length=120,
                            widget=forms.TextInput(attrs={"autocomplete": "off", "data-suggest": "goods_loan.goods"}))
    quantity = forms.CharField(label="مقدار", max_length=20,
                               widget=forms.TextInput(attrs={"dir": "ltr", "inputmode": "decimal", "autocomplete": "off"}))
    unit = forms.CharField(label="واحد", max_length=30,
                           widget=forms.TextInput(attrs={"list": "loan-units", "autocomplete": "off"}))
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=300, required=False,
                           widget=forms.TextInput(attrs={"autocomplete": "off"}))

    def __init__(self, *args, others=(), fixed_borrower=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["borrower"].choices = [("", "— انتخاب —")] + [(p.code, p.name) for p in others]
        if fixed_borrower:                       # editing: the two places never change
            self.fields.pop("borrower")


class ReturnForm(forms.Form):
    """T-076: the borrower records goods given back (all or part)."""
    return_date = JalaliDateField(label="تاریخ برگشت")
    quantity = forms.CharField(label="مقدار برگشتی", max_length=20,
                               widget=forms.TextInput(attrs={"dir": "ltr", "inputmode": "decimal", "autocomplete": "off"}))
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=300, required=False,
                           widget=forms.TextInput(attrs={"autocomplete": "off"}))


class ReasonForm(forms.Form):
    reason = forms.CharField(label="دلیل", max_length=300, min_length=3,
                             widget=forms.TextInput(attrs={"autocomplete": "off"}))
