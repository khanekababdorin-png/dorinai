# T-021 — HTTPS preparation for app.khanekababdorin.ir (docs only)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 (2026-12-14) |
| Written by | Claude Code (from the owner's direct prompt; no separate PM task file) |
| Approved by | Owner, 1405/09/23 (2026-12-14) — direct prompt |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | I-009, D-018, CLAUDE.md §6, §17 item 2, docs/architecture/deployment-and-security.md |

## 1. Goal (هدف)
The owner deployed the app on the VPS by hand (service `dorin`, Waitress on the local loopback, static in /opt/data/staticfiles). Prepare, locally only, the nginx site file and copy-paste steps to put it behind nginx with HTTPS once the DNS record `app` exists.

## 2. Acceptance criteria (معیار پذیرش)
- [x] `docs/deploy/nginx-dorin-app.conf`: HTTP server block, proxy to Waitress, `/static/` alias, `client_max_body_size 20M`, proxy headers
- [x] `docs/deploy/https-steps.md`: install conf, `nginx -t`, `certbot --nginx`, env vars, remove `DORIN_SSL_REDIRECT=0`, restart, verify
- [x] WORKLOG infrastructure event (no IPs, ports or passwords)
- [x] No app code change; tests/checks recorded

## 3. Constraints (محدودیت‌ها)
- Local only: no server, DNS or internet access by the agent. Nothing was run on the server.
- No secrets, server IP or SSH port in the files (placeholder `<SERVER>`).

## 7. Implementation report (گزارش اجرا)
- Env var names checked in `src/server/dorin/settings.py`: `DORIN_ALLOWED_HOSTS`, `DORIN_CSRF_TRUSTED_ORIGINS`, `DORIN_SSL_REDIRECT` (production default True), `DORIN_HSTS_SECONDS`; production sets `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`, so nginx sends `X-Forwarded-Proto $scheme`. `apps/core/audit.py` takes the last `X-Forwarded-For` address in production → `$proxy_add_x_forwarded_for`.
- Waitress drops untrusted `X-Forwarded-*` headers; the steps add `--trusted-proxy=127.0.0.1 --trusted-proxy-headers="x-forwarded-for x-forwarded-proto"` to avoid an HTTPS redirect loop and keep real client IPs in the audit log. Not verifiable locally (Waitress not installed in the local .venv): the owner checks with step 9.
- `/sw.js` and `/manifest.webmanifest` are Django views, not static files: they go through `location /`. No `/media/` location (uploads only via the access-checked view).
- The loopback upstream `127.0.0.1:8000` appears in the nginx file by design (owner-given, not a public address or secret).

## 8. Test results
307 run, 307 passed, 0 failed; check: no issues; makemigrations --check: no changes (WORKLOG W-035). Not checked: nginx/certbot/Waitress on the server (no server access).

## 9. Open points
- DNS record `app` at Radcom (owner).
- Server: owner user (`create_owner`), backups, SSH/firewall hardening — separate tasks.
