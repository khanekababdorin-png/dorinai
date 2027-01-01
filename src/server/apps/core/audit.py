"""Helper to write audit records. Call inside the same transaction as the change it describes."""
from .models import AuditLog

ACTION_LABELS = {
    "owner.record_edit": "ویرایش مالک (✎)",
    "warning.accepted": "ثبت با وجود هشدار",                 # T-104 part 3e (D-123)
    "soft_settle.create": "تسویه نرم طرف‌حساب (بدون پرداخت)",      # T-107b (D-127)
    "soft_settle.limit": "تغییر سقف تسویه نرم مدیران (مالک)",
    "soft_settle.seen": "دیدن تسویه‌های نرم (مالک)",
    "warning.seen": "دیدن هشدارهای ثبت‌شده (مالک)",
    "owner.record_delete": "حذف نرم توسط مالک",
    "owner.record_restore": "بازگردانی توسط مالک",
    "owner.delete": "حذف مالک (با امکان برگشت)",          # T-090 (D-106)
    "owner.restore": "برگشت حذف مالک",
    "closing.void": "حذف نرم گزارش صندوق",
    "closing.restore": "بازگردانی گزارش صندوق",
    "closing.override": "مقدار مالک برای عدد محاسبه‌ای",
    "shortage.seen": "دیدن کسری صندوق توسط مالک",          # T-054 (D-065)
    "allowance.set": "تغییر حد هشدار کسری (مالک)",       # T-060 (D-074)
    "closing.override_clear": "برداشتن مقدار مالک",
    "central_invoice.confirm": "تأیید فاکتور مرکزی",
    "central_invoice.reject": "درخواست اصلاح فاکتور مرکزی",
    "employee.create": "ثبت کارمند",
    "employee.update": "ویرایش کارمند",
    "employee.deactivate": "غیرفعال‌سازی کارمند",
    "employee.resign": "ترک کار کارمند",
    "employee.reactivate": "شروع دوباره‌ی کار کارمند",
    "attendance.create": "ثبت حضور و غیاب",
    "attendance.update": "ویرایش حضور و غیاب",
    "salary_adjustment.create": "ثبت پاداش / جریمه / اضافه‌کاری",          # T-057
    "salary_adjustment.update": "ویرایش پاداش / جریمه / اضافه‌کاری",
    "salary_adjustment.void": "حذف پاداش / جریمه / اضافه‌کاری",
    "salary_adjustment.approve": "تأیید پاداش توسط مالک",                   # T-073 (D-092)
    "salary_adjustment.reject": "رد پاداش توسط مالک",
    "job_role.create": "افزودن نقش شغلی",
    "job_role.update": "ویرایش نقش شغلی",
    "employee.role": "نقش شغلی کارمند (از تاریخ)",                       # T-058
    "auth.login": "ورود موفق",
    "auth.login_failed": "ورود ناموفق",
    "auth.login_locked": "ورود مسدود (تلاش زیاد)",
    "auth.logout": "خروج",
    "user.create": "ایجاد کاربر",
    "user.update": "ویرایش کاربر",
    "sales.upload": "ثبت فایل فروش",
    "sales.replace": "جایگزینی فایل فروش",
    "sales.void": "ابطال فایل فروش",
    "message.create": "فرستادن پیام",
    "message.reply": "پاسخ به پیام",
    "message.read": "خواندن پیام",
    "exit.names":"نام نمایشی خروج‌ها",                    # T-093c (D-111)
    "user.password_reset": "تغییر رمز توسط مالک",
    "user.password_change": "تغییر رمز توسط خود کاربر",
    "user.deactivate": "غیرفعال‌سازی کاربر",
    "user.activate": "فعال‌سازی کاربر",
    "expense.create": "ثبت هزینه",
    "expense.update": "ویرایش هزینه",
    "expense.void": "ابطال هزینه",
    "expense.hard_delete": "حذف کامل هزینه",
    "closing.create": "ثبت گزارش صندوق",
    "cash.final": "ثبت نهایی گزارش صندوق (فقط نمایشی)",
    "closing.update": "ویرایش گزارش صندوق",
    "receivable.create": "ثبت طلب (وجه مانده)",
    "receivable.void": "ابطال طلب",
    "receivable_payment.create": "ثبت وصول طلب",
    "receivable_payment.void": "ابطال وصول طلب",
    "central_invoice.create": "ثبت فاکتور مرکزی",
    "central_invoice.update": "ویرایش فاکتور مرکزی",
    "central_invoice.void": "ابطال فاکتور مرکزی",
    "central_invoice.change_request": "پیشنهاد اصلاح فاکتور مرکزی",          # T-066 (D-084)
    "central_invoice.void_request": "پیشنهاد ابطال فاکتور مرکزی",
    "central_invoice.change_approve": "تأیید پیشنهاد فاکتور مرکزی",
    "central_invoice.change_reject": "رد پیشنهاد فاکتور مرکزی",
    "central_invoice.change_withdraw": "کنار گذاشتن پیشنهاد فاکتور مرکزی",
    "cash.move_column": "انتقال ستون گزارش صندوق",                           # T-066 (D-086)
    "cash.clear_day": "پاک کردن روز گزارش صندوق",
    "cash.clear_day_undo": "برگشت پاک کردن روز گزارش صندوق",
    "central_payment.create": "ثبت پرداخت به مرکزی",
    "central_payment.void": "ابطال پرداخت به مرکزی",
    "goods_loan.create": "ثبت قرض کالا",                             # T-076 (D-096): goods only, never money
    "goods_loan.update": "اصلاح قرض کالا پیش از تأیید",
    "goods_loan.cancel": "لغو قرض کالا پیش از تأیید",
    "goods_loan.approve": "تأیید دریافت قرض کالا",
    "goods_loan.reject": "رد قرض کالا",
    "goods_loan_return.create": "ثبت برگشت قرض کالا",
    "goods_loan_return.update": "اصلاح برگشت قرض کالا پیش از تأیید",
    "goods_loan_return.cancel": "لغو برگشت قرض کالا پیش از تأیید",
    "goods_loan_return.approve": "تأیید دریافت برگشت قرض کالا",
    "goods_loan_return.reject": "رد برگشت قرض کالا",
    "goods_loan.change_request": "درخواست اصلاح / لغو قرض کالا",
    "goods_loan.change_approve": "تأیید اصلاح / لغو قرض کالا",
    "goods_loan.change_reject": "رد درخواست اصلاح / لغو قرض کالا",
    "file.upload": "بارگذاری فایل",
    "file.void": "ابطال فایل",
    "employee_document.upload": "بارگذاری مدرک کارمند",      # T-067 (D-087)
    "employee_document.void": "ابطال مدرک کارمند",
    "employee_document.rename": "تغییر نام پوشه‌ی مدارک",
    "charcoal.save": "ثبت / اصلاح مصرف ذغال",                  # T-068 (D-089)
    "user.password_change_failed": "تغییر رمز ناموفق (رمز فعلی نادرست)",
    "central_opening.create": "ثبت مانده افتتاحیه حساب با مرکزی",
    "central_opening.update": "اصلاح مانده افتتاحیه حساب با مرکزی",
    "source.create": "افزودن منبع اصلی",
    "source.update": "تغییر نام منبع",
    "source.activate": "فعال‌سازی منبع",
    "source.deactivate": "غیرفعال‌سازی منبع",
    "source.delete": "حذف منبع بدون سابقه",
    "cash_field.create": "افزودن ردیف گزارش صندوق (مهاجرت)",
    "cash_field.activate": "فعال شدن ردیف گزارش صندوق (مهاجرت)",
    "cash_field.deactivate": "پنهان شدن ردیف گزارش صندوق (مهاجرت)",
    "source_opening.create": "ثبت موجودی افتتاحیه منبع",
    "source_opening.update": "اصلاح موجودی افتتاحیه منبع",
    "source_real.create": "ثبت موجودی واقعی منبع",
    "source_real.update": "اصلاح موجودی واقعی منبع",
    "source_exit.create": "ثبت خروج از منبع",
    "source_exit.update": "اصلاح خروج",
    "source_exit.void": "ابطال خروج",
    "exit_review.decide": "تصمیم مالک درباره‌ی خروج",
    "exit_review.reset": "بررسی دوباره‌ی خروج (اصلاح مدیر)",
    "person.create": "افزودن پوز X",
    "person.update": "ویرایش پوز X",
    "person.activate": "فعال‌سازی پوز X",
    "person.deactivate": "غیرفعال‌سازی پوز X",
    "expense_review.decide": "تصمیم مالک درباره‌ی خرج",
    "expense_review.reset": "بررسی دوباره‌ی خرج (تغییر شرح)",
    "standing_approval.grant": "تأیید موقت شرح خرج",
    "standing_approval.revoke": "لغو تأیید موقت شرح خرج",
    "accountant.check": "بررسی شد",                             # T-110 part C (D-130)
    "accountant.uncheck": "برداشتن «بررسی شد»",
    "accountant.start": "تاریخ شروع بررسی",
    "accountant.question": "سؤال درباره‌ی یک ثبت",
    "accountant.question_close": "بستن سؤال",
    "warehouse.packs": "کیسه و ظرف هر فاکتور",                     # T-110 part F
    "sales.analysis_settings": "بخش‌های تحلیل فروش",              # T-110 part D
    "sales.gap_answer": "شماره‌ی کم فایل فروش",                  # T-110 part B
    "sales.gap_clear": "برداشتن جواب شماره‌ی کم فایل فروش",
    "branch_invoice.create": "ثبت فاکتور خرید شعبه",             # T-110 (D-130)
    "branch_invoice.update": "اصلاح فاکتور خرید شعبه",
    "branch_invoice.void": "ابطال فاکتور خرید شعبه",
    "branch_invoice.money": "پول فاکتور خرید شعبه",
    "branch_invoice.money_undo": "برگشت پول فاکتور خرید شعبه",
    "branch_invoice.paper": "رسیدن کاغذ فاکتور خرید",
    "branch_invoice.fix": "فاکتور خرید نیاز به اصلاح دارد",
    "branch_invoice.connect": "وصل کالای تازه‌ی فاکتور خرید",
    "branch_invoice.who": "چه کسی فاکتور خرید ثبت می‌کند (مالک)",
    "branch_invoice.upto": "فاکتورهای خرید کامل تا تاریخ",
    "stock.count.create": "ثبت شمارش انبار مرکزی",
    "stock.count.update": "اصلاح شمارش انبار مرکزی",
    "stock.waste.create": "ثبت ضایعات",
    "stock.waste.update": "اصلاح ضایعات",
    "stock.start": "شروع از این موجودی (انبار)",
    "stock.start_undo": "برگشت شروع از این موجودی (انبار)",
    "website.draft_update": "تغییر پیش‌نویس سایت",
    "website.draft_discard": "لغو پیش‌نویس سایت",
    "website.publish": "انتشار نسخه‌ی سایت",
    "website.image_upload": "بارگذاری تصویر سایت",
}


def client_ip(request):
    if request is None:
        return None
    # Only trust X-Forwarded-For when explicitly running behind our own reverse proxy.
    from django.conf import settings
    if getattr(settings, "IS_PRODUCTION", False):
        fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if fwd:
            return fwd.split(",")[-1].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def log(request, action, *, obj=None, location=None, summary="", before=None, after=None, actor=None):
    user = actor if actor is not None else (getattr(request, "user", None) if request else None)
    if user is not None and not getattr(user, "is_authenticated", False):
        user = None
    return AuditLog.objects.create(
        actor=user,
        actor_username=getattr(user, "username", "") if user else "",
        actor_role=getattr(user, "role", "") if user else "",          # T-059: manager vs partner
        action=action,
        object_type=obj.__class__.__name__ if obj is not None else "",
        object_id=str(obj.pk) if obj is not None else "",
        location=location,
        summary=summary[:300],
        before=before,
        after=after,
        ip_address=client_ip(request),
        user_agent=(request.META.get("HTTP_USER_AGENT", "")[:300] if request else ""),
    )
