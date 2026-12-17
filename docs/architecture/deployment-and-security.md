# Deployment, Security and Backups — DORIN AI

Status: **planning only**. Nothing has been deployed. No DNS, hosting or live-website change has been made.
Inspected: 1405/09/20 (2026-12-11), using read-only DNS and HTTP checks.
(Update 1405/09/21: a VPS has been acquired; still nothing deployed and no DNS change. See §6–7.)

## 1. Current state (as inspected)

| Item | Finding |
|---|---|
| Public website | `https://khanekababdorin.ir` (and `www`) → `<Radcom shared host IP, kept outside the repo>`. nginx in front of **Plesk** (`X-Powered-By: PleskLin`): a shared hosting panel. A static Persian RTL HTML site. |
| DNS | Nameservers `ns2.radcom.hosting`, `ns84.radcom.hosting`. The DNS zone is managed at the hosting provider (Radcom). |
| `app.khanekababdorin.ir` | **Does not exist yet** (NXDOMAIN). |
| Management app | Runs only locally (`src/server`, Django). Not reachable from the internet. |

(Superseded 1405/09/22: the public-website IP address that was written in this table must not be in the repository (D-018); it was replaced by a placeholder and is kept outside the repo. See T-002.)

## 2. Target architecture

```
Public visitors ──► khanekababdorin.ir        (existing Plesk shared hosting — unchanged, static site)
                         │  link «ورود کارکنان» → https://app.khanekababdorin.ir/
Staff (phones/PCs) ──► app.khanekababdorin.ir (separate VPS)
                         nginx (HTTPS, Let's Encrypt) → waitress/gunicorn → Django → PostgreSQL (same VPS, local only)
```

- The public website and the management backend stay **fully separate**: different servers, no shared database, no shared credentials.
- The app is NOT hosted on the Plesk shared plan. Shared plans usually cannot run a long-running Python service plus PostgreSQL with full control, and business data must stay on a server DORIN controls.

(Superseded 1405/09/22: the target architecture changes per D-022 — the public site and the app will run on the same VPS, isolated from each other; see §9 and T-003.)

## 3. Required configuration (to be done only after owner approval)

1. **VPS**: Ubuntu 24.04 LTS, ≥2 GB RAM, ≥2 vCPU, ≥40 GB SSD, with a fixed public IPv4. A data centre in Iran is recommended so staff phones get stable access.
   (Update 1405/09/21: acquired — Radcom VPS16, see §6.)
2. **DNS** (in the Radcom/Plesk DNS panel): add `A  app  → <VPS IP>`. Do not change the existing records of `@` or `www`.
3. **HTTPS**: Let's Encrypt certificate for `app.khanekababdorin.ir` (certbot + nginx), auto-renew. HTTP redirects to HTTPS. HSTS is already enabled in production settings.
4. **Backend**:
   - `DORIN_ENV=production`
   - `DORIN_ALLOWED_HOSTS=app.khanekababdorin.ir`
   - `DORIN_CSRF_TRUSTED_ORIGINS=https://app.khanekababdorin.ir`
   - `DORIN_DB_ENGINE=postgresql`, plus the DB settings (see `src/server/.env.example`)
   - Install: `pip install -r requirements-postgres.txt` → `migrate` → `collectstatic` → `create_owner`
   - The app server listens on 127.0.0.1 only; nginx is the only public entry. nginx must pass `X-Forwarded-Proto` and `X-Forwarded-For`.
   - Run `manage.py check --deploy` before go-live.
   - Uploaded files (apps/files) are stored in `DORIN_UPLOAD_DIR` (default `data/live/uploads`), outside any web root, owned by the app user, mode 750. nginx must NOT serve this folder; downloads go through the app's access check. Set `client_max_body_size 12m;` in nginx (upload limit `DORIN_UPLOAD_MAX_MB`, default 10).
