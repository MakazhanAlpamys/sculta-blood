#!/usr/bin/env python3
"""Compare our build with the reference on random scripts.

  python scripts/fuzz.py booleans 200        # 200 scripts, seeds 0..199
  python scripts/fuzz.py booleans 50 1000    # seeds 1000..1049
With --text the messages have to match too.
Scripts that differ are kept in the folder that is printed at the end.
"""
import os, pathlib, random, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from parity import ORACLE, OURS, diff, run

TEXT = "--text" in sys.argv

def num(r, lo, hi):
    """Round numbers often make faces touch, which is the hard case."""
    x = r.uniform(lo, hi)
    return round(x * 4) / 4 or 0.25 if r.random() < 0.4 else round(x, r.choice([1, 2, 3, 6]))

def point(r, reach):
    return "(" + ", ".join(str(num(r, -reach, reach)) for _ in range(3)) + ")"

def solid(r, size=1.0):
    a, b, c = (abs(num(r, 0.3 * size, 2 * size)) or size for _ in range(3))
    segs = r.choice([8, 12, 16, 24, 32, 48])
    shape = r.choice([
        f"box({a}, {b}, {c})", f"box({a}, {b}, {c})", f"cyl({a / 2}, {c}, segs={segs})", f"cyl({a / 2}, {c}, segs={segs})",
        f"sphere({a / 2}, segs={segs})", f"cone({a / 2}, {b / 4}, {c}, segs={segs})", f"torus({a}, {a / 4}, segs={segs})",
        f"prism({a / 2}, {c}, {r.randint(3, 8)})"])
    if r.random() < 0.3:
        turn = [r.choice([0, 0, 90, 45, 30, round(r.uniform(-180, 180), 2)]) for _ in range(3)]
        shape += f" | rot({turn[0]}, {turn[1]}, {turn[2]})"
    if r.random() < 0.6:
        shape += f" | move{point(r, size)}"
    return f"({shape})"

def booleans(r):
    big = r.choice([1.0, 1.0, 1.0, 2.0, 0.05, 40.0])
    text = "a = " + solid(r, big)
    for _ in range(r.randint(1, 5)):
        op = r.choice(["add", "add", "cut", "cut", "cut", "cut", "intersect"])
        tool = solid(r, big * r.choice([1, 1, 0.5, 0.25]))
        at = ""
        if r.random() < 0.25:
            at = ", at=[" + ", ".join(point(r, big) for _ in range(r.randint(1, 5))) + "]"
        text += f"\n  | {op}({tool}{at})"
    return text + "\n"

FACES = ["top", "bottom", "front", "back", "left", "right", "sides", "all", "max_z", "min_x", "tag:side", "tag:top", "z>0", "x<0.2", "slope(0, 45)", "none"]

def start(r, size):
    """A solid, or the result of one or two booleans."""
    text = "a = " + solid(r, size)
    for _ in range(r.choice([0, 0, 1, 2])):
        text += f"\n  | {r.choice(['add', 'cut', 'cut'])}({solid(r, size * r.choice([1, 0.5]))})"
    return text

def reshape(r):
    """Operations that move or split the faces of one solid."""
    size = r.choice([1.0, 1.0, 2.0, 0.05, 40.0])
    text = start(r, size)
    for _ in range(r.randint(1, 2)):
        step = abs(num(r, 0.02 * size, 0.6 * size)) * r.choice([1, 1, 0.2])
        text += "\n  | " + r.choice([
            f'extrude("{r.choice(FACES)}", {step})', f'extrude("{r.choice(FACES)}", {-step})',
            f'inset("{r.choice(FACES)}", {step})', f'inset("{r.choice(FACES)}", {step * 0.3}, {r.choice([1, -1]) * step})',
            f"subsurf({r.randint(0, 2)})", f"subsurf({r.randint(1, 2)}, crease={r.choice(['true', 'false', '30', '80'])})"])
    return text + "\n"

def check(script):
    """The exit code of the reference, and what our result has different."""
    want = run(ORACLE, script, TEXT)
    return want["exit"], diff(want, run(OURS, script, TEXT))

KINDS = {"booleans": booleans, "reshape": reshape}

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    kind = KINDS[args[0]]
    count = int(args[1]) if len(args) > 1 else 100
    first = int(args[2]) if len(args) > 2 else 0
    folder = pathlib.Path(tempfile.mkdtemp(prefix="sculta-fuzz-"))
    scripts = []
    for seed in range(first, first + count):
        path = folder / f"{args[0]}{seed}.sculta"
        path.write_text(kind(random.Random(seed)), encoding="utf-8")
        scripts.append(path)
    failed = solids = 0
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        for path, (code, problems) in zip(scripts, pool.map(check, scripts)):
            solids += code == 0
            if problems:
                failed += 1
                print(f"FAIL {path.stem}  " + "; ".join(problems[:3])[:240])
            else:
                path.unlink()
    print(f"\n{count - failed}/{count} match, {solids} scripts run without an error" + (f"; the others are in {folder}" if failed else ""))
    if not failed:
        folder.rmdir()
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
