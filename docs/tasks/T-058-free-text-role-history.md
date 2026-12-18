# T-058 — Job role as free text with dated history; overtime only on cashier dates

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/27 (2026-12-18) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/27 (2026-12-18) (the prompt) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Decisions | D-070 (changes D-068(2), D-069) |
| Related | T-057 (job role list, overtime) |

## 1. Goal (owner prompt, short)
All three branches: remove the owner-only «نقش‌های شغلی» page. Job role = free text typed by the manager in the personnel
form, with autocomplete suggestions from roles already used (same suggest pattern). The manager can edit a person's
role any time while employed; a dated role history in the person window (one compact row each). Overtime «نیم‌روز» only
on dates when the person's role was صندوقدار (normalized match incl. Arabic ي / ك).

Duplicate check: not built before; it replaces part of T-057 (built the same day).

## 2. Acceptance criteria
- [x] Owner page, URL `owner:job_roles`, `RoleForm`, `save_role`, template and the `JobRole` model removed.
- [x] Personnel form: role = text with `data-suggest="employee.role"` (roles already used, all branches); on edit
      «نقش جدید از تاریخ» (empty = today).
- [x] `RoleChange` history (from_date, title); same date = correction; never deleted; audited `employee.role`;
      only while `is_active`; future date = owner only (D-050).
- [x] Person window: fold «نقش شغلی» with one row per role (newest first, «فعلی»), role in «مشخصات کامل».
- [x] Overtime refused on a date whose role (`role_on`) is not «صندوقدار» (`is_cashier_title`, normalized); the
      overtime option is offered to anyone who was ever a cashier; the server checks the date.
- [x] T-057 roles copied to the history by migration personnel/0012 (from the hire date / creation date), reversible.

## 3. Implementation report (Claude Code)
Files: `apps/personnel/models.py` (`RoleChange`; `JobRole`, `Employee.role`, `Employee.is_cashier` removed),
migration `personnel/0012_t058_role_history.py`, `apps/personnel/services.py` (`set_role`, `role_on`, `current_role`,
`role_history`, `is_cashier_title`, `was_ever_cashier`; `save_adjustment` overtime check; `create_employee`,
`update_employee(role_from)`), `forms.py`, `views.py`, `apps/owner/urls.py`, `apps/core/suggest.py` (`employee.role`),
`apps/core/audit.py`, templates `personnel/detail.html`, `adjustments.html`, `owner_list.html` (link removed),
`roles.html` (deleted). Tests: new `apps/personnel/tests_t058.py`; `tests_t057.py` updated.

finance-reviewer: PASS, 3 WARNs — (1) migration copies a renamed T-057 cashier role as «صندوقدار» (fixed; reverse
matches normalized), (2) editing only the note of a saved overtime row is allowed again (fixed), (3) the role date
may be any past date (owner: «any time»; audited; documented in BUSINESS_RULES D-070).

Interpretations: «while employed» = `Employee.is_active` (a person after «ترک کار» or deactivation cannot change role).
Normalization ignores ZWNJ and spaces too («صندوق‌دار» = «صندوقدار»), so «کمک صندوقدار» is NOT a cashier.
Known limit: the central manager gets no role suggestions on the central staff form (suggest URL is branch-only;
opening it would share branch texts) — BACKLOG proposed item.

## 4. Test results
529 run (--parallel), 529 passed, 0 failed; check: no issues; makemigrations --check: no changes (new personnel/0012: copy roles → history, then remove Employee.role / JobRole; reversible); finance-reviewer PASS (3 WARNs: 2 fixed, 1 documented). Browser check not done by Claude Code.

## 5. Open issues / questions for the owner
- Should «ترک کار — تسویه‌نشده» people still allow a role correction? (Built: no.)
