"""DORIN AI — backup / restore helper (T-018). Called by scripts/backup.ps1 and scripts/restore.ps1.

Standard library only (sqlite3, zipfile, json, hashlib); no Django, no network, no secrets.
- The database is copied with SQLite's ONLINE BACKUP API (consistent even while the app is running), never by a raw
  file copy.
- Every backup is verified: PRAGMA integrity_check = ok, the copy opens, key tables are counted; the counts and a
  SHA-256 of each file go into manifest.json.
- Retention: newest 30 daily backups; the first backup of each Jalali month is also kept in monthly/ (newest 12).

Commands:
  backup  --db PATH --uploads DIR --dest BACKUPS_DIR [--brand DIR] [--keep-daily 30] [--keep-monthly 12]
          (--brand: ignored since T-070 (owner): no brand-originals.zip any more — it held the ~15 GB brand videos;
           the brand originals live in docs/brand and go to the flash backup without videos)
  Videos (VIDEO_EXT) are never put into any backup (T-070, owner).
  verify  --backup FOLDER
  restore --backup FOLDER|latest --dest BACKUPS_DIR --target PATH [--overwrite-live --live PATH]
  copy    --db PATH --target PATH          (online copy, used by /migration-dry-run)
"""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import shutil
import sqlite3
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY_TABLES = ["core_location", "accounts_user", "core_auditlog", "branch_cashclosing", "branch_cashclosingpersonline",
              "branch_expense", "finance_sourceexit", "parties_counterparty", "parties_partyaccount",
              "parties_counterpartyentry", "parties_barat", "central_centralinvoice", "central_centralpayment",
              "personnel_employee", "files_attachment"]


VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".3gp", ".ts", ".m2ts",
             ".mts"}                                    # T-070 (owner): never in a backup
REMOVED_ZIPS = {"brand-originals.zip"}                  # T-070 (owner): deleted from old backups; verify skips it if gone


def _is_video(name):
    return os.path.splitext(name)[1].lower() in VIDEO_EXT


