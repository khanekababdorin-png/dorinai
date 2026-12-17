# DORIN AI — Project state, open items, status index (former CLAUDE.md §11, §13, §17, §19)

> Moved verbatim from CLAUDE.md in T-027 (1405/09/24 (2026-12-15)); section numbers kept, so an older reference
> «CLAUDE.md §N» means «§N» in this file. Binding status unchanged. Nothing was deleted; the short CLAUDE.md
> keeps only the every-session essentials and links here.

## §11. Current Project State

The following work has already been completed:

* Project directory created at D:\dorinai.
* Git repository initialized.
* Python installed.
* Initial project folders created.
* CLAUDE.md created.
* (1405/09/19) Operational owner dashboard and Shahin branch-manager dashboard built in `src/server`: login, owner-only user management, expenses, two-shift cash closing, receivables, owner dashboard, audit log and PWA. 24 automated tests pass. Checked in Chrome on mobile and desktop sizes.
  (Superseded 1405/09/21: 24 was the count on that date; see the update below.)
* NOT yet done: online deployment, PostgreSQL installation, backups, the Shahrara/Fatemi/central-manager dashboards, and the first Git commit.
  (Superseded in part 1405/09/21: Git commits exist since 1405/09/20; Shahrara/Fatemi dashboards operational (§14). Still NOT done: online deployment, PostgreSQL installation, backups, central-manager dashboard.)
* (Update 1405/09/21 (2026-12-12)) 7 commits; `main` = initial commit only; work on `feature/shahin-central-account-files`; remote `origin` = private GitHub repo `dorinai`. Last commit reports 169 tests. History: docs/WORKLOG.md. A VPS was acquired but nothing is deployed: docs/architecture/deployment-and-security.md §6.

Do not recreate these items unless a real problem is identified.

Node/npm setup previously encountered an error and was postponed. Do not spend time troubleshooting it unless it becomes necessary.

## §13. Current Phase

Phase 1 is in progress. The initial environment inspection is finished. The owner and Shahin dashboards are built and tested locally, but not deployed. The next step depends on the owner's decisions listed in section 17. Wait for approval before starting any new major step.

Active task: `docs/CURRENT_TASK.md`; task files: `docs/tasks/`.

The most important rule: Build DORIN AI as a reliable, owner-controlled business system, not as a quick demonstration or disposable prototype.

## §17. Open Items (need owner decision or information)

1. (Done 1405/09/23) Shahrara and Fatemi sources and fields. Branch manager accounts for them still have to be created by the owner.
2. Online deployment: VPS provider and cost, the DNS record `app` at Radcom, SSH credentials holder, and off-site backup location and retention.
   (Update 1405/09/21: VPS provider and plan chosen — see docs/architecture/deployment-and-security.md §6. Still open: DNS record `app`, deployment, SSH/firewall hardening, off-site backup location and retention (14 vs 30 days proposed).)
   (Update 1405/09/22: backup retention and off-site storage DECIDED — daily 30 days + monthly 12 months; Iranian S3-compatible storage + monthly copy to the owner's external drive; provider/cost need owner approval (docs/WORKLOG.md D-021). SSH/firewall hardening, deployment and the offline architecture (D-020) are still [PROPOSED]: docs/tasks/T-002-approved-plan.md.)
   (Update 1405/09/26 (2026-12-17): SSH/firewall hardening done by the owner [DONE-REVIEW] — key-only SSH, UFW 22/80/443, fail2ban, automatic security updates (deployment doc §7, WORKLOG I-011).)
3. How a published website release reaches the live host (khanekababdorin.ir): manual zip upload, automatic upload to Plesk (FTPS/SSH credentials), or serving the public site from the VPS (needs a DNS change). The «ورود کارکنان» link is already in the new site source but is NOT live.
   (Update 1405/09/22: serving the public site from the VPS is chosen (D-022); the upload method for releases is [PROPOSED] (docs/tasks/T-003-approved-plan.md §6).)
4. Legacy receivables (debts from before the system): registering them is not limited by date. Voiding one follows the edit window, based on the day it was entered. Owner to confirm.
5. Whether managers may still see the stored (now unused) values that were typed into the calculated fields before 1405/09/20. They exist only in the development database.
6. Currency for display (rial is used everywhere now).

## §19. Status Index (1405/09/21 (2026-12-12); details in the sections named)

[DONE-VERIFIED] انجام‌شده و تأییدشده
* Git repository, 7 commits, branch feature/shahin-central-account-files, private GitHub remote (§11).
* Public website live at khanekababdorin.ir on Radcom hosting; DNS/NS at Radcom (deployment doc §1, §6).
* VPS acquired (Radcom VPS16, Ubuntu 24.04.4 LTS); SSH access works (deployment doc §6).

[DONE-REVIEW] انجام‌شده ولی نیازمند بررسی
* Management app built locally, not deployed; last reported 169 tests; formal owner acceptance per module not recorded: login/roles/user management/audit/PWA; three branch dashboards (expenses, cash closing, receivables, «پوزهای X»); owner dashboard (sales/expenses, partner exits); «حساب با مرکزی» and returns; main financial sources; counterparties and barat; files; expense review; autocomplete; own password (§14, §15).
* Website source redesign and owner content management (`src/website`, `apps/website`); not on the live host (§14).
* VPS initial security state: UFW off, root login and password auth on — needs security review (deployment doc §7). (Superseded 1405/09/26 (2026-12-17): hardened by the owner — WORKLOG I-011.)
* Live website forms (e.g. review form) need a functional check (PROJECT_MASTER §17).

[DECIDED] تصمیم‌گیری‌شده ولی اجرانشده
* (1405/09/24, D-042) UI redesign v2: 6-item branch menu, central page with branch debt, new owner menu, mandatory expense category — docs/architecture/ui-redesign-v2.md; T-026 paused/superseded.
* Management app at app.khanekababdorin.ir on the VPS (DNS record not created; not deployed) (§14).
* PostgreSQL in production (configuration ready, not installed) (§6).
* Central-manager dashboard: inventory-shortage alerts only (§14). (Superseded 1405/09/23: v1 = central invoices with branch confirmation, built in T-012 [DONE-REVIEW]; inventory alerts still future.)
* Current website and DNS unchanged until a new version is moved, tested and approved (deployment doc §6).
* Public website moves to the VPS; subdomains root/app/api (D-022).

[PROPOSED] پیشنهاد یا برنامه آینده
* Deployment stack and paths, backups (14 vs 30 days), off-site backup, SSH/firewall hardening (deployment doc §3–4, §6–7).
* Moving the public website to the VPS; api.khanekababdorin.ir (PROJECT_MASTER §17) — NOT done.
  (direction decided D-022; plan T-003)
* §17 open items; central-office money source; warehouse/stock module; branch growth competition (§14, §17).
* Owner dashboard with profit, liquidity, inventory, manager performance (PROJECT_MASTER §6); spec v0.1 never approved.
* Sepidz Excel import; production batches and jet-printer labels; ordering, DORIN POS with caller ID, bank gateway, Snapp/Tapsi box; HR; CRM and marketing automation; offline mode and local AI model (PROJECT_MASTER §8–14).
* Python 3.15.3 compatibility check with dependencies (PROJECT_MASTER §15).