5. **Firewall**: open only ports 80, 443 and SSH (SSH with key login only). PostgreSQL must not be reachable from outside.
6. **Public website link**: add «ورود کارکنان» → `https://app.khanekababdorin.ir/`. This is a change to the live website, so it needs separate approval.

## 4. Production-readiness review

| Area | Status | Risk / recommendation |
|---|---|---|
| Concurrent users / DB | SQLite (local) uses IMMEDIATE transactions, which is safe for a few users but serialises writes. | **Use PostgreSQL in production** (configured, not installed). Row locks (`select_for_update`) on receivables only take real effect on PostgreSQL. |
| Authentication | Django sessions, PBKDF2 hashes, min. 10-character passwords, lockout after 5 failures, owner-only account management, sessions ended on password change or deactivation. | Recommended later: two-factor login for the owner. |
| Role isolation | Enforced on the server (`apps/accounts/permissions.py`). Branch URLs of other branches return 404. The central manager has no financial access. Covered by tests. | Every new view must use `branch_access` / `owner_required`. |
| HTTPS | Production settings force secure cookies, SSL redirect and HSTS. | Needs a real certificate on the VPS. Never run production over plain HTTP. |
| Secrets | `.env` file (git-ignored); `SECRET_KEY` is required in production. | Set `.env` permissions to 600 and owned by the app user. Never send secrets in chat or Git. Rotate the key if it leaks. |
| Audit integrity | `AuditLog` is append-only in the application (update/delete raise errors) and stores user, time, IP and before/after values. | A database admin could still change rows. Recommended: a PostgreSQL trigger blocking UPDATE/DELETE on `core_auditlog`, a DB user for the app without TRUNCATE, and audit rows included in off-site backups. |
| Backups | **None yet.** | Daily `pg_dump` (compressed, encrypted) kept 30 days on the VPS + copied off-server (owner-controlled storage). The uploads folder (`DORIN_UPLOAD_DIR`) must be backed up together with the database. Weekly automated restore test into a scratch database. Back up `.env` separately and securely. |
| Backups (update 1405/09/21) | Still none. | Alternative proposal in PROJECT_MASTER §16: daily DB + files, at least 14 days, plus off-VPS copy. Owner to choose (CLAUDE.md §17 item 2). |
| Backups (Superseded 1405/09/22: … see T-002) | Retention and off-site DECIDED (D-021). | Daily kept 30 days + monthly kept 12 months; off-site = Iranian S3-compatible storage (automatic, daily, encrypted) + monthly copy to the owner's external drive. Provider/cost need owner approval before purchase. The 30-day and 14-day proposals above are superseded. |
| Restore | Not tested. | Document and rehearse: create DB → `pg_restore` → `migrate` → start the service. Target: restore in under 1 hour. |
| Monitoring | None. | Recommended: uptime check of `/accounts/login/`, disk-space alert, certificate-expiry alert. |
| Updates | Manual. | Monthly OS and Python package updates; run the tests before each deploy. |

## 5. Decisions still needed from the owner

1. VPS provider and plan (monthly cost), and who holds the root/SSH credentials.
   (Superseded in part 1405/09/21: provider and plan chosen (§6). Still open: who holds the credentials.)
2. Approval to add the DNS record `app` at Radcom.
3. Where off-site backups are stored, and backup retention.
   (Superseded 1405/09/22: decided — D-021, see §8 and T-002. Still open: choice of storage provider and its cost.)
4. Approval to add the «ورود کارکنان» link to the live website.

## 6. Infrastructure history and current state (added 1405/09/21 (2026-12-12), from owner information)

No IP address, SSH port, server name or login detail is recorded in this repository; they are kept outside it by the owner.

### 6.1 Public website

