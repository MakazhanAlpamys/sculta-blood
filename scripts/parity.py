#!/usr/bin/env python3
"""Compare our Blood build with the reference Sculta binary on corpus/.

  python scripts/parity.py                 # compare ./sculta.exe with the reference
  python scripts/parity.py corpus/01-primitives
  python scripts/parity.py --text          # also compare the report text and error messages
  python scripts/parity.py --record        # write reference results to corpus/expected/
The reference is oracle/sculta.exe (v0.6.0). Elapsed times and free text are ignored.
"""
import json, math, os, pathlib, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
ORACLE = ROOT / "oracle" / "sculta.exe"
OURS = ROOT / ("sculta.exe" if sys.platform == "win32" else "sculta")
TOL = 1e-6

def run(binary, script, text=False):
    p = subprocess.run([str(binary), "eval", "--strict", "--scene", "--json", str(script)],
                       capture_output=True, text=True, encoding="utf-8", cwd=script.parent, timeout=300)
    try:
        data = json.loads(p.stdout)
    except ValueError:
        data = {}
    out = {"exit": p.returncode, "ok": data.get("ok"), "parts": data.get("parts", {})}
    if data.get("sections"):
        out["sections"] = data["sections"]
    if instances := re.findall(r"^instances: .*", data.get("text") or "", re.M):
        out["instances"] = instances[0]
    if text:
        for key in ("text", "diff", "warnings", "error"):
            out[key] = data.get(key)
        out["text"] = re.sub(r"\[[0-9.]+ms\]", "[ms]", out["text"] or "")
    return out

def diff(want, got, path=""):
    if isinstance(want, dict) and isinstance(got, dict):
        out = []
        for k in sorted(set(want) | set(got)):
            out += diff(want.get(k), got.get(k), f"{path}.{k}")
        return out
    if isinstance(want, list) and isinstance(got, list) and len(want) == len(got):
        return [d for i, (a, b) in enumerate(zip(want, got)) for d in diff(a, b, f"{path}[{i}]")]
    if isinstance(want, float) and isinstance(got, (int, float)):
        return [] if math.isclose(want, got, rel_tol=TOL, abs_tol=TOL) else [f"{path}: {want} != {got}"]
    return [] if want == got else [f"{path}: {want} != {got}"]

def compare(script, text=False):
    """The differences between our binary and the reference on one script."""
    want = run(ORACLE, script, text)
    try:
        return diff(want, run(OURS, script, text))
    except subprocess.TimeoutExpired:
        return ["timeout"]

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    text = "--text" in sys.argv
    record = "--record" in sys.argv
    base = pathlib.Path(args[0]).resolve() if args else ROOT / "corpus"
    scripts = sorted(base.rglob("*.sculta"))
    if not scripts:
        sys.exit(f"no scripts in {base}")
    if not record and not OURS.exists():
        sys.exit(f"{OURS.name} not found: run `blood build` first")
    names = [s.relative_to(ROOT / "corpus").with_suffix("") for s in scripts]
    failed = 0
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        if record:
            for name, want in zip(names, pool.map(lambda s: run(ORACLE, s, text), scripts)):
                out = ROOT / "corpus" / "expected" / f"{name}.json"
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(json.dumps(want, indent=1, sort_keys=True), encoding="utf-8")
                print(f"recorded {name} exit={want['exit']} parts={len(want['parts'])}")
            return
        for name, problems in zip(names, pool.map(lambda s: compare(s, text), scripts)):
            failed += bool(problems)
            print(("FAIL " if problems else "ok   ") + str(name) + ("  " + "; ".join(problems[:3]) if problems else ""))
    print(f"\n{len(scripts) - failed}/{len(scripts)} match")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
