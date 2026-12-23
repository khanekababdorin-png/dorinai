"""
Owner oversight of expenses (owner request 1405/09/21) — a control and notification layer ONLY.

T-087 (owner, D-102): the owner's APPROVAL of expenses is removed (no queue, buttons, counts or notices). Each expense
still gets its marker row here: «بررسی‌نشده» (status `pending`) = not looked at yet, kept for a later AI review — old
pending rows are NOT marked approved. Old decisions and standing approvals stay as they are; nothing is deleted. The
owner / partners now see the few unusual expenses in «خرج‌های نیاز به بررسی» (apps/branch/expense_flags.py).
The text below describes the earlier (T-008) flow; the decide / revoke functions were removed in T-087.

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
from apps.core import audit
from apps.core.suggest import normalize
from .models import Expense, ExpenseReview, StandingApproval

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
