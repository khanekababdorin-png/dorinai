"""PreToolUse hook (T-017): Claude may NOT edit secrets, runtime data or migrations that already exist.

Blocked for Write / Edit / MultiEdit / NotebookEdit:
  - any file whose name starts with ".env" (except the committed template ".env.example")
  - anything under <project>/data/            (databases, uploads, exports)
  - an EXISTING file apps/<app>/migrations/0*.py  (applied migrations are never edited; a NEW one may be created)
Reads the hook JSON from stdin; prints a deny decision as JSON, or nothing to allow."""
import json
import os
import re
import sys

try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if data.get("tool_name") not in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
    sys.exit(0)
ti = data.get("tool_input") or {}
path = ti.get("file_path") or ti.get("notebook_path") or ""
if not path:
    sys.exit(0)
root = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()
full = os.path.normcase(os.path.abspath(os.path.join(root, path)))
rel = os.path.relpath(full, os.path.normcase(os.path.abspath(root))).replace("\\", "/")
name = os.path.basename(full)

reason = None
if name.startswith(".env") and name != ".env.example":
    reason = f"«{rel}» یک فایل اسرار (.env) است؛ فقط مالک آن را تغییر می‌دهد (CLAUDE.md §3، D-018)."
elif rel == "data" or rel.startswith("data/"):
    reason = f"«{rel}» داخل data/ است (پایگاه داده و فایل‌های واقعی)؛ Claude آن را ویرایش نمی‌کند."
elif re.search(r"(^|/)apps/[^/]+/migrations/0[^/]*\.py$", rel) and os.path.exists(full):
    reason = (f"«{rel}» یک مهاجرت موجود است؛ مهاجرت اعمال‌شده هرگز ویرایش نمی‌شود (CLAUDE.md §16). "
              f"برای تغییر، یک مهاجرت جدید بسازید.")
if reason:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))
sys.exit(0)