| Event / fact | Date | Status |
|---|---|---|
| Website version prepared by Claude; Netlify plan cancelled; hosted on Radcom | تاریخ دقیق نامشخص | [DONE-VERIFIED] |
| Nameservers/DNS of khanekababdorin.ir changed at IRNIC to Radcom; site reachable after DNS propagation | تاریخ دقیق نامشخص (owner on 2026-12-12: less than a week on Radcom) | [DONE-VERIFIED] (also seen in the 1405/09/20 check, §1) |
| Website is not connected to the management app or any other service | 1405/09/21 | [DONE-VERIFIED] |
| Redesigned source and owner content management exist in the repo; not uploaded to the host | 1405/09/21 | [DONE-REVIEW] (CLAUDE.md §14) |

Rule (owner, 1405/09/21): the current site must not go offline because of VPS work. Its hosting and DNS stay unchanged until a new version is fully moved, tested and approved. The main domain must never be moved to a new IP by accident; any DNS change is planned and controlled.

### 6.2 Management app subdomain

| Fact | Status |
|---|---|
| app.khanekababdorin.ir is designated for DORIN AI | [DECIDED] |
| DNS record created / app reachable | NOT done (NXDOMAIN on 1405/09/20) |
| api.khanekababdorin.ir for a future API | [PROPOSED] |

### 6.3 VPS

| Fact | Date | Status |
|---|---|---|
| Provider Radcom, plan VPS16 | تاریخ دقیق نامشخص (before 2026-12-12) | [DONE-VERIFIED] |
| OS Ubuntu 24.04.4 LTS | — | [DONE-VERIFIED] |
| Reported resources: 4 vCPU, ~15 GiB RAM, ~4 GiB swap, ~120 GiB disk | — | [DONE-VERIFIED] (owner report) |
| SSH connection and root login succeeded | تاریخ دقیق نامشخص | [DONE-VERIFIED] |
| DORIN AI deployed on the VPS | — | NOT done |
| Website moved to the VPS | — | NOT done ([PROPOSED], needs technical review and owner approval) |
| Website moved to the VPS (note 1405/09/22) | — | direction [DECIDED] D-022; plan [PROPOSED] T-003; NOT done |
| Current stage | 1405/09/21 | Infrastructure preparation and documentation only; no DNS change, current host kept |

### 6.4 Proposed deployment (NOT implemented)

[PROPOSED] Django + PostgreSQL + Nginx + app server (Waitress per PROJECT_MASTER §16; §2 above also mentions gunicorn) + systemd; app and database on localhost only; public access only to required ports. Proposed paths: `/srv/dorin/app`, `/srv/dorin/venv`, `/srv/dorin/uploads`, `/srv/dorin/backups`, `/srv/dorin/website-export` (not necessarily created). Backups: §4 (30 days) and PROJECT_MASTER §16 (≥14 days) are both proposals.

## 7. VPS initial security state (needs security review)

[DONE-REVIEW] As reported at first inspection (date unknown): UFW firewall off; SSH active; root login on; password authentication on.
This is the INITIAL state, not an approved configuration. Target per §3–4: firewall with only 80/443/SSH open, key-only SSH. No SSH or firewall setting may be changed without a verified alternative access path, a rollback plan and owner approval.

(Superseded 1405/09/26 (2026-12-17): the initial state above no longer applies.) [DONE-REVIEW] (owner report, not checked by an agent) The owner hardened the VPS: UFW on with only 22, 80, 443 open; SSH key-only (password login off) with a new passphrase-protected key, old key removed; server admin password changed; fail2ban (5 failures → 1 hour ban); automatic security updates on. Verified by the owner: key login in a new window, site on phone, `dorin-update` ✅. Root login is key-only (`PermitRootLogin prohibit-password` in the sshd drop-in `00-dorin.conf`); password login is fully disabled. `/root/.ssh/dorin_deploy` is the GitHub deploy key of `dorin-update` and must stay. Details: docs/WORKLOG.md I-011.

## 8. T-002 plan (added 1405/09/22 (2026-12-13); full text: docs/tasks/T-002-approved-plan.md)

