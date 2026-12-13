"""PostToolUse hook (T-017): after Claude edits any models.py, run `manage.py check` and
`manage.py makemigrations --check --dry-run` in src/server and report problems back to Claude.
Uses the project's virtualenv. A failing makemigrations check usually means "create a NEW migration"."""
import json
import os
import subprocess
import sys

try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)
ti = data.get("tool_input") or {}
path = (ti.get("file_path") or "").replace("\\", "/")
if os.path.basename(path) != "models.py":
    sys.exit(0)
root = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()
server = os.path.join(root, "src", "server")
py = os.path.join(root, ".venv", "Scripts", "python.exe")
if not os.path.exists(py):
    py = os.path.join(root, ".venv", "bin", "python")
problems = []
for args in (["check"], ["makemigrations", "--check", "--dry-run"]):
    r = subprocess.run([py, "manage.py", *args], cwd=server, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=110)
    if r.returncode != 0:
        out = (r.stdout + r.stderr).strip().splitlines()
        problems.append(f"manage.py {' '.join(args)} failed:\n" + "\n".join(out[-15:]))
if problems:
    print(json.dumps({"decision": "block",
                      "reason": "models.py changed — Django checks failed:\n\n" + "\n\n".join(problems),
                      "systemMessage": "models.py: Django check / makemigrations --check failed"}, ensure_ascii=False))
else:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                      "additionalContext": "models.py hook: manage.py check and makemigrations --check passed."}}))
sys.exit(0)
