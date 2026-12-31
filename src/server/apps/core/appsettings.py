"""T-107a (D-126): the one read of `core.AppSetting`. Keys:
- SALARY_ROUNDING_SINCE: the moment rounding came into use (written once by migration core/0010). Salary months already
  settled by payments recorded before it keep their unrounded figure (personnel.services.settled_before_rounding).
- SOFT_SETTLE_LIMIT (T-107b, D-127): rial; the largest debt a branch manager may close with «تسویه نرم» (parties.soft)."""
from .models import AppSetting

SALARY_ROUNDING_SINCE = "salary_rounding_since"
SOFT_SETTLE_LIMIT = "soft_settle_manager_limit"


def get(key, default=None):
    v = AppSetting.objects.filter(key=key).values_list("value", flat=True).first()
    return default if v is None else v
