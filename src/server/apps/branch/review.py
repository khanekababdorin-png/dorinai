"""
Owner oversight of expenses (owner request 1405/09/21) — a control and notification layer ONLY.

- Recording an expense never waits for the owner and is never blocked, changed, removed or left out of any total
  because of a review decision. Expense totals, source balances (apps/finance) and central payments (apps/central)
  never read this module.
- A branch manager's expense is sent for review («در انتظار بررسی مالک») unless its description — normalised, PER
  BRANCH — has an active standing approval. The first expense of a description in a branch is marked `is_first`.
- Owner decisions per expense: تأیید / عدم تأیید / «فعلاً مورد تأیید هست». The last one also creates a standing
  approval for that description in that branch: earlier pending expenses of it are marked covered and later ones are
  not sent for review. The owner can revoke it; later expenses are then sent for review again.
- Every decision is written to the audit log with user, time and before/after.
"""
from django.db import transaction
from django.utils import timezone

from apps.core import audit
from apps.core.suggest import normalize
from .models import Expense, ExpenseReview, StandingApproval
from .services import BusinessError

S = ExpenseReview.Status


def review_key(description: str) -> str:
    return normalize(description)[:300]


def active_standing(location, key):
    return StandingApproval.objects.filter(location=location, key=key, revoked_at__isnull=True).first()


def on_expense_saved(request, expense: Expense):
    """Called right after an expense is created or edited (inside the same transaction). Never raises for the
    manager: oversight can never stop an expense from being saved."""
    key = review_key(expense.description)
    review = ExpenseReview.objects.filter(expense=expense).first()
    if review is not None and review.key == key:
        return review                                   # same description: the owner's decision stands
    if request.user.is_owner:
        status = S.NOT_REQUIRED
    elif active_standing(expense.location, key):
        status = S.COVERED
    else:
        status = S.PENDING
    is_first = not ExpenseReview.objects.filter(location=expense.location, key=key).exclude(expense=expense).exists()
    if review is None:
        review = ExpenseReview.objects.create(expense=expense, location=expense.location, key=key, status=status,
                                              is_first=is_first)
        return review
    # The description was changed: the earlier decision was about another text, so it is decided again.
    before = review.snapshot()
    review.key, review.status, review.is_first = key, status, is_first
    review.decided_by = review.decided_at = None
    review.note = ""
    review.save()
    audit.log(request, "expense_review.reset", obj=review, location=expense.location, before=before,
              after=review.snapshot(), summary=f"شرح هزینه تغییر کرد؛ وضعیت بررسی: {review.get_status_display()}")
    return review


@transaction.atomic
def decide(request, review: ExpenseReview, decision: str, note: str = ""):
    if not request.user.is_owner:
        raise BusinessError("تصمیم درباره‌ی خرج‌ها فقط با مالک است.")
    if decision not in (S.APPROVED, S.REJECTED, S.STANDING):
        raise BusinessError("تصمیم نامعتبر است.")
    now = timezone.now()
    before = review.snapshot()
    review.status, review.decided_by, review.decided_at, review.note = decision, request.user, now, note.strip()[:300]
    review.save()
    audit.log(request, "expense_review.decide", obj=review, location=review.location, before=before,
              after=review.snapshot(),
              summary=f"{review.get_status_display()} — «{review.expense.description}» (شعبه {review.location.name})")
    if decision == S.STANDING and not active_standing(review.location, review.key):
        sa = StandingApproval.objects.create(location=review.location, key=review.key, label=review.expense.description,
                                             granted_by=request.user)
        audit.log(request, "standing_approval.grant", obj=sa, location=review.location, after=sa.snapshot(),
                  summary=f"تأیید موقت «{sa.label}» برای شعبه {review.location.name}")
        # Other expenses of this description in this branch that are still waiting are covered now.
        for other in ExpenseReview.objects.filter(location=review.location, key=review.key, status=S.PENDING):
            ob = other.snapshot()
            other.status = S.COVERED
            other.save(update_fields=["status"])
            audit.log(request, "expense_review.decide", obj=other, location=other.location, before=ob,
                      after=other.snapshot(), summary=f"مشمول تأیید موقت «{sa.label}»")
    return review


@transaction.atomic
def revoke(request, sa: StandingApproval, reason: str):
    if not request.user.is_owner:
        raise BusinessError("لغو تأیید موقت فقط با مالک است.")
    if sa.revoked_at:
        raise BusinessError("این تأیید موقت قبلاً لغو شده است.")
    if not reason.strip():
        raise BusinessError("دلیل لغو را بنویسید.")
    before = sa.snapshot()
    sa.revoked_by, sa.revoked_at, sa.revoke_reason = request.user, timezone.now(), reason.strip()[:300]
    sa.save()
    audit.log(request, "standing_approval.revoke", obj=sa, location=sa.location, before=before, after=sa.snapshot(),
              summary=f"لغو تأیید موقت «{sa.label}» در شعبه {sa.location.name}. دلیل: {reason}")


def pending_count():
    return ExpenseReview.objects.filter(status=S.PENDING).count()
