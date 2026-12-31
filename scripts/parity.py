#!/usr/bin/env python3
"""Compare our Blood build with the reference Sculta binary on corpus/.

  python scripts/parity.py                 # compare ./sculta.exe with the reference
  python scripts/parity.py corpus/01-primitives
  python scripts/parity.py --text          # also compare the report text and error messages
  python scripts/parity.py --no-files      # only the statistics, no exported files and no previews
  python scripts/parity.py --record        # write reference results to corpus/expected/
The reference is oracle/sculta.exe (v0.6.0). Elapsed times and free text are ignored.

Statistics may differ by a relative 1e-6 (TOL). Exported files (.glb, .stl and .obj, of the last
part and of the whole scene) have to be equal byte for byte, so there is no tolerance for them.
Previews are drawn with every set of options in PICTURES. All their pixels have to be equal, again
without a tolerance; only the compression of the PNG files may differ.

A line `# flags: --pivot base --smooth 50` in a script adds options to the command line.
"""
import json, math, os, pathlib, re, shlex, struct, subprocess, sys, tempfile, zlib
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
ORACLE = ROOT / "oracle" / "sculta.exe"
OURS = ROOT / ("sculta.exe" if sys.platform == "win32" else "sculta")
TOL = 1e-6
FORMATS = ["glb", "stl", "obj"]
PICTURES = ["", "--scene --view iso --size 300 --aa", "--mode wire --view left --size 256", "--scene --mode scale",
            "--mode scale --view top --size 256", "--scene --mode section", "--mode section --view right --aa --size 200"]

def flags(script):
    found = re.search(r"^# flags: (.*)$", script.read_text(encoding="utf-8"), re.M)
    return shlex.split(found[1]) if found else []

def call(binary, script, *options):
    return subprocess.run([str(binary), "eval", *options, *flags(script), str(script)],
                          capture_output=True, text=True, encoding="utf-8", cwd=script.parent, timeout=300)

def run(binary, script, text=False):
    return read_report(call(binary, script, "--strict", "--scene", "--json"), text)

def read_report(p, text):
    try:
        data = json.loads(p.stdout)
    except ValueError:
        data = {}
    out = {"exit": p.returncode, "ok": data.get("ok"), "parts": data.get("parts", {})}
    if data.get("boolean_approximate"):
        out["boolean_approximate"] = True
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

def export(binary, script, scene, text=False):
    """The report, the messages and the exported files. Broken solids are let through here."""
    with tempfile.TemporaryDirectory(prefix="sculta-parity-") as folder:
        paths = [pathlib.Path(folder) / f"out.{f}" for f in FORMATS]
        p = call(binary, script, "--no-strict", "--json", *(["--scene"] if scene else []), "--out", ",".join(map(str, paths)))
        files = {q.suffix: q.read_bytes() if q.exists() else None for q in paths}
        p.stdout = p.stdout.replace(json.dumps(folder)[1:-1], "")
        return read_report(p, text), p.stderr.replace(folder, ""), files

def read_glb(data):
    """The JSON of a GLB file and, for every accessor, its numbers."""
    size = struct.unpack_from("<I", data, 12)[0]
    doc, body = json.loads(data[20:20 + size]), data[28 + size:]
    lists = []
    for a in doc["accessors"]:
        view = doc["bufferViews"][a["bufferView"]]
        kind = {5123: "H", 5125: "I", 5126: "f"}[a["componentType"]]
        count = view["byteLength"] // struct.calcsize(kind)
        lists.append(struct.unpack_from(f"<{count}{kind}", body, view["byteOffset"]))
    return doc, lists

def explain(kind, want, got):
    """What differs between two files that are not equal."""
    if want is None or got is None:
        return "only one of the programs wrote it"
    if kind == ".glb":
        (a, xs), (b, ys) = read_glb(want), read_glb(got)
        found = diff(a, b)
        for i, (x, y) in enumerate(zip(xs, ys)):
            if x != y:
                far = max(abs(p - q) for p, q in zip(x, y))
                found.append(f"accessor {i}: {len(x)} and {len(y)} numbers, up to {far} apart")
        return "; ".join(found[:3]) or "the same content, written differently"
    if kind == ".obj":
        a, b = want.split(b"\n"), got.split(b"\n")
        lines = [f"line {i + 1}: {x.decode()} != {y.decode()}" for i, (x, y) in enumerate(zip(a, b)) if x != y]
        return f"{len(lines)} lines, {lines[:1]}" if lines else f"{len(a)} and {len(b)} lines"
    changed = sum(want[i:i + 50] != got[i:i + 50] for i in range(84, len(want), 50))
    return f"{len(want)} and {len(got)} bytes, {changed} triangles"

