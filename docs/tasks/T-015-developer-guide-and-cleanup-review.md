# T-015 — Developer guide and code-cleanup review (docs + review only)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 (as given by the owner; system date 2026-12-13 = 1405/09/22) |
| Written by | Claude Desktop (PM), 1405/09/23 |
| Approved by | Owner, 1405/09/23 |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | CLAUDE.md §14, §15; D-023…D-033 |

## 1. Goal (هدف)
A future engineer (human or any AI) understands and changes the system quickly without the chat history. No change to app code, rules or data.

## 2. Acceptance criteria
- [x] `docs/DEVELOPER_GUIDE.md` (English, < 400 lines): system map, roles/access, tabs and dashboards with URLs/templates, one-page money-flow rules each pointing to its service function, edit/backfill windows, per-branch config, run/test/migrate, conventions; links to CLAUDE.md and D-numbers
- [x] CLAUDE.md: add-only markers where superseded rules were confusing + pointer «current rules summary» → guide
- [x] `docs/reviews/T-015-code-cleanup-report.md`: duplicates, dead code/URLs, oversized files, naming, missing tests, money risks; file/line, risk, smallest fix, effort; recommended order
- [x] Full suite + check (no code changes); WORKLOG, this file, CURRENT_TASK

---

## 7. Implementation report (گزارش اجرا)
- New: `docs/DEVELOPER_GUIDE.md`, `docs/reviews/T-015-code-cleanup-report.md`, this file.
- CLAUDE.md (add-only): a pointer under §14's heading (the guide summarises; §14 and D-entries stay binding); «Superseded in part» markers on 4 lines: payments to central via «پوز X» (now automatic barat), «payment to central is a SETTLEMENT» (only plain central payments stay out of expenses), «Payments of an account» (row's own account; manual payments are expenses), «پوز X» form (POS created automatically; account is only a default).
- No code, template, migration or data change.

Top cleanup items (details and order in the report): R1 double-submit risk of «بابت حساب شعبه» bank payment; R3 one regression test listing every payment kind; R2 expense create/void logic in views duplicated in parties; D1–D3 small duplicated helpers; X1–X3 dead function and T-014 aliases/URL.

## 8. Test results (نتیجه تست)
281 run, 281 passed, 0 failed; check: no issues; makemigrations --check: no changes (no code changed)

## 11. Final status
review
