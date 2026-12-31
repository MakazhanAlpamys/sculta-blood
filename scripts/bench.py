#!/usr/bin/env python3
"""Time our build and the reference on scripts.

  python scripts/bench.py FILE...
  python scripts/bench.py --files FILE...
  python scripts/bench.py --pictures FILE...
Shows the best of seven runs: the whole process, and the evaluation time it reports. With --files,
how much longer the process takes when it also exports the whole scene to each format, and with
--pictures when it also draws a preview.
"""
import json, pathlib, subprocess, sys, tempfile, time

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

def wall(folder, binary, script, *options):
    times = []
    for _ in range(7):
        start = time.perf_counter()
        subprocess.run([str(binary), "eval", "--scene", "--no-strict", *options, script], capture_output=True, cwd=folder)
        times.append((time.perf_counter() - start) * 1e3)
    return min(times)

OUTPUTS = {
    "--files": {kind: ["--out", f"out.{kind}"] for kind in ("glb", "stl", "obj")},
    "--pictures": {name: ["--render", "out.png", *options.split()] for name, options in
                   {"512": "", "iso": "--view iso", "2048 aa": "--size 2048 --aa", "section": "--mode section"}.items()}}

def bench_outputs(script, outputs):
    script = str(pathlib.Path(script).resolve())
    line = f"{pathlib.Path(script).stem:24}"
    with tempfile.TemporaryDirectory(prefix="sculta-bench-") as folder:
        binaries = [ROOT / "oracle" / "sculta.exe", ROOT / "sculta.exe"]
        plain = [wall(folder, b, script) for b in binaries]
        for kind, options in outputs.items():
            a, b = (wall(folder, x, script, *options) - p for x, p in zip(binaries, plain))
            line += f"  {kind} {a:6.1f} / {b:6.1f} ms x{b / max(a, 0.1):.2f}"
    print(line)

for script in sys.argv[1:]:
    if script in OUTPUTS:
        continue
    if chosen := [OUTPUTS[a] for a in sys.argv if a in OUTPUTS]:
        bench_outputs(script, chosen[0])
        continue
    a = best(ROOT / "oracle" / "sculta.exe", script)
    b = best(ROOT / "sculta.exe", script)
    ratio = b[1] / a[1] if a[1] else float("nan")
    print(f"{pathlib.Path(script).stem:28} reference {a[1]:8.1f} ms ({a[0]:.0f})  ours {b[1]:8.1f} ms ({b[0]:.0f})  x{ratio:.2f} {a[2]} {b[2]}")