def compare_files(script, text=False):
    out = []
    for scene in (False, True):
        name = "scene" if scene else "part"
        want, got = export(ORACLE, script, scene, text), export(OURS, script, scene, text)
        out += [name + d for d in diff(want[0], got[0])]
        out += [f"{name}: {want[1]!r} != {got[1]!r}"] * (text and want[1] != got[1])
        for kind, data in want[2].items():
            if data != got[2][kind]:
                out.append(f"{name}{kind}: {explain(kind, data, got[2][kind])}")
    return out

def preview(binary, script, options):
    """The exit code, the messages and the preview, as its size and pixels."""
    with tempfile.TemporaryDirectory(prefix="sculta-parity-") as folder:
        path = pathlib.Path(folder) / "out.png"
        p = call(binary, script, "--no-strict", "--render", str(path), *options)
        return p.returncode, p.stderr.replace(folder, ""), read_png(path.read_bytes()) if path.exists() else None

def read_png(data):
    """Width, height and the rows of an RGB picture, as differences between neighbouring pixels."""
    at, head, body = 8, b"", b""
    while at < len(data):
        size, kind = struct.unpack_from(">I4s", data, at)
        if kind == b"IHDR":
            head = data[at + 8:at + 8 + size]
        if kind == b"IDAT":
            body += data[at + 8:at + 8 + size]
        at += size + 12
    width, height, *kind = struct.unpack(">IIBBBBB", head)
    rows = zlib.decompress(body)
    # Both programs store all rows this way, so equal rows mean equal pixels.
    assert kind == [8, 2, 0, 0, 0] and set(rows[::width * 3 + 1]) == {1}, "unexpected kind of PNG"
    return width, height, rows

def pixels(picture):
    width, height, rows = picture
    out = []
    for y in range(height):
        last = [0, 0, 0]
        for x in range(width):
            at = y * (width * 3 + 1) + 1 + x * 3
            last = [(a + b) & 255 for a, b in zip(last, rows[at:at + 3])]
            out.append(last)
    return out

def compare_preview(script, options, text=False):
    want, got = (preview(b, script, shlex.split(options)) for b in (ORACLE, OURS))
    name = f"preview [{options}]: "
    if want[0] != got[0] or (text and want[1] != got[1]) or not want[2] or not got[2]:
        return [] if want == got or (not text and want[::2] == got[::2]) else [name + f"{want[:2]} != {got[:2]}"]
    if want[2] == got[2]:
        return []
    if want[2][:2] != got[2][:2]:
        return [name + f"size {want[2][:2]} != {got[2][:2]}"]
    far = [max(abs(p - q) for p, q in zip(a, b)) for a, b in zip(pixels(want[2]), pixels(got[2]))]
    return [name + f"{sum(map(bool, far))} pixels differ, by up to {max(far)}"]

def compare(script, text=False, files=True):
    """The differences between our binary and the reference on one script."""
    want = run(ORACLE, script, text)
    try:
        return diff(want, run(OURS, script, text)) + (compare_files(script, text) + [d for o in PICTURES for d in compare_preview(script, o, text)] if files else [])
    except subprocess.TimeoutExpired:
        return ["timeout"]

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    text = "--text" in sys.argv
    files = "--no-files" not in sys.argv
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
        for name, problems in zip(names, pool.map(lambda s: compare(s, text, files), scripts)):
            failed += bool(problems)
            print(("FAIL " if problems else "ok   ") + str(name) + ("  " + "; ".join(p[:300] for p in problems[:3]) if problems else ""))
    print(f"\n{len(scripts) - failed}/{len(scripts)} match")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