No IP, port, server name or credential is recorded here (D-018).

| Plan section | Subject | Status |
|---|---|---|
| §1 | Current state: app only on the owner's Windows Surface with SQLite; `backups/` empty; `data/` not in Git | [DONE-VERIFIED] (whether real data is in the dev DB: unknown, treated as possibly real) |
| §2 | Backup on the Surface now (immediate manual copy; later a backup script) | [PROPOSED] |
| §3 | Backups after moving to the VPS and PostgreSQL (`pg_dump`, uploads, `.env` separate, encrypted) | [PROPOSED] |
| §4 | Retention: daily 30 days + monthly 12 months | [DECIDED] (D-021) |
| §5 | Off-site: Iranian S3-compatible storage + monthly copy to owner's external drive | [DECIDED] (D-021); provider and cost need owner approval |
| §6 | Restore tests (before go-live, monthly, Surface test) | [PROPOSED] |
| §7 | VPS hardening checklist, prerequisites and rollback | [PROPOSED] (each step with owner approval) |
| §8 | Launch order without touching the current site or DNS | [PROPOSED] |
| §9 | Owner answers of 1405/09/22 | recorded (D-018, D-021) |
| §11 | Owner principles: confidentiality, AI-vendor independence, working without internet | [DECIDED] (D-018…D-020) |
| §12 | Offline architecture options | [PROPOSED] |

[PROPOSED] A single central VPS alone does not meet D-020 (working without internet): if a branch loses internet it cannot reach the server. Options: a local server per branch, an offline mode in the browser (PWA), or a hybrid. This needs a separate architecture task and owner approval.

## 9. T-003 website migration plan (added 1405/09/22 (2026-12-13); full text: docs/tasks/T-003-approved-plan.md)

Direction [DECIDED] (D-022): the public website moves from Radcom shared hosting to the project VPS; khanekababdorin.ir = site (www redirects to it), app. = DORIN AI, api. = API (only when a real API exists). Nothing below is done. No IP, port, server name, email or credential is recorded here (D-018).

| Plan section | Subject | Status |
|---|---|---|
| §1 | Current state: site live on Radcom Plesk; NS at Radcom; app. not created; VPS bought, not hardened; owner has no domain email | [DONE-VERIFIED] / [DONE-REVIEW] as marked in the plan |
| §2 | Site dependencies: static files, Google verification file, three PHP files, message files (no database), `mail()` notification, `.htaccess` rules, SSL, DNS | [DONE-VERIFIED] (findings); effects [PROPOSED] |
| §3 | Isolation of site and app on one VPS | [PROPOSED] |
| §4 | Advisor notes (hardening first, D-020, single point of failure, own security updates) | [PROPOSED] |
| §5 | Step-by-step migration (prerequisites → hardening → hosting → copy → test without DNS → low TTL → cutover → 3-day monitoring → owner sign-off) | [PROPOSED], each step with its own approval |
| §6 | Publishing later site releases to the VPS | [PROPOSED] |
| §7 | Rollback | [PROPOSED] |

Key points [PROPOSED]:
* Nameservers at IRNIC are NOT changed; only the `@` and `www` records in the Radcom DNS panel are pointed to the VPS. All other records stay untouched.
* VPS hardening (T-002 §7) is done before any public hosting.
* Isolation: separate Linux users for site and app, separate Nginx vhosts, separate directories, its own PHP-FPM pool for the site; PostgreSQL local only, for the app.
* TTL of `@` and `www` lowered before cutover (only the TTL, not the target).
* Three days of monitoring after cutover.
* Rollback = restore the two records to their previous values; the old host stays active and untouched until the owner's final sign-off.
* The site's message files are customer data: backed up per D-021, never in Git.
* D-020: the app cannot rely only on the VPS; offline operation of branches stays a separate architecture task (T-002 §12).
* The current live version moves first; the redesigned `src/website` is published later as a separate step.
