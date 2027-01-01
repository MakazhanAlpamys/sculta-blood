#!/usr/bin/env python3
"""Compare our Blood build with the reference Sculta binary on corpus/.

  python scripts/parity.py                 # compare ./sculta.exe with the reference
  python scripts/parity.py corpus/01-primitives
  python scripts/parity.py --no-files      # no exported files, previews and findings of `lint`
  python scripts/parity.py --no-text       # ignore report texts and messages
  python scripts/parity.py --record        # write reference results to corpus/expected/
The references are oracle/sculta.exe and oracle/sculta-mcp.exe (v0.6.0). Elapsed times are ignored.

Statistics may differ by a relative 1e-6 (TOL). Exported files (all the FORMATS, of the last part
and of the whole scene) have to be equal byte for byte, so there is no tolerance for them. The same
goes for technical drawings (DRAWINGS) with the labels of holes.
Previews are drawn with every set of options in PICTURES. All their pixels have to be equal, again
without a tolerance; only the compression of the PNG files may differ. The findings of `lint` with
every set of options in LINTS have to be equal character by character, as text and as JSON.

A `.jsonl` file holds the messages of an MCP session, which both servers get. All answers have to be
equal, and so do the files that the servers write; pictures are compared by their pixels.

An `.args` file holds command lines. Each runs in a new folder with a copy of the files next to it, and
`< FILE` at the end gives it a file as input. Exit codes, output, messages and written files have to be equal.
Only the size in bytes that `convert` prints for a PNG is left out, because the compression differs.

Two programs that fail in the same way match too. So the last line also says how many scripts make a
model in the reference, and how many exported files it wrote: a folder where these are 0 tests only errors.

A line `# flags: --pivot base --smooth 50` in a script adds options to the command line.
"""
import base64, json, math, os, pathlib, re, shlex, shutil, struct, subprocess, sys, tempfile, zlib
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
ORACLE = ROOT / "oracle" / "sculta.exe"
OURS = ROOT / ("sculta.exe" if sys.platform == "win32" else "sculta")
ORACLE_MCP = [str(ROOT / "oracle" / "sculta-mcp.exe")]
OURS_MCP = [str(OURS), "mcp"]
TOL = 1e-6
FORMATS = ["glb", "stl", "obj", "gltf", "ply", "off", "3mf", "usda", "usdz", "dae", "amf", "x3d", "wrl", "vox", "dxf", "step"]
DRAWINGS = ["svg", "pdf"]
BUILT, WRITTEN = [], []  # Scripts with a model and files of the reference that were compared.
PICTURES = ["", "--scene --view iso --size 300 --aa", "--mode wire --view left --size 256", "--scene --mode scale",
            "--mode scale --view top --size 256", "--scene --mode section", "--mode section --view right --aa --size 200"]
LINTS = ["", "--no-strict --report-disjoint --profile print", "--no-strict --raw-box --profile visual",
         "--no-strict --profile mechanical --contact-tolerance 0.01"]

def flags(script):
    found = re.search(r"^# flags: (.*)$", script.read_text(encoding="utf-8"), re.M)
    return shlex.split(found[1]) if found else []

