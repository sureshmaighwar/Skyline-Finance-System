#!/usr/bin/env python
"""Run targeted tests from repo root (avoids shell apostrophe issues)."""
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
os.chdir(ROOT)
py = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
if not os.path.isfile(py):
    py = sys.executable
args = [py, "manage.py", "test"] + sys.argv[1:]
raise SystemExit(subprocess.call(args))