def _jalali():
    spec = importlib.util.spec_from_file_location(
        "dorin_jalali", os.path.join(ROOT, "src", "server", "apps", "core", "jalali.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def online_copy(src, dst):
    """SQLite online backup API: a consistent snapshot even if the app writes meanwhile."""
    if not os.path.exists(src):
        raise SystemExit(f"database not found: {src}")
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    if os.path.exists(dst):
        os.remove(dst)
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def check_db(path):
    """(ok, integrity, {table: count}) — opens the file read-only."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        existing = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        counts = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in KEY_TABLES if t in existing}
    finally:
        con.close()
    ok = integrity == "ok" and "core_location" in counts and counts["core_location"] > 0
    return ok, integrity, counts


def _log(dest, line):
    with open(os.path.join(dest, "backup.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _prune(folder, keep):
    items = sorted(d for d in os.listdir(folder) if os.path.isdir(os.path.join(folder, d)))
    for d in items[:-keep] if keep > 0 else []:
        shutil.rmtree(os.path.join(folder, d))
    return max(len(items) - keep, 0)


def cmd_backup(a):
    j = _jalali()
    now = datetime.datetime.now()
    jy, jm, jd = j.gregorian_to_jalali(now.year, now.month, now.day)
    base = os.path.splitext(os.path.basename(a.db))[0]
    name = f"{now:%Y-%m-%d_%H%M%S}_{jy:04d}-{jm:02d}-{jd:02d}_{base}"      # ISO first: sorts by time
    daily = os.path.join(a.dest, "daily")
    folder = os.path.join(daily, name)
    os.makedirs(folder, exist_ok=False)
    stamp = f"{now:%Y-%m-%d %H:%M:%S} ({jy}/{jm:02d}/{jd:02d})"
    try:
        db_copy = os.path.join(folder, os.path.basename(a.db))
        online_copy(a.db, db_copy)
        up_zip = os.path.join(folder, "uploads.zip")
        n_files = 0
        with zipfile.ZipFile(up_zip, "w", zipfile.ZIP_DEFLATED) as z:
            if os.path.isdir(a.uploads):
                for r, _, files in os.walk(a.uploads):
                    for fn in files:
                        if _is_video(fn):                          # T-070: no video in any backup
                            continue
                        p = os.path.join(r, fn)
                        z.write(p, os.path.relpath(p, a.uploads))
                        n_files += 1
        n_brand, brand_zip = 0, None                # T-070 (owner): brand-originals.zip is no longer made (--brand ignored)
        ok, integrity, counts = check_db(db_copy)
        with zipfile.ZipFile(up_zip) as z:
            zip_ok = z.testzip() is None
        if brand_zip:
            with zipfile.ZipFile(brand_zip) as z:
                zip_ok = zip_ok and z.testzip() is None
        manifest = {"created": now.isoformat(timespec="seconds"), "jalali": f"{jy}/{jm:02d}/{jd:02d}",
                    "source_db": os.path.abspath(a.db), "uploads_dir": os.path.abspath(a.uploads),
                    "uploads_present": os.path.isdir(a.uploads), "uploads_files": n_files,
                    "integrity": integrity, "counts": counts, "zip_ok": zip_ok,
                    "sha256": {os.path.basename(db_copy): _sha256(db_copy), "uploads.zip": _sha256(up_zip)}}
        if brand_zip:
            manifest.update({"brand_dir": os.path.abspath(a.brand), "brand_present": os.path.isdir(a.brand),
                             "brand_files": n_brand})
            manifest["sha256"]["brand-originals.zip"] = _sha256(brand_zip)
        with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        if not (ok and zip_ok):
            raise SystemExit(f"verification failed: integrity={integrity} zip_ok={zip_ok} counts={counts}")
    except BaseException as e:
        shutil.rmtree(folder, ignore_errors=True)
        _log(a.dest, f"{stamp} FAILED {name}: {e}")
        raise
    monthly_note = ""
    monthly = os.path.join(a.dest, "monthly")
    os.makedirs(monthly, exist_ok=True)
    tag = f"_{jy:04d}-{jm:02d}-"
    if not any(tag in d for d in os.listdir(monthly)):          # first backup of this Jalali month (normally the 1st)
        shutil.copytree(folder, os.path.join(monthly, name))
        monthly_note = " +monthly"
    pruned = _prune(daily, a.keep_daily) + _prune(monthly, a.keep_monthly)
    size_kb = sum(os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder)) // 1024
    line = (f"{stamp} OK {name} ({size_kb} KB) integrity=ok tables={len(counts)} "
            f"closings={counts.get('branch_cashclosing', 0)} expenses={counts.get('branch_expense', 0)} "
            f"uploads={n_files} brand={n_brand}{monthly_note} pruned={pruned}")
    _log(a.dest, line)
    print(line)
    print(folder)


def _resolve(backup, dest):
    if backup == "latest":
        daily = os.path.join(dest, "daily")
        items = sorted(d for d in os.listdir(daily) if os.path.isdir(os.path.join(daily, d)))
        if not items:
            raise SystemExit("no backup found")
        return os.path.join(daily, items[-1])
    return backup


def _verify_folder(folder):
    with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as f:
        m = json.load(f)
    dbs = [n for n in m["sha256"] if not n.endswith(".zip")]
    db = os.path.join(folder, dbs[0])
    for n, h in m["sha256"].items():
        if n in REMOVED_ZIPS and not os.path.exists(os.path.join(folder, n)):
            continue                                    # T-070: removed on the owner's order; not needed for a restore
        if _sha256(os.path.join(folder, n)) != h:
            raise SystemExit(f"checksum mismatch: {n}")
    ok, integrity, counts = check_db(db)
    if not ok or counts != m["counts"]:
        raise SystemExit(f"backup check failed: integrity={integrity} counts differ={counts != m['counts']}")
    return m, db


def cmd_verify(a):
    m, _ = _verify_folder(a.backup)
    print(f"OK {a.backup} integrity=ok counts match manifest ({len(m['counts'])} tables)")


def cmd_restore(a):
    folder = _resolve(a.backup, a.dest)
    m, db = _verify_folder(folder)
    target = os.path.abspath(a.target)
    if a.overwrite_live:
        live = os.path.abspath(a.live)
        if target != live:
            raise SystemExit("--overwrite-live needs --target equal to --live")
        safety = live + f".before-restore-{datetime.datetime.now():%Y%m%d%H%M%S}"
        online_copy(live, safety)                     # keep the current live DB first
        print(f"safety copy of the live DB: {safety}")
    elif a.live and os.path.normcase(target) == os.path.normcase(os.path.abspath(a.live)):
        raise SystemExit("refusing to overwrite the live database without --overwrite-live")
    online_copy(db, target)
    ok, integrity, counts = check_db(target)
    if not ok or counts != m["counts"]:
        raise SystemExit(f"restored copy check failed: integrity={integrity}")
    up_dir = os.path.join(os.path.dirname(target), "uploads")
    with zipfile.ZipFile(os.path.join(folder, "uploads.zip")) as z:
        names = z.namelist()
        if names:
            z.extractall(up_dir)
    print(f"RESTORED {os.path.basename(folder)} -> {target} integrity=ok counts match ({len(counts)} tables); "
          f"uploads: {len(names)} files -> {up_dir if names else 'none'}")


def cmd_copy(a):
    online_copy(a.db, a.target)
    ok, integrity, counts = check_db(a.target)
    if not ok:
        raise SystemExit(f"copy check failed: {integrity}")
    print(f"COPIED -> {a.target} integrity=ok")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("backup")
    b.add_argument("--db", required=True)
    b.add_argument("--uploads", required=True)
    b.add_argument("--dest", required=True)
    b.add_argument("--brand", default="")
    b.add_argument("--keep-daily", type=int, default=30)
    b.add_argument("--keep-monthly", type=int, default=12)
    v = sp.add_parser("verify")
    v.add_argument("--backup", required=True)
    r = sp.add_parser("restore")
    r.add_argument("--backup", required=True)
    r.add_argument("--dest", required=True)
    r.add_argument("--target", required=True)
    r.add_argument("--live", default="")
    r.add_argument("--overwrite-live", action="store_true")
    c = sp.add_parser("copy")
    c.add_argument("--db", required=True)
    c.add_argument("--target", required=True)
    a = p.parse_args()
    {"backup": cmd_backup, "verify": cmd_verify, "restore": cmd_restore, "copy": cmd_copy}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
