# T-059 — User role «شریک» (partner): all branches + central, no owner pages

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/27 (2026-12-18) (prompt given directly to Claude Code; permission change approved by the owner) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/27 (2026-12-18) (the prompt) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Decisions | D-071 |

## 1. Goal (owner prompt, short)
1. New user role «شریک» selectable in the owner's user create / edit form.
2. A partner has EXACTLY the branch-manager dashboards and permissions of ALL four: Shahrara, Fatemi, Shahin and
   Central (central = same as the central manager). A compact branch switcher at the top.
3. NO access to the owner dashboard, owner alerts, user management, owner-only approvals / edits / overrides;
   sensitive personnel fields masked exactly as for managers.
4. Every create / edit / void by a partner logged with the partner's own username (audit shows manager vs partner);
   «ارسال فایل» from a partner reaches the owner labelled with the partner's name.

Duplicate check (WORKLOG / BACKLOG): no partner user role before («خروج شرکا» = partner withdrawals, unrelated).

## 2. Acceptance criteria
- [x] `Role.PARTNER`; owner's create form offers «شریک» (no branch); edit form can change the role.
- [x] Every branch page (6 menu items) and write like that branch's manager; central office + central staff like the
      central manager (permission matrix test, 3 branches + central).
- [x] Owner pages / user management / owner-only ✎ records → 403 / 404 (test list).
- [x] Switcher `nav--switch` (3 branches + «مرکزی») and the chosen place's own menu; home → first branch.
- [x] Personnel masked (owner-only unmasking unchanged).
- [x] Audit: `AuditLog.actor_role` snapshot; owner audit log shows «شریک» / «مدیر شعبه»; histories «(شریک)».
- [x] Messages and files show «نام (شریک)» to the owner.

## 3. Implementation report (Claude Code)
- `apps/accounts/models.py` — `Role.PARTNER`, `is_partner`, `manages_branch`, `acts_central`, partner in
  `can_view_location` / `can_write_location`; migration `accounts/0004_t059_partner_role` (choices only).
- `apps/accounts/permissions.py` — `central_office_required` admits the partner and sets `acting_as = "central"`;
  `branch_access` sets `acting_as = "branch"`.
- `apps/central/services.py` / `views.py` — side by `acts_central`; `can_review`: a partner never confirms an
  invoice they recorded (they are both sides — interpretation, owner to confirm).
- `apps/files/services.py` / `views.py`, `apps/owner/record_edit.py`, `apps/parties/services.py` / `views.py` —
  manager checks via `manages_branch`.
- `apps/core/context_processors.py` (`partner_switch`, partner menu), `apps/core/views.py` (home),
  `templates/base.html` (switcher, context label).
- `apps/accounts/forms.py` / `views.py` — role choice on create and edit.
- `apps/core/models.py` / `audit.py` — `AuditLog.actor_role` (migration `core/0007`, additive; old rows empty);
  templates `owner/audit_log.html`, `branch/_history.html`, `files/owner_messages.html`, `_messages.html`,
  `_file_item.html`.
- Tests: `apps/accounts/tests_t059.py`.

finance-reviewer: first run BLOCKER (2), both fixed + tested: (1) a partner could edit a pending invoice on one side
and confirm it on the other — now refused when the partner recorded OR last edited it; (2) the ✎ editor reached
central-kitchen records for a partner — now only in a branch they manage (`manages_branch`). WARNs kept: the
«(شریک)» label on messages / files follows the sender's CURRENT role (the audit log keeps the role at that time);
changing a user's role does not end their open sessions (role is re-checked on every request; audited).

Notes: the ✎ editor stays open to the partner exactly as to a manager (D-051 pilot: own-branch records); owner-only
records stay denied. Not a pilot relaxation (permanent owner decision), so no PILOT_RELAXATIONS row.

## 4. Test results
540 run (--parallel), 540 passed, 0 failed; check: no issues; makemigrations --check: no changes (new accounts/0004 choices only, core/0007 additive); finance-reviewer: BLOCKER (2) fixed + tested → re-check PASS; 2 WARNs documented. Browser check not done by Claude Code.

## 5. Open issues / questions for the owner
- Keep the guard «a partner never confirms a central invoice they recorded themselves»?
