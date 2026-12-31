#!/usr/bin/env python3
"""Time our build and the reference on scripts.

  python scripts/bench.py FILE...
Shows the best of seven runs: the whole process, and the evaluation time it reports.
"""
import json, pathlib, subprocess, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent

def best(binary, script):
    wall, inner, note = [], [], ""
    for _ in range(7):
        start = time.perf_counter()
        p = subprocess.run([str(binary), "eval", "--scene", "--json", script], capture_output=True, encoding="utf-8")
        wall.append((time.perf_counter() - start) * 1e3)
        data = json.loads(p.stdout)
        inner.append(data.get("elapsed_ms", 0.0))
        note = data.get("error", "")[:80]
    return min(wall), min(inner), note

for script in sys.argv[1:]:
    a = best(ROOT / "oracle" / "sculta.exe", script)
    b = best(ROOT / "sculta.exe", script)
    ratio = b[1] / a[1] if a[1] else float("nan")
    print(f"{pathlib.Path(script).stem:28} reference {a[1]:8.1f} ms ({a[0]:.0f})  ours {b[1]:8.1f} ms ({b[0]:.0f})  x{ratio:.2f} {a[2]} {b[2]}")