def call(binary, script, *options, verb="eval"):
    return subprocess.run([str(binary), verb, *options, *flags(script), str(script)],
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
        out["text"] = without_times(out["text"] or "")
    return out

def without_times(text):
    return re.sub(r'"elapsed_ms":[^,]+', '"elapsed_ms":0', re.sub(r"\[[0-9.]+ms\]", "[ms]", text))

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
        drawings = [pathlib.Path(folder) / f"drawing.{f}" for f in DRAWINGS]
        options = ["--scene", "--fit", "H7"] if scene else ["--callouts"]
        options += [o for path in drawings for o in ("--draw", str(path))]
        p = call(binary, script, "--no-strict", "--json", *options, "--out", ",".join(map(str, paths)))
        paths += drawings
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
    if kind in (".obj", ".dxf", ".svg", ".dae", ".amf", ".x3d", ".wrl", ".usda"):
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
        WRITTEN.extend(kind for kind, data in want[2].items() if data is not None)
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

def first_change(want, got):
    at = next((i for i, (a, b) in enumerate(zip(want, got)) if a != b), min(len(want), len(got)))
    start = max(0, at - 40)
    return f"{want[start:at + 60]!r} != {got[start:at + 60]!r}"

def compare_lint(script, options):
    """What differs in the findings, as text, as JSON and in the JSON of `eval`."""
    out = []
    for verb, form in (("lint", []), ("lint", ["--json"]), ("eval", ["--critique", "--json"])):
        runs = [call(b, script, *form, *shlex.split(options), verb=verb) for b in (ORACLE, OURS)]
        want, got = (f"{p.returncode}\n{without_times(p.stdout)}\n{p.stderr}" for p in runs)
        if want != got:
            out.append(f"{verb} {' '.join(form)} [{options}]: {first_change(want, got)}")
    return out

def files_in(folder):
    """The content of all files; of a picture, its pixels."""
    files = {}
    for path in sorted(pathlib.Path(folder).rglob("*")):
        if path.is_file():
            data = path.read_bytes()
            files[path.relative_to(folder).as_posix()] = read_png(data) if data.startswith(b"\x89PNG") else data
    return files

def commands(binary, script):
    """For each command line of a file: the line, the exit code, both outputs and the new files."""
    out = []
    for line in script.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        command, _, source = line.partition(" < ")
        with tempfile.TemporaryDirectory(prefix="sculta-parity-") as folder:
            for path in script.parent.iterdir():
                if path.is_dir():
                    shutil.copytree(path, pathlib.Path(folder) / path.name)
                elif path.suffix != ".args":
                    shutil.copy(path, folder)
            before = files_in(folder)
            given = before[source] if source else b""
            p = subprocess.run([str(binary), *shlex.split(command)], input=given, capture_output=True, cwd=folder, timeout=300)
            files = {name: data for name, data in files_in(folder).items() if before.get(name) != data}
        out.append((line, p.returncode, *(without_png_sizes(without_times(o.decode("utf-8").replace("\r\n", "\n"))) for o in (p.stdout, p.stderr)), files))
    return out

def without_png_sizes(text):
    text = re.sub(r"(\.png \()\d+( B\))", r"\1\2", text)
    return re.sub(r'("bytes_written":)\d+(,[^{}]*"output_format":"png")', r"\1\2", text)

def compare_commands(script):
    out = []
    for want, got in zip(commands(ORACLE, script), commands(OURS, script)):
        WRITTEN.extend(want[4])
        if want[1:4] != got[1:4]:
            out.append(f"{want[0]}: {want[1]} and {got[1]}, {first_change(want[2] + want[3], got[2] + got[3])}")
        out += [f"{want[0]}: file {name}" for name in sorted(set(want[4]) | set(got[4])) if want[4].get(name) != got[4].get(name)]
    return out

def session(server, script):
    """The exit code of an MCP server, its answers, its messages and the files it writes."""
    with tempfile.TemporaryDirectory(prefix="sculta-parity-") as folder:
        p = subprocess.run(server, input=script.read_bytes(), capture_output=True, cwd=folder, timeout=300)
        files = files_in(folder)
    answers = []
    for line in p.stdout.decode("utf-8").splitlines():
        pictures = []
        def show(found):
            pictures.append(read_png(base64.b64decode(found[1])))
            return f'"data":"picture {len(pictures)}"'
        answers.append((without_times(re.sub(r'"data":"(iVBOR[^"]*)"', show, line)), pictures))
    return p.returncode, answers, p.stderr.decode("utf-8"), files

def compare_session(script):
    want, got = session(ORACLE_MCP, script), session(OURS_MCP, script)
    out = [f"answer {i + 1}: " + (first_change(a[0], b[0]) if a[0] != b[0] else "other pixels")
           for i, (a, b) in enumerate(zip(want[1], got[1])) if a != b]
    if len(want[1]) != len(got[1]):
        out.append(f"{len(want[1])} and {len(got[1])} answers")
    if want[::2] != got[::2]:
        out.append(f"{want[::2]} != {got[::2]}")
    return out + [f"file {name}" for name in sorted(set(want[3]) | set(got[3])) if want[3].get(name) != got[3].get(name)]

def compare(script, text=True, files=True):
    """The differences between our binary and the reference on one script or session."""
    try:
        if script.suffix == ".jsonl":
            return compare_session(script)
        if script.suffix == ".args":
            return compare_commands(script)
        want = run(ORACLE, script, text)
        if want["parts"]:
            BUILT.append(script)
        out = diff(want, run(OURS, script, text))
        if files:
            out += compare_files(script, text)
            out += [d for o in PICTURES for d in compare_preview(script, o, text)]
            out += [d for o in LINTS for d in compare_lint(script, o)]
        return out
    except subprocess.TimeoutExpired:
        return ["timeout"]

def recorded(script):
    """What `--record` writes down."""
    if script.suffix == ".jsonl":
        code, answers, messages, files = session(ORACLE_MCP, script)
        return {"exit": code, "answers": [a for a, _ in answers], "messages": messages, "files": sorted(files)}
    if script.suffix == ".args":
        runs = commands(ORACLE, script)
        return {"exit": max(r[1] for r in runs), "runs": [[*r[:4], sorted(r[4])] for r in runs]}
    out = run(ORACLE, script)
    # These folders are about texts.
    if script.parent.name == "17-messages":
        out["error"] = run(ORACLE, script, True)["error"]
    if script.parent.name == "16-lint":
        out["lint"] = call(ORACLE, script, verb="lint").stdout.splitlines()
    return out

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    text = "--no-text" not in sys.argv
    files = "--no-files" not in sys.argv
    record = "--record" in sys.argv
    base = pathlib.Path(args[0]).resolve() if args else ROOT / "corpus"
    scripts = sorted([*base.rglob("*.sculta"), *base.rglob("*.jsonl"), *base.rglob("*.args")])
    if not scripts:
        sys.exit(f"no scripts in {base}")
    if not record and not OURS.exists():
        sys.exit(f"{OURS.name} not found: run `blood build` first")
    names = [s.relative_to(ROOT / "corpus").with_suffix("") for s in scripts]
    failed = 0
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        if record:
            for name, want in zip(names, pool.map(recorded, scripts)):
                out = ROOT / "corpus" / "expected" / f"{name}.json"
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(json.dumps(want, indent=1, sort_keys=True), encoding="utf-8")
                print(f"recorded {name} exit={want['exit']}")
            return
        for name, problems in zip(names, pool.map(lambda s: compare(s, text, files), scripts)):
            failed += bool(problems)
            print(("FAIL " if problems else "ok   ") + str(name) + ("  " + "; ".join(p[:300] for p in problems[:3]) if problems else ""))
    plain = sum(s.suffix == ".sculta" for s in scripts)
    print(f"\n{len(scripts) - failed}/{len(scripts)} match; {len(BUILT)} of {plain} scripts make a model, {len(WRITTEN)} exported files")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
