# Deployment, Security and Backups — DORIN AI

Status: **planning only**. Nothing has been deployed. No DNS, hosting or live-website change has been made.
Inspected: 1405/09/20 (2026-12-11), using read-only DNS and HTTP checks.

## 1. Current state (as inspected)

| Item | Finding |
|---|---|
| Public website | `https://khanekababdorin.ir` (and `www`) → `185.192.112.15`. nginx in front of **Plesk** (`X-Powered-By: PleskLin`): a shared hosting panel. A static Persian RTL HTML site. |
| DNS | Nameservers `ns2.radcom.hosting`, `ns84.radcom.hosting`. The DNS zone is managed at the hosting provider (Radcom). |
| `app.khanekababdorin.ir` | **Does not exist yet** (NXDOMAIN). |
| Management app | Runs only locally (`src/server`, Django). Not reachable from the internet. |

## 2. Target architecture

```
Public visitors ──► khanekababdorin.ir        (existing Plesk shared hosting — unchanged, static site)
                         │  link «ورود کارکنان» → https://app.khanekababdorin.ir/
Staff (phones/PCs) ──► app.khanekababdorin.ir (separate VPS)
                         nginx (HTTPS, Let's Encrypt) → waitress/gunicorn → Django → PostgreSQL (same VPS, local only)
```

- The public website and the management backend stay **fully separate**: different servers, no shared database, no shared credentials.
- The app is NOT hosted on the Plesk shared plan. Shared plans usually cannot run a long-running Python service plus PostgreSQL with full control, and business data must stay on a server DORIN controls.

## 3. Required configuration (to be done only after owner approval)

1. **VPS**: Ubuntu 24.04 LTS, ≥2 GB RAM, ≥2 vCPU, ≥40 GB SSD, with a fixed public IPv4. A data centre in Iran is recommended so staff phones get stable access.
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
| Restore | Not tested. | Document and rehearse: create DB → `pg_restore` → `migrate` → start the service. Target: restore in under 1 hour. |
| Monitoring | None. | Recommended: uptime check of `/accounts/login/`, disk-space alert, certificate-expiry alert. |
| Updates | Manual. | Monthly OS and Python package updates; run the tests before each deploy. |

## 5. Decisions still needed from the owner

1. VPS provider and plan (monthly cost), and who holds the root/SSH credentials.
2. Approval to add the DNS record `app` at Radcom.
3. Where off-site backups are stored, and backup retention.
4. Approval to add the «ورود کارکنان» link to the live website.
