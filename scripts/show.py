#!/usr/bin/env python3
"""Show where the report of our build differs from the reference on one script.

  python scripts/show.py FILE [OPTIONS]     # options for `eval`, such as --no-strict
"""
import difflib, re, subprocess, sys
from parity import ORACLE, OURS

def lines(binary):
    p = subprocess.run([str(binary), "eval", *sys.argv[1:]], capture_output=True, text=True, encoding="utf-8")
    return re.sub(r"\[[0-9.]+ms\]", "[ms]", p.stdout + p.stderr).replace(" | part", "\n| part").splitlines()

for line in difflib.unified_diff(lines(ORACLE), lines(OURS), "reference", "ours", n=0, lineterm=""):
    print(line[:400])
