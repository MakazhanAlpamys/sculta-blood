#!/usr/bin/env python3
"""Compare our build with the reference on random scripts.

  python scripts/fuzz.py booleans 200        # 200 scripts, seeds 0..199
  python scripts/fuzz.py booleans 50 1000    # seeds 1000..1049
With --text the messages have to match too, and with --exact numbers may differ by rounding only.
With --files, and always for the kind `exports`, the exported files are compared as well. With
--pictures, three previews with random options are compared. With --lint, and always for the kind
`assembly`, the findings of `lint` and the JSON of `eval` have to be equal character by character.
With --resize the parts of a script are made much larger or smaller and then changed again.
With --bits they are made 1e11 times as large at the end, so that the files, which have 32-bit
numbers or six decimals, show every bit of the coordinates.
The kind `mistakes` damages scripts to compare messages, and `sessions` sends random calls to both
MCP servers, and `edits` sends them one script many times with small changes. `conversions` runs random `convert` and
`inspect` commands on random models. The kind `models` writes files with `models.py` and loads them.
Scripts that differ are kept in the folder that is printed at the end.
"""
import json, math, os, pathlib, random, re, shutil, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
import models as model_files
import parity
from parity import ORACLE, OURS, compare_commands, compare_files, compare_lint, compare_preview, compare_session, diff, run

if "--exact" in sys.argv:
    parity.TOL = 1e-13

# Where the kind `models` puts its files.
MODELS = pathlib.Path(tempfile.gettempdir()) / f"sculta-models-{os.getpid()}"

TEXT = "--text" in sys.argv or "mistakes" in sys.argv
BITS = "--bits" in sys.argv
FILES = BITS or "--files" in sys.argv or "exports" in sys.argv
PICTURES = "--pictures" in sys.argv
LINT = "--lint" in sys.argv or "assembly" in sys.argv
RESIZE = "--resize" in sys.argv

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

def rounds(r):
    """Solids whose round surfaces often meet in circles, ellipses and other exact curves."""
    k = r.choice([1.0, 1.0, 1.0, 0.02, 40.0])
    a, h = r.choice([1, 0.5, round(r.uniform(0.3, 1.5), 3)]), r.choice([1, 2, round(r.uniform(0.3, 3), 3)])
    segs = lambda: r.choice(["", "", ", segs=16", ", segs=24", ", segs=33", ", segs=12"])
    size = lambda: r.choice([a, a, a / 2, a * 0.8, a * 1.25, round(r.uniform(0.2, 1.2), 3)]) * k
    def shape():
        x, y = size(), size()
        return r.choice([
            f"cyl({x}, {h * k}{segs()})", f"cyl({x}, {h * k}{segs()})", f"cyl({x}, {3 * h * k}{segs()})", f"sphere({x}{segs()})", f"cone({x}, {y}, {h * k}{segs()})", f"cone({x}, 0, {h * k}{segs()})",
            f"torus({max(x, y)}, {min(x, y) * r.choice([0.25, 0.4])}{segs()})", f"tube({max(x, y) * 1.1}, {min(x, y)}, {h * k})", f"box({x}, {2 * y}, {h * k})", f"box({4 * k}, {4 * k}, {h * k})"])
    def placed():
        turn = r.choice([""] * 4 + [" | rot(90, 0, 0)", " | rot(0, 90, 0)", " | rot(180, 0, 0)", " | rot(60, 0, 0)", " | rot(0, 45, 0)", f" | rot({r.randint(-90, 90)}, {r.randint(-90, 90)}, 0)"])
        step = r.choice([0, 0, h / 2, h / 4, -h / 2, a, 0.1, round(r.uniform(-1, 1), 3)]) * k
        move = r.choice(["", "", f" | move(0, 0, {step})", f" | move(0, 0, {step})", f" | move({step}, 0, 0)", f" | move({step}, {r.choice([0, step, 0.3 * k])}, {r.choice([0, step])})"])
        return "(" + shape() + turn + move + ")"
    lines = [f'units("{r.choice(["mm", "cm", "m", "in", "ft", "um"])}")'] if r.random() < 0.3 else []
    for name in "abcd"[:r.choice([1, 1, 1, 2, 2, 4])]:
        text = f"{name} = {placed()}"
        for _ in range(r.choice([0, 1, 1, 2, 2, 3])):
            text += "\n  | " + r.choice([f"{r.choice(['add', 'cut', 'cut', 'intersect'])}({placed()})"] * 8 + [
                f'bevel("{r.choice(["top_rim", "bottom_rim", "vertical", "sharp"])}", {0.05 * k}, {r.choice([1, 2, 4])})', f"shell({0.05 * k})", "mirror(\"x\")", "scale(2)", "scale(1, 1, 2)", "scale(1.5, 1, 1)",
                f'extrude("top", {0.2 * k})', f"rot({r.randint(0, 90)}, 20, 0)", 'imprint(text("o", 0.3))', f"add(sphere({0.1 * k}) | move({9 * k}, 0, 0))"])
        if r.random() < 0.3:
            text += look(r)
        lines.append(text)
    return "\n".join(lines) + "\n"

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

def outline(r, size):
    """A star-shaped outline with corners in random places."""
    n = r.randint(3, 9)
    turns = sorted(r.uniform(0, 2 * math.pi) for _ in range(n)) if r.random() < 0.5 else [2 * math.pi * i / n for i in range(n)]
    pts = [(round(k * math.cos(a), 3), round(k * math.sin(a), 3)) for a in turns for k in [size * r.uniform(0.5, 1.2)]]
    return "[" + ", ".join(f"({x}, {y})" for x, y in pts) + "]"

def hollow(r):
    """Shells of prisms, of prisms with holes, and of other solids."""
    size = r.choice([1.0, 1.0, 2.0, 0.05, 40.0])
    height = abs(num(r, 0.3 * size, 2 * size)) or size
    text = "a = " + r.choice([
        f"extrude2d({outline(r, size)}, 0, {height})", f"extrude2d({outline(r, size)}, 0, {height})",
        f"box({num(r, size, 2 * size)}, {num(r, size, 2 * size)}, {height})", f"cyl({size}, {height}, segs={r.choice([8, 16, 24, 48])})",
        f"cone({size}, {size * r.uniform(0.3, 1.5):.3f}, {height}, segs={r.choice([8, 16, 32])})", solid(r, size), solid(r, size),
        f"revolve([(0, 0), ({size * r.uniform(0.3, 1):.3f}, 0), ({size * r.uniform(0.3, 1):.3f}, {height}), (0, {height})], segs={r.choice([8, 16, 32])})"])
    if r.random() < 0.2:
        rings = r.randint(6, 40)
        text = (f"a = revolve([(0, 0)] + [({size} * (1 + {r.uniform(0.05, 0.3):.3f} * sin(i * {r.randint(5, 40)})), {height} * i / {rings}) "
                f"for i in range({rings + 1})] + [(0, {height})], segs={r.choice([16, 32])})")
    for _ in range(r.choice([0, 0, 1, 2])):
        text += "\n  | " + r.choice([
            f"cut(cyl({abs(num(r, 0.05 * size, 0.4 * size))}, {5 * size}) | move({num(r, -size, size)}, {num(r, -size, size)}, 0))",
            f"cut({solid(r, size * 0.5)})", f"add({solid(r, size * 0.7)})", f"cut(box({size}, {size}, {5 * size}) | move({size}, {size}, 0))"])
    step = abs(num(r, 0.02 * size, 0.3 * size)) * r.choice([1, 0.3, 0.3])
    text += "\n  | " + r.choice([
        f"shell({step})", f"shell({step})", f"shell(t={step}, open_top=false)", f"shell({step}, false)",
        f"solidify({r.choice([step, -step])}, offset={r.choice([-1, 0, 1, 0.5])}, open_top={r.choice(['true', 'false'])})"])
    return text + "\n"

EDGES = ["all", "vertical", "horizontal", "top_rim", "bottom_rim", "outer_rim", "sharp", "sharp:60", "seam", "between(top, sides)",
         "between:bottom,sides", "on(top)", "on:tag:bool:tool", "boundary"]

def bevel(r):
    """Bevels of prisms, of boolean results and of other solids."""
    text = hollow(r).split("\n  | shell")[0].split("\n  | solidify")[0]
    size = max(0.01, 0.3 * r.choice([1, 1, 0.3, 0.1]))
    if "40" in text: size *= 40
    if "0.05" in text: size *= 0.05
    for _ in range(r.choice([1, 1, 2])):
        text += f'\n  | bevel("{r.choice(EDGES)}", {abs(num(r, 0.05 * size, size)) or size}'
        if r.random() < 0.7: text += f", segs={r.choice([1, 2, 3, 4, 6, 8, 12])}"
        text += ")"
    return text + "\n"

def profiles(r):
    """Bevels with other shapes than a circle, on parts with several materials and with places on a picture."""
    text, size = hollow(r).split("\n  | shell")[0].split("\n  | solidify")[0], 1
    if r.random() < 0.4:
        text = "a = " + r.choice(["box(2, 3, 1)", "box(2, 2, 2)", "cyl(1, 2, segs=6)", "cyl(1, 1, segs=12)", "cone(1, 0.4, 1, segs=5)", "cone(1, 0, 1, segs=4)", "icosphere(1)", "box(1, 1, 1) | rot(20, 30, 40)", "wedge(2, 1, 1)",
                                  "extrude2d([(0, 0), (3, 0), (3, 1), (1, 1), (1, 3), (0, 3)], 0, 1)", "box(2, 2, 1) | cut(box(1, 1, 3) | move(1, 1, 0))", "box(3, 3, 1) | add(box(1, 1, 2) | move(0, 0, 0.5))", "gear(teeth=8, module=0.5, h=1)"])
    if "40" in text: size *= 40
    if "0.05" in text: size *= 0.05
    if r.random() < 0.3:
        text += r.choice([" | mat(\"m\", color=(1, 0, 0), faces=\"top\")", " | uv()", " | box_uv()", " | mat(\"m\", color=(1, 0, 0), faces=\"sides\") | uv()", " | vcolor((1, 0, 0), faces=\"top\")", " | uv(fn=(p, n) -> (p[0], p[1]))"])
    for _ in range(r.choice([1, 1, 1, 2])):
        edges = r.choice(EDGES + ["sharp", "sharp", "all", "between(top, sides)", "between(sides, sides)", "sharp:50", "on(top)"])
        text += f"\n  | bevel(\"{edges}\", {round(size * r.choice([0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 1]) * r.uniform(0.5, 1), 4)}, segs={r.choice([1, 2, 3, 4, 5, 6, 8, 12, 40])}, shape={r.choice([0.25, 0.3, 0.1, 0.7, 0.9, 0.499, round(r.uniform(0.01, 0.99), 3)])})"
    return text + "\n"

def path(r, size, n):
    p, out = [0.0, 0.0, 0.0], []
    for _ in range(n):
        out.append("(" + ", ".join(str(round(x, 3)) for x in p) + ")")
        p = [x + num(r, -size, size) for x in p]
    if r.random() < 0.1: out.append(out[0])
    return "[" + ", ".join(out) + "]"

def forms(r):
    """Tubes, sweeps, lofts, sheets, gears, threads and letters, sometimes cut or bevelled."""
    size = r.choice([1.0, 1.0, 2.0, 0.05, 40.0])
    small = round(size * r.uniform(0.02, 0.3), 4)
    segs = r.choice([5, 8, 12, 16, 24, 32])
    ends = r.choice(["", "", f", scale_end={r.choice([0, 0.3, 1.5])}", f", scales=[{', '.join(str(round(r.uniform(0.2, 1.5), 2)) for _ in range(r.randint(1, 5)))}]"])
    ends += r.choice(["", "", ', cap="round"', ', cap="round_tip"', ", closed=true"])
    turn = r.choice(["", "", f", twist={r.choice([90, -45, 200])}", ", up=(0, 0, 1)", ', up="x"'])
    def ring(k):
        return "[" + ", ".join(f"({round(size * k * r.uniform(0.7, 1.2) * math.cos(a), 3)}, {round(size * k * r.uniform(0.7, 1.2) * math.sin(a), 3)})"
                               for n in [r.choice([4, 4, 4, 5, 6, 9])] for i in range(n) for a in [2 * math.pi * i / n]) + "]"
    def levels():
        z, out = 0, []
        for _ in range(r.randint(2, 5)):
            out.append(f"({round(z, 3)}, {ring(r.uniform(0.4, 1.2))})")
            z += size * r.uniform(0.1, 1)
        return "[" + ", ".join(out) + "]"
    def grid():
        rows, cols = r.randint(2, 5), r.randint(2, 6)
        return "[" + ", ".join("[" + ", ".join(f"({c * size}, {w * size}, {num(r, -0.4 * size, 0.4 * size)})" for c in range(cols)) + "]" for w in range(rows)) + "]"
    text = "a = " + r.choice([
        f"tube({path(r, size, r.randint(2, 6))}, {small}, segs={segs}{ends})", f"tube({path(r, size, r.randint(2, 6))}, {small}, segs={segs})",
        f"arc_tube((0, 0, 0), {size}, {r.choice([size, size, size * 1.5])}, {r.choice([-90, 0, 30])}, {r.choice([90, 180, 300])}, {small}, segs={segs})",
        f"sweep({outline(r, small)}, {path(r, size, r.randint(2, 6))}{ends}{turn})", f"sweep({outline(r, small)}, {path(r, size, r.randint(2, 6))}{turn})",
        f"loft({levels()}{r.choice(['', f', t={small}', ', interp=' + chr(34) + 'pchip' + chr(34), ', interp=' + chr(34) + 'spline' + chr(34) + ', steps=4', ', align=false', ', segs=16', ', exact=true'])})",
        f"loft({levels()})", f"sheet({grid()}, {small}{r.choice(['', ', closed=true'])})", f"sheet({grid()}, open=true)",
        f"gear({r.randint(3, 40)}, m={size}, h={round(size * r.uniform(0.5, 4), 2)}{r.choice(['', f', bore={size}'])}{r.choice(['', f', helix={r.choice([15, -30])}'])}{r.choice(['', ', pa=14.5', ', pa=30'])})",
        f"thread({size}, {round(size * r.uniform(1.05, 1.4), 3)}, {small}, {round(r.uniform(0.2, 8), 2)}{r.choice(['', ', segs=48'])})",
        f"thread(major={size}, pitch={small}, length={size})",
        f"gear({r.randint(6, 60)}, m={size}, h={size}, internal=true{r.choice(['', f', rim={small}'])}{r.choice(['', ', pa=14.5', ', pa=30'])})",
        f"bevel_gear({r.randint(5, 50)}, m={size}, cone={r.choice([15, 45, 70])}{r.choice(['', f', fw={size}'])}{r.choice(['', f', bore={size}'])})",
        f"worm({small}, starts={r.randint(1, 4)}, length={size}{r.choice(['', f', r={size}'])})",
        "heightfield([" + ", ".join("[" + ", ".join(str(num(r, -1, 2) * size) for _ in range(5)) + "]" for _ in range(r.randint(2, 5))) + f"], cell={size}{r.choice(['', f', base={-size}', ', z_scale=0.5'])})",
        f'text3d("{"".join(r.choice("ABCXYZabc019 .!%$@&é#") for _ in range(r.randint(1, 8)))}", height={size}, depth={small})'])
    if r.random() < 0.4: text += f"\n  | {r.choice(['cut', 'cut', 'add'])}({solid(r, size)})"
    if r.random() < 0.2: text += f'\n  | bevel("{r.choice(EDGES)}", {small * 0.3})'
    return text + "\n"

def sketch(r, size, depth=2):
    """An outline or a region: a basic shape, changed and combined with others."""
    a, b = (abs(num(r, 0.2, 2)) * size for _ in range(2))
    at = r.choice(["", "", f", at=({num(r, -1.5, 1.5) * size:.5g}, {num(r, -1.5, 1.5) * size:.5g})"])
    segs = r.choice(["", "", f", segs={r.choice([1, 3, 5, 8, 16, 40 if depth == 2 else 4])}"])
    text = r.choice([
        f"rect2d({a:.5g}, {b:.5g}{at})", f"rect2d({a:.5g}, {b:.5g}{at}, r={size * r.choice([0.1, 0.25, 2]):.5g}{segs})", f"rrect({a:.5g}{at})",
        f"circle2d({a:.5g}{at}{segs})", f"ellipse2d({a:.5g}, {b:.5g}{at}{segs})", f"slot2d({a + b:.5g}, {b:.5g}{at}{segs})",
        f"superellipse({a:.5g}, {b:.5g}, {r.choice([0.5, 1, 2.5, 4, 40])}{at}{segs})", f"lens({a:.5g}, {b:.5g}{at}{segs})",
        f"regpoly2d({r.randint(3, 9)}, {a:.5g}{at}{r.choice(['', ', rot=15', ', rot=90'])})", outline(r, size),
        "[" + ", ".join(f"({num(r, -2, 2) * size:.5g}, {num(r, -2, 2) * size:.5g})" for _ in range(r.randint(3, 9))) + "]"])
    segs = r.choice(["", ", segs=1", ", segs=3"])
    for _ in range(r.choice([0, 0, 1, 1, 2]) if depth else 0):
        d = size * r.choice([0.05, 0.1, 0.25, 0.5, round(r.uniform(0, 1), 3)])
        text += " | " + r.choice([
            f"fillet2d({d:.5g}{segs})", f"chamfer2d({d:.5g})", f"offset2d({r.choice([d, -d]):.5g})", f'offset2d({r.choice([d, -d]):.5g}, join="round"{segs})',
            f"union2d({sketch(r, size, depth - 1)})", f"cut2d({sketch(r, size, depth - 1)})", f"cut2d({sketch(r, size, depth - 1)})", f"intersect2d({sketch(r, size, depth - 1)})"])
    return text

def sketches(r):
    """Outlines that are rounded, moved outwards or inwards and combined, then extruded."""
    size = r.choice([1.0, 1.0, 2.5, 0.05, 40.0, 1000.0])
    text = f"p = {sketch(r, size)}\n"
    if r.random() < 0.15:
        text = "p = fillet2d([" + ", ".join(f"({num(r, -2, 2) * size:.5g}, {num(r, -2, 2) * size:.5g}{r.choice(['', f', {abs(num(r, 0, 1)) * size:.5g}'])})" for _ in range(r.randint(2, 8)))
        text += f"]{r.choice(['', ', r=' + str(size / 4)])}{r.choice(['', ', segs=7'])}{r.choice(['', '', ', closed=false'])})\n"
    text = r.choice(["", "", "", f"chord_tol({size / 50})\n"]) + text
    plane = r.choice(["", "", ', plane="xz"', ', plane="yz"'])
    holes = r.choice(["", "", "", f", holes=[{sketch(r, size / 4, 0)}]"])
    text += r.choice([f"a = p | extrude2d({r.choice([0, -1]) * size}, {size}{plane}{holes}{r.choice(['', ', rot=(10, 20, 30)', ', at=(1, 2, 3)'])})", f"a = extrude2d(p, 0, {size}{plane}{holes})",
                      f"a = p | extrude2d(0, {size}{plane})", f"a = p | extrude2d(d1={size})"])
    if r.random() < 0.2: text += f"\n  | cut({solid(r, size)})"
    if r.random() < 0.15: text += f'\n  | bevel("{r.choice(EDGES)}", {size * 0.02})'
    if r.random() < 0.1: text += f"\nb = revolve([(x + {3 * size}, y) for x, y in p], segs=8)"
    return text + "\n"

def curves(r):
    """Smooth lines and surfaces, hulls, noise and scattered points."""
    size = r.choice([1.0, 1.0, 2.5, 0.05, 40.0])
    def points(n, flat=False):
        return "[" + ", ".join("(" + ", ".join(f"{num(r, -1.5, 1.5) * size:.5g}" for _ in range(2 if flat else 3)) + ")" for _ in range(n)) + "]"
    def line(flat=False):
        n = r.choice([1, 2, 3, 4, 4, 5, 6, 8])
        segs = r.choice(["", "", f", segs={r.choice([1, 3, 8, 16, 40, 200])}"])
        return r.choice([f"bezier({points(n, flat)}{segs})", f"nurbs({points(n, flat)}{r.choice(['', ', degree=2', ', degree=5', ', degree=1'])}{segs})",
                         f"nurbs({points(n, flat)}, weights=[{', '.join(str(r.choice([1, 0.5, 2, 5, 0])) for _ in range(n))}]{segs})",
                         f"spline({points(n, flat)}{segs}{r.choice(['', '', ', closed=true'])})"])
    def grid():
        rows, cols = r.choice([1, 2, 3, 3, 4, 5]), r.choice([2, 3, 4, 5])
        text = "[" + ", ".join("[" + ", ".join(f"({c * size}, {w * size}, {num(r, -0.5, 0.5) * size:.4g})" for c in range(cols)) + "]" for w in range(rows)) + "]"
        if r.random() < 0.3: text += ", weights=[" + ", ".join("[" + ", ".join(str(r.choice([1, 1, 2, 0.5])) for _ in range(cols)) + "]" for _ in range(rows)) + "]"
        return text + r.choice(["", "", ", degree_u=1", ", degree_v=1", ", degree_u=3, degree_v=3"]) + r.choice(["", ", wrap_u=true"]) + f", tol={size * r.choice([0.01, 0.05, 0.2])}, t={size * r.choice([0.05, 0.2, -0.1])}"
    w = size * r.choice([0.05, 0.1])
    text = "a = " + r.choice([
        f"tube({line()}, {w}, segs=8)", f"sweep({outline(r, w)}, {line()})", f"extrude2d({line(True)}, 0, {size})", f"{line(True)} | offset2d({w}) | extrude2d(0, {size})",
        f"nurbs_surface({grid()})", f"nurbs_surface({grid()})", f"hull({points(r.choice([3, 4, 5, 8, 20]))})",
        f"hull({solid(r, size)}, {solid(r, size)})", f"[{solid(r, size)}, {solid(r, size)}, ({size * 2}, 0, 0)] | hull()", f"{solid(r, size)} | hull()",
        f"merge({solid(r, size)}, [{solid(r, size)}])", f"[{solid(r, size)}, {solid(r, size)}] | merge()", f"{solid(r, size)} | merge() | move({size}, 0, 0)",
        f"sheet([[(x * {size}, y * {size}, noise(x * 0.4, y * 0.4, seed={r.randint(-2, 9)}) * {size}) for x in range(5)] for y in range(4)], {w})",
        f"[box({w}, at=p) for p in scatter({solid(r, size)}, {r.randint(1, 5)}, seed={r.randint(0, 99)}{r.choice(['', ', faces=' + chr(34) + r.choice(['top', 'sides', 'all', 'hole']) + chr(34)])})] | merge()"]) + "\n"
    if r.random() < 0.3: text = text[:-1] + f" | {r.choice(['cut', 'add'])}({solid(r, size)})\n"
    if r.random() < 0.15: text = text[:-1] + f" | subsurf(1)\n"
    if r.random() < 0.5:
        text += f"b = {solid(r, size)} | move({num(r, -4, 4) * size:.5g}, {num(r, -4, 4) * size:.5g}, 0)\n"
        more = r.choice(["", "", f", steps={r.randint(1, 9)}", f", tol={r.choice([1, 0.1, 0])}"])
        text += r.choice([f"swing_clear(a, b{r.choice(['', ', axis=x', ', origin=(1, 0, 0)', ', deg=-200'])}{more})\n", f"slide_clear(b, a, dir={r.choice(['x', '(1, 1, 0)', 'top'])}, dist={num(r, -3, 3) * size:.5g}{more})\n",
                          f"d = if_far(slide_clear(moving=a, obstacle=b, dist={size}))\n", f"x = section_area(a, {num(r, -1, 1) * size:.4g})\nc = box(x + 0.01)\n", f"x = sum(section_loops(a, [0, {w}, {size / 2}]))\nc = box(x + 1)\n",
                          f"c = box({size} if connected(){r.choice(['', ' and grounded(a)', ' or connected(b)'])} else {size * 2}, at=({9 * size}, 0, 0))\n", f"assert connected(tol={r.choice([w, 0.001])})\n", f"assert grounded(a, z={-size / 2}, tol={w})\n"])
    return text

def warps(r):
    """Solids that are bent, twisted, leaned, roughened or laid onto others."""
    size = r.choice([1.0, 1.0, 2.5, 0.05, 40.0])
    axis = r.choice(["", ", axis=x", ", axis=y", ", axis=z", ', axis="X"'])
    cuts = r.choice(["", "", f", subdivs={r.choice([1, 2, 5, 30])}"])
    corners = [(x + num(r, -0.4, 0.4), y + num(r, -0.4, 0.4), z + num(r, -0.4, 0.4)) for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)]
    detail = r.choice([f"box({size}, {size * 0.5}, {size * 0.1})", f"rect2d({size}, {size * 0.6}) | cut2d(circle2d({size * 0.2}, segs=8)) | extrude2d(0, {size * 0.1})",
                       f'text3d("AB", height={size * 0.5}, depth={size * 0.1})', solid(r, size * 0.4)])
    text = f"b = {start(r, size)[4:]}\n"
    warp = r.choice([
        f'deform("bend", angle={r.choice([10, 45, 90, -120, 300])}{axis}{cuts})', f'deform("twist"{axis}, angle={r.choice([5, 60, -200])}{cuts})', f'deform("taper"{axis}, factor={r.choice([0.5, -0.5, -2, 9])}{cuts})',
        f'deform("shear"{axis}, {r.choice(["factor=0.3", "angle=20", "factor=-1"])}{r.choice(["", ", dir=y", ", dir=-x", ", dir=z"])}{cuts})',
        f'deform("curve", path={path(r, size * 2, r.randint(1, 6))}{axis}{cuts})', f'deform("curve", bezier({path(r, size * 2, 4)}, segs=12))',
        f'deform("lattice", corners=[{", ".join(f"({x * size:.5g}, {y * size:.5g}, {z * size:.5g})" for x, y, z in corners)}])',
        f'deform("noise", {size * r.choice([0.02, 0.1, -0.3])}, scale={r.choice([0.5, 1, 4]) / size:.4g}{r.choice(["", ", octaves=1", ", octaves=13"])}, seed={r.randint(0, 9)})',
        f"offset({size * r.choice([0.05, -0.02, 0.3])})"])
    way = r.choice(['', ', dir="top"', ', dir="front"', ', dir=(1, 0.2, 0.4)', ', "wrap"', ', mode="wrap", axis=x', f', mode="wrap", span={r.choice([90, 300])}', ', mode="radial"', ', mode="radial", dir=x, angle=30'])
    lay = f"map_surface(b{way}{r.choice(['', f', offset={-size * 0.02}'])}{r.choice(['', ', anchor=' + chr(34) + 'center' + chr(34), ', anchor=' + chr(34) + 'top' + chr(34)])}{r.choice(['', '', ', subdivs=1'])})"
    text += r.choice([f"a = b | {warp}\n", f"a = b | {warp}\n", f"a = {detail} | {lay}\n", f"a = ({detail}) | {lay}\n", f"a = b | add({detail} | {lay})\n",
                      f"a = conform({outline(r, size * 0.5)}, b, t={size * 0.1}{r.choice(['', ', dir=(0.1, 1, 0)', ', dir=(-1, 0, 0)'])}{r.choice(['', f', offset={size * 0.05}'])})\n"])
    if r.random() < 0.3: text = text[:-1] + f" | {r.choice(['cut', 'add', 'intersect'])}({solid(r, size)})\n"
    if r.random() < 0.1: text = text[:-1] + " | subsurf(1)\n"
    return text

def facets(r, size):
    """Folded plates and closed solids from points and faces, now and then with a mistake."""
    if r.random() < 0.4:
        n = r.randint(3, 7)
        points = [(round(size * math.cos(6.2832 * i / n), 4), round(size * math.sin(6.2832 * i / n), 4), num(r, -0.1, 0.1) * size) for i in range(n)] + [(0, 0, num(r, 0.3, 2) * size), (0, 0, -num(r, 0.3, 2) * size)]
        faces = [(i, (i + 1) % n, n) for i in range(n)] + [((i + 1) % n, i, n + 1) for i in range(n)]
        wall = ""
    else:
        cols, rows = r.randint(1, 3), r.randint(1, 3)
        points = [(x * size, y * size, num(r, -0.5, 0.5) * size) for y in range(rows + 1) for x in range(cols + 1)]
        faces = []
        for y in range(rows):
            for x in range(cols):
                a = y * (cols + 1) + x
                quad = (a, a + 1, a + cols + 2, a + cols + 1)
                faces += [quad] if r.random() < 0.6 else [quad[:3], (quad[0], quad[2], quad[3])]
        wall = f", t={size * r.choice([0.02, 0.1, 0.3])}{r.choice(['', ', offset=1', ', offset=-0.5'])}"
    if r.random() < 0.15: faces[r.randrange(len(faces))] = tuple(r.randrange(len(points) + 1) for _ in range(r.randint(2, 5)))
    if r.random() < 0.15: faces[0] = faces[0][::-1]
    if r.random() < 0.2: wall += ", tags=[" + ", ".join(r.choice(['"a"', '"b"', '""', '"outer"']) for _ in faces) + "]"
    if r.random() < 0.05: wall = r.choice(["", ", t=0", ", t=1, offset=[2]"])
    text = ", ".join("(" + ", ".join(map(str, f)) + ")" for f in faces)
    return f"facets([{', '.join(map(str, points))}], [{text}]{wall})"

def remakes(r):
    """Solids that are repaired, or have fewer triangles or new ones."""
    size = r.choice([1.0, 1.0, 2.5, 0.05, 40.0])
    if r.random() < 0.4:
        def grid(turn):
            return "[" + ", ".join("[" + ", ".join(f"({(c if turn < 2 else 2) * size}, {(w if turn != 1 else -c * 0.5) * size}, {(num(r, -0.1, 0.1) if turn == 0 else c * 0.5) * size})" for c in range(3)) + "]" for w in range(r.choice([2, 3])))  + "]"
        plane = r.choice(["(1, 0, 0)", "(0, 0, 1)", "(1, 1, 0.3)"])
        parts = [solid(r, size), solid(r, size), f"({solid(r, size)} | bisect({plane}, {num(r, -0.5, 0.5) * size:.4g}))", f"sheet({grid(0)}, open=true)", f"sheet({grid(1)}, open=true)", f"sheet({grid(2)}, open=true)", facets(r, size)]
        one = r.choice(parts)
        some = r.choice([[one], [one, one], [one, r.choice(parts)], r.sample(parts, 3), [one, f"({one} | mirror({r.choice('xyz')}, union=false))"], [one, f"({one} | move({size}, 0, 0))"], [one, f"({one} | move({size * 1e-7}, 0, 0))"]])
        fix = r.choice(["", "", "", f"{size * r.choice([1e-3, 0.05, 0.3, 1])}", "fill_holes=false", "fix_winding=false", f"tol={size * 0.01}, fill_holes=true"])
        text = r.choice([f"a = merge([{', '.join(some)}]) | repair({fix})\n", f"a = {one}\n", f"a = {one} | repair({fix})\n"])
        if r.random() < 0.2: text = text[:-1] + f" | {r.choice(['cut', 'add', 'intersect'])}({solid(r, size)})\n"
        return text
    base = r.choice([start(r, size), start(r, size) + " | subsurf(1)", f"a = sphere({size}, segs={r.randint(8, 24)}, rings={r.randint(6, 16)})", f"a = torus({size}, {size * num(r, 0.1, 0.4)}, segs={r.randint(8, 30)})",
                     f"a = {solid(r, size)} | {r.choice(['add', 'cut'])}({solid(r, size * 0.6)})", f"a = {solid(r, size)} | subsurf(2)", f"a = box({size}) | deform({chr(34)}noise{chr(34)}, {size * 0.1}, scale={2 / size}, subdivs=2)"])
    if r.random() < 0.2: base += f' | mat("m", (1, 0, 0), faces="{r.choice(["top", "sides", "+x"])}")'
    if r.random() < 0.15: base = f"b = {base[4:]}\na = merge([b, {solid(r, size)} | move{point(r, size)}])"
    fewer = r.choice(["decimate()", f"decimate({r.choice([0.05, 0.1, 0.3, 0.5, 0.75, 0.9, 1])})", f"lod(ratio={num(r, 0.05, 1)})", f"decimate(faces={r.randint(2, 200)})", f"lod(target_faces={r.randint(4, 60)})"])
    if r.random() < 0.6:
        # Small sides take long, so they are rare.
        side = r.choice(["", "", "", f"{size * r.choice([0.05, 0.1, 0.2, 0.2, 0.7, 3])}"])
        blend = r.choice(["smooth_add", "sadd", "smooth_cut", "scut", "smooth_intersect", "sintersect"])
        other = r.choice([solid(r, size), solid(r, size), solid(r, size * 0.5) + " | mat(" + chr(34) + "n" + chr(34) + ", (0, 1, 0))", f"[{solid(r, size)}, {solid(r, size * 0.5)}]"])
        fewer = r.choice([f"remesh({side})", f"{blend}({other}, {r.choice(['', 'r='])}{size * r.choice([0, 0.02, 0.1, 0.1, 0.3, 1])}{side and ', voxel_size=' + side}{r.choice(['', '', f', at={point(r, size)}'])})"])
    text = f"{base} | {fewer}\n"
    if r.random() < 0.2: text = text[:-1] + f" | {r.choice(['cut', 'add', 'intersect'])}({solid(r, size)})\n"
    return text

def drawings(r):
    """Lines and letters drawn on faces, and bars along faces."""
    size = r.choice([1.0, 1.0, 2.5, 0.05, 40.0])
    base = r.choice([start(r, size), start(r, size), f"a = {solid(r, size)}", f"a = {facets(r, size)}"])
    where = r.choice(["", "", ", faces=" + r.choice(["top", "bottom", "front", "sides", '"all"', "right", '"+z"', '"side"'])])
    def flat(n, reach=0.8):
        return "[" + ", ".join(f"({num(r, -reach, reach) * size:.5g}, {num(r, -reach, reach) * size:.5g})" for _ in range(n)) + "]"
    if r.random() < 0.6:
        z = num(r, -0.5, 1) * size
        line = r.choice([flat(2, 1.2), flat(2, 1.2), flat(3), flat(5), outline(r, size * 0.4), f"[{flat(2)}, {flat(2)}]", f"[{outline(r, size * 0.3)}, {flat(3)}]", f'text3d("{r.choice(["AB", "O", "8", "X1"])}", height={size * 0.5:.4g}, depth={size * 0.1:.4g})',
                         f"[({num(r, -1, 1) * size}, {num(r, -1, 1) * size}, {z}), ({num(r, -1, 1) * size}, {num(r, -1, 1) * size}, {z}), ({num(r, -1, 1) * size}, {num(r, -1, 1) * size}, {z})]", solid(r, size * 0.4), f"[{solid(r, size * 0.3)}, {flat(3)}]"])
        text = f"{base} | imprint({line}{where}{r.choice(['', '', ', closed=true', ', closed=false'])}{r.choice(['', '', ', tag=' + chr(34) + 'mark' + chr(34)])})\n"
        more = r.choice(["", "", "", f"extrude({r.choice(['imprint', 'top', 'mark'])}, {size * 0.05})", f"cut({solid(r, size)})", f"inset(imprint, {size * 0.01})", 'mat("m", (1, 0, 0), faces="imprint")', "imprint(" + flat(2) + ")", f"add({solid(r, size)})"])
        if more: text = text[:-1] + f" | {more}\n"
        return text
    steps = r.choice(["du", "dv", "both", "both"])
    grid = r.choice(["top", "front", "sides", '"all"', "right", '"side"'])
    if steps != "dv": grid += f", du={size * r.choice([0.25, 0.3, 0.5, 1, 3, 0.01]):.5g}"
    if steps != "du": grid += f", dv={size * r.choice([0.25, 0.3, 0.5, 1, 3]):.5g}"
    grid += f", w={size * r.choice([0.02, 0.05, 0.1, 0.4]):.4g}, d={size * r.choice([0.02, 0.1, 0.3]):.4g}{r.choice(['', '', ', offset=0', ', offset=-1', ', offset=0.5'])}{r.choice(['', '', f', origin={point(r, size)}'])}"
    return base + r.choice([f" | grid_on({grid})\n", f"\nb = a | grid_on({grid})\n", f"\nb = a | {r.choice(['add', 'cut'])}(a | grid_on({grid}))\n"])

def queries(r):
    """Instances, sections, distances between parts, and lists of features."""
    size = r.choice([1.0, 1.0, 1.0, 0.05, 40.0])
    text = start(r, size) + "\n" + start(r, size * r.choice([1, 0.5])).replace("a =", "b =", 1) + f"\n  | move{point(r, 2 * size)}\n"
    if r.random() < 0.3: text += f"c = b | bevel(\"{r.choice(EDGES)}\", {round(size * r.uniform(0.01, 0.1), 4)}, segs={r.randint(1, 4)})\n"
    names = ["a", "b"]
    for i in range(r.randint(1, 4)):
        p = r.choice(names)
        spots = r.choice([point(r, size), "[" + ", ".join(point(r, 3 * size) for _ in range(r.randint(1, 5))) + "]"])
        call = r.choice([
            f"d{i} = clearance(a, b)", f"d{i} = clearance(b, a)", f"d{i} = clearance({p}, {solid(r, size)})", f"clearance(a, a | move{point(r, size)})",
            f"d{i} = section({p}, {num(r, -size, size)})", f"d{i} = section({p}, [{', '.join(str(num(r, -size, size)) for _ in range(r.randint(1, 5)))}])",
            f"d{i} = features({p})", f"features({p})", f"features({solid(r, size)} | array(3, ({size * 3}, 0, 0)))",
            f"n{i} = inst({p}, at={spots}{r.choice(['', f', rot={point(r, 90)}', ', scale=2', ', scale=[2]', ', scale=(1, 2, 3)', ', scale=[(1, 1, 2)]'])}"
            f"{r.choice(['', ', group=' + chr(34) + 'x/y' + chr(34), ', name=' + chr(34) + r.choice(['a', 'k', 'k_1', 'a_0']) + chr(34)])})",
            f'del("{p}")', 'group("g/h", ["a"])', 'units("mm")'])
        text += call + "\n"
    return text

def fits(r):
    """Shafts in holes, for `clearance` with `analytic=true`."""
    size = r.choice([1.0, 1.0, 10.0, 0.05])
    hole = size * r.uniform(0.3, 0.7)
    shaft = hole * r.choice([0.98, 0.95, 0.9, 1.0, 1.02, 0.6, 0.995])
    segs = lambda: r.choice([8, 12, 16, 24, 32, 48])
    tall = size * r.uniform(0.5, 2)
    deep = r.choice(["", "", f", at=(0, 0, {tall / 2:.5g})"])
    text = f"a = {r.choice([f'box({2 * size:.5g}, {2 * size:.5g}, {tall:.5g})', f'cyl({size:.5g}, {tall:.5g}, segs={segs()})'])} | cut(cyl({hole:.5g}, {tall * r.choice([1.5, 2, 3]):.5g}, segs={segs()}{deep}))\n"
    if r.random() < 0.2: text = f"a = pipe({size:.5g}, {hole:.5g}, {tall:.5g}, segs={segs()})\n"
    text += f"b = cyl({shaft:.5g}, {tall * r.choice([0.5, 1, 1.5, 3]):.5g}, segs={segs()})"
    if r.random() < 0.3: text += f" | add(cyl({size * r.uniform(0.4, 1.1):.5g}, {tall * 0.2:.5g}, segs={segs()}, at=(0, 0, {tall * r.choice([0.6, 0.55, 0.8, 0.2]):.5g})))"
    if r.random() < 0.2: text += f" | cut(cyl({shaft * 0.5:.5g}, {tall * 4:.5g}, segs={segs()}))"
    if r.random() < 0.2: text += f" | bevel(\"{r.choice(EDGES)}\", {size * 0.03:.5g})"
    if r.random() < 0.5: text += f" | move({r.choice([0, hole - shaft, (hole - shaft) * 0.5, size * 0.01]):.8g}, {r.choice([0, 0, size * 0.005]):.5g}, {r.choice([0, tall / 2, tall * 0.3]):.5g})"
    if r.random() < 0.1: text += f" | rot({r.choice([0.1, 0.5, 90, 180])}, 0, 0)"
    if r.random() < 0.1: text += f" | scale({r.choice(['0.99', '1, 1, 2', '1.01, 1, 1'])})"
    text += "\n"
    if r.random() < 0.3:
        turn = f"rot({r.choice([90, 180, 30])}, {r.choice([0, 45])}, 0)"
        text += f"a = a | {turn}\nb = b | {turn}\n"
    text += r.choice(["d = clearance(a, b, analytic=true)\n", "d = clearance(b, a, analytic=true)\n", "d = clearance(a, b, analytic=true)\nclearance(a=b, b=a, analytic=1)\n"])
    return text + "e = box(1 + d)\n"

def look(r):
    """Calls that change how a part is exported but not its shape."""
    colour = r.choice(["(1, 0, 0)", "(0.8, 0.25, 0.123)", "(0.2, 0.5, 0.9)", "(0.1, 0.1, 0.1, 0.5)"])
    more = r.choice(["", "", ", metallic=1, roughness=0.2", ", alpha=0.3", ", double_sided=true", ", emissive=(1, 0.5, 0), emissive_strength=3",
                     ", emissive=(0, 0.2, 0)", ", transmission=0.8, ior=1.33", ", ior=1.7", ', faces="top"', ', faces="sides"'])
    return r.choice([
        f' | mat("{r.choice(["m", "n", "two words", "x"])}", {colour}{more})', f' | mat("m", {colour}{more})', f" | color({colour})",
        f" | smooth({r.choice([0, 20, 35, 60, 91, 180])})", f" | smooth({r.choice([35, 50])}, weighted=false)", " | flat()",
        f' | pivot({r.choice([chr(34) + "center" + chr(34), chr(34) + "base" + chr(34), chr(34) + "origin" + chr(34), point(r, 2)])})',
        f' | group("{r.choice(["g", "g/h", "g/h/i", "k"])}"{r.choice(["", ", pivot=" + chr(34) + "base" + chr(34), ", pivot=(1, 2, 3)", ", pivot=" + chr(34) + "center" + chr(34)])})'])

def exports(r):
    """Several parts with materials, groups, pivots, smoothing, equal shapes and instances."""
    size = r.choice([1.0, 1.0, 1.0, 0.05, 40.0])
    options = [o for o in ["--pivot base", "--pivot center", "--smooth 60", "--smooth 0", "-u mm", "-u in"] if r.random() < 0.08]
    text = "# flags: " + " ".join(options) + "\n" if options else ""
    names = []
    for i in range(r.randint(1, 4)):
        name = f"p{i}"
        if names and r.random() < 0.4:
            text += f"{name} = {r.choice(names)}" + r.choice(["", f" | move{point(r, 3 * size)}", f" | rot{point(r, 180)}", " | scale(2)", " | scale(1, 2, 0.5)", " | mirror(x, union=false)"])
        else:
            text += start(r, size).replace("a =", f"{name} =", 1)
            if r.random() < 0.2: text += f' | bevel("{r.choice(["all", "sharp", "vertical"])}", {round(size * r.uniform(0.01, 0.1), 4)}, segs={r.randint(1, 4)})'
        text += "".join(look(r) for _ in range(r.choice([0, 0, 1, 2, 3]))) + "\n"
        names.append(name)
    for i in range(r.choice([0, 0, 1, 2])):
        spots = "[" + ", ".join(point(r, 3 * size) for _ in range(r.randint(1, 4))) + "]"
        text += f"inst({r.choice(names)}, name=\"n{i}\", at={spots}{r.choice(['', f', rot={point(r, 90)}', ', scale=2', ', scale=[(1, 2, 3)]'])}{r.choice(['', ', group=' + chr(34) + 'g/h' + chr(34)])})\n"
    for i in range(r.choice([0, 0, 0, 1, 2])):
        there, back = point(r, 4 * size), r.choice(["", f", target={point(r, size)}"])
        text += r.choice([f"camera({there}{back}{r.choice(['', ', fov=50', ', zfar=100', ', up=(0, 1, 0)', ', name=' + chr(34) + 'eye' + chr(34)])})\n", f"sun({there}{back})\n",
                          f"light({r.choice(['', chr(34) + 'spot' + chr(34) + ', ', chr(34) + 'point' + chr(34) + ', '])}{there}{back}{r.choice(['', ', color=(1, 0.5, 0.2), intensity=20', ', inner_cone=5, outer_cone=40'])})\n"])
    some = f'["{r.choice(names)}"]'
    text += r.choice(["", "", f'group("g/h", {some}, pivot="base")\n', f'group("g", {some}, pivot={point(r, 2)})\n', 'pivot("center")\n', "smooth(80)\n", 'units("cm")\n'])
    return text

def picture(r):
    """Options of a preview."""
    views = ["quad", "quad", "quad", "iso", "iso", "front", "back", "left", "right", "top"]
    modes = ["shaded", "shaded", "section", "wire", "scale"]
    size = r.choice([128, 256, 512, 512, r.randint(128, 700)])
    return f"--view {r.choice(views)} --mode {r.choice(modes)} --size {size}" + r.choice(["", " --aa"]) + r.choice(["", " --scene"])

def bisect(r):
    """Solids, and overlapping copies of them, cut by planes. Some planes touch corners or faces."""
    size = r.choice([1.0, 1.0, 0.05, 40.0])
    text = start(r, size)
    if r.random() < 0.3: text += f" | cut({solid(r, size)})"
    if r.random() < 0.3: text += f" | array({r.randint(2, 3)}, {point(r, size)}, union=false)"
    for _ in range(r.choice([1, 1, 2, 3])):
        normal = r.choice(["(0, 0, 1)", "(1, 0, 0)", "(0, -1, 0)", "(1, 1, 0)", point(r, 1)])
        offset = r.choice([0, 0, round(r.uniform(-size, size), 3), size / 2])
        text += f" | bisect({normal}, {offset}{r.choice(['', '', ', true', ', clear_inner=true'])})"
    return text + "\n"

def coat(r):
    """An operation that gives corners a place on a picture or a colour, or marks a part for a picture."""
    rgb = lambda: r.choice(["(1, 0, 0)", "(0.2, 0.5, 0.9)", "(0.1, 0.8, 0.3, 0.5)", "(0, 0, 0)", "(1, 1, 1)", "(1.5, 0.5, -0.1)"])
    faces = r.choice(["", "", "", ', faces="top"', ', faces="sides"', ', faces="slope(20,70)"', ', faces="x > 0"'])
    axis = r.choice(["", "", ', axis="x"', ', axis="y"'])
    light = r.choice(["", "", ", sun=(1, 1, 2)", ", steps=3", ", shadow=(0.1, 0, 0.2)", ", ao=0.5", ", sun=(0, 0, 1), steps=2, ambient=0.1", ", multiply=true"])
    n = lambda: round(r.uniform(-1, 1), 3)
    vcolor = r.choice([f"vcolor({rgb()}{light}{faces})", f"vcolor(low={rgb()}, high={rgb()}{axis}{light}{faces})", f"vcolor({r.choice(['ao=0.7', 'sun=(1, 0, 1)', 'steps=4'])}{faces})",
                       f"vcolor(ramp=[({n() - 1:.3f}, {rgb()}), ({n() / 4:.3f}, {rgb()}), (0.3, {rgb()}), (0.3, {rgb()}), (2, {rgb()})]{axis}{light})",
                       f"vcolor(fn=(p, n) -> (abs(p[0]), 0.5 + 0.5 * n[2], p[1]){r.choice(['', ', multiply=true'])}{faces})", f"bake_color(fn=(p) -> [p[2], 0.3, 0.2, 0.9]{faces})"])
    uv = r.choice([f"uv(fn=(p, n) -> (p[0] * 0.3 + {n()}, p[1] - p[2] * {n()}){faces})", f"box_uv({r.choice(['', '0.5', '2', 'scale=0.1'])})", 'box_uv(1, axis="z")', "box_uv(rect=(0, 0, 0.5, 0.25))",
                   'box_uv(0.7, (0.1, 0.2, 0.9, 1), axis="x")', "uv(fn=(p, n) -> (atan2(p[1], p[0]) / 6.28, p[2]))", "uv()", "uv(30, 0.02)"])
    mark = r.choice(['tangents()', 'tangents("mikk")', 'tangents("radial")', 'tangents("radial", (1, 2, 3), "x")', 'tangents("spun", axis=(1, 1, 0))', 'decal_anchor("logo", (0.5, 0.25))',
                     f'decal_anchor("{r.choice(["logo", "label", "a b"])}", size=(0.5, 0.25, 0.1), at=({n()}, {n()}, {n()}), normal={r.choice(["front", "(1, 1, 0)", "-x", "(0, 0, -2)"])}{r.choice(["", ", up=(0.1, 0.2, 1)"])}, mode="silkscreen")'])
    return r.choice([vcolor, vcolor, vcolor, uv, uv, mark])

def coats(r):
    """Scripts of the other kinds with colours, picture points and marks on some parts on the way."""
    text = r.choice([booleans, booleans, reshape, hollow, bevel, warps, remakes, drawings, exports, exports, forms])(r)
    spots, quoted = [], False
    for i, c in enumerate(text):
        if c == '"': quoted = not quoted
        if not quoted and (text[i:i + 3] == " | " or (c == "\n" and text[i - 1:i] == ")")): spots.append(i)
    for i in sorted(r.sample(spots, min(len(spots), r.choice([1, 1, 2, 3]))), reverse=True): text = f"{text[:i]} | {coat(r)}{text[i:]}"
    if r.random() < 0.1: text += f'\ndecal_anchor("late", (0.5, 0.5, 0.1){r.choice(["", ", at=(0, 0, 1)", chr(44) + " part=" + chr(34) + "p1" + chr(34)])})\n'
    return text

def unwraps(r):
    """Parts of the other kinds that are laid flat, at times twice or with an operation in between."""
    script = r.choice([booleans, reshape, hollow, bevel, forms, forms, curves, warps, remakes, facets_script, sketches])(r)
    script = re.sub(r"subsurf\(\d", "subsurf(1", script)
    lines = [script.rstrip()]
    for name in dict.fromkeys(re.findall(r"^([a-z_][a-z0-9_]*) = ", script, re.M)):
        args = r.choice(["", "", "", f"{r.choice([5, 20, 30, 60, 75, 89, 120, 180])}", f"margin={r.choice([0, 0.001, 0.02, 0.05, 0.3, -1])}", f"angle={r.uniform(10, 90):.1f}, margin={r.uniform(0, 0.04):.3f}"])
        before = r.choice([""] * 5 + [' | bevel("all", 0.05)', " | cut(cyl(0.3, 20, segs=12))", " | decimate(0.5)", ' | deform("twist", "z", 40)', " | scale(1, 2, 0.5)"] + [" | subsurf(1)"] * (not re.search("remesh|subsurf|smooth_|spline|nurbs", script)))
        lines.append(f"{name} = {name}{before} | {r.choice(['uv', 'unwrap'])}({args})")
    return "\n".join(lines) + "\n"


def facets_script(r):
    return f"a = {facets(r, 1)}\n"


def assembly(r):
    """Parts and copies that touch, overlap, almost touch or stand apart."""
    size = r.choice([1.0, 1.0, 1.0, 0.05, 40.0])
    gap = lambda: r.choice([0, 0, 1e-7, 1e-5, 1e-4, 3e-4, 5e-4, 1e-3, 0.01, -1e-6, -0.01, -0.3, 1]) * size
    text, names, top = "", [], 0.0
    if r.random() < 0.2: text += f'units("{r.choice(["mm", "cm", "in"])}")\n'
    for i in range(r.randint(1, 5)):
        name = r.choice(["_", "", "", "", ""]) + r.choice(["p", "Q", "part_"]) + str(r.randint(0, 11))
        a, b, c = (round(size * r.choice([0.002, 0.01, 0.1, 0.5, 1, 1, 1, 2, 2, 9, 60]) * r.choice([1, 1, 1.3]), 6) for _ in range(3))
        shape = r.choice([f"box({a}, {b}, {c})"] * 3 + [f"cyl({a}, {c}, segs={r.choice([8, 24, 48])})", f"sphere({a}, segs={r.choice([8, 24])})", solid(r, size),
                          f"box({a}, {b}, {c}) | shell({min(a, b, c) / 5})", f"box({a}, {b}, {c}) | array({r.randint(2, 3)}, ({a + gap()}, 0, 0), union=false)",
                          f"box({a}, {b}, {c}) | cut(box({a / 2}, {b / 2}, {c / 2}))", f'text3d("{r.choice(["i", "ab", "O"])}", height={c}, depth={a})'])
        text += f"{name} = {shape}"
        if r.random() < 0.6: text += f" | align(z, min, {round(top + gap(), 9)})"
        elif names and r.random() < 0.5: text += f" | on({r.choice(names)}, {gap()})"
        else: text += f" | move{point(r, 2 * size)}"
        if r.random() < 0.3: text += f' | intent("{r.choice(["seated", "reveal", "display", "sheet"])}")'
        if r.random() < 0.15: text += f" | rot({r.choice([90, 45, 30])}, 0, {r.choice([0, 17])})"
        text += "\n"
        if r.random() < 0.6: top += c
        names.append(name)
    for i in range(r.choice([0, 0, 1, 2])):
        spots = "[" + ", ".join(f"({round(k * size * r.choice([1, 1.0001, 2]), 7)}, {r.choice([0, 0, size])}, {round(top + gap(), 9)})" for k in range(r.randint(1, 5))) + "]"
        text += f'inst({r.choice(names)}, name="{r.choice(["n", "P", "z"])}{i}", at={spots}{r.choice(["", "", f", rot={point(r, 90)}", ", scale=2"])})\n'
    if len(names) > 1 and r.random() < 0.3: text += f"{names[0]} | {r.choice(['add', 'cut'])}({names[-1]})\n"
    return text

# What people write who know another program, or who mistype.
SLIPS = ["cube(1)", "cube([1, 2, 3], center=true)", "cylinder(h=1, r=2, $fn=32)", "translate([1, 0, 0]) box(1, 1, 1)", "// note", "union() { box(1, 1, 1) }",
         "a.cut(b)", "b = a - box(1, 1, 1)", "| fillet(0.1)", "| chamfer(0.1, segs=2)", "| hole(0.2)", "import numpy as np", "for i in range(3):", "a = bx(1, 1, 1)",
         "a = box(1, 1, 1", "a = box(1, 1, 1))", "a = cyl(1, 1, seg=8)", "a = box(1, 1, 1) | colour(1, 0, 0)", "a = b", "assert volume(a) < 0", "x = [1, 2, 3", 'a = "text',
         "a = sphere(1) | movee(1, 0, 0)", "difference() { }", "print(1)", "a = box(1, 1, 1);", "del a", "a = 1 / 0", "a | rotate([0, 0, 90])", "a = box(1,,1)"]

def mistakes(r):
    """A script of another kind with some damage."""
    text = r.choice([start(r, 1.0) + "\n", booleans(r), exports(r), queries(r), assembly(r)])
    for _ in range(r.choice([1, 1, 1, 2, 3])):
        lines = text.split("\n")
        at = r.randrange(len(lines))
        # Options for the comparison are not a part of the script.
        if lines[at].startswith("# flags:"): continue
        words = list(re.finditer(r"[A-Za-z_]{2,}", lines[at]))
        way = r.random()
        if way < 0.4 and words:
            w = r.choice(words)
            old = w[0]
            k = r.randrange(len(old))
            new = r.choice([old[:k] + old[k + 1:], old[:k] + r.choice("aeiostrn_") + old[k:], old[:k] + old[k:k + 2][::-1] + old[k + 2:], old.capitalize(), old + "s"])
            lines[at] = lines[at][:w.start()] + new + lines[at][w.end():]
        elif way < 0.65 and lines[at]:
            k = r.randrange(len(lines[at]))
            lines[at] = lines[at][:k] + r.choice(["", "", "(", ")", ",", "|", "=", "-", ".", "[", "]", '"', " ", "#", "é", "1e999", "$"]) + lines[at][k + 1:]
        elif way < 0.9:
            lines.insert(at, r.choice(SLIPS))
        else:
            del lines[at]
        text = "\n".join(lines)
    return text

def sessions(r):
    """Calls that change one scene, some of them wrong."""
    names, out = ["a", "p0", "p1", "n0", "n1_0", "nothing"], []
    def files():
        some = [r.choice(["a", "b", "new/c"]) + r.choice([".stl", ".obj", ".glb", ".gltf", ".ply", ".off", ".3mf", ".dxf", ".svg", ".svg", ".pdf", ".png", ".png", ".png", ".xyz", ""]) for _ in range(r.randint(1, 3))]
        return r.choice([some, some[0], some + some[:1]])
    def options():
        found = {}
        if r.random() < 0.3: found["part"] = r.choice(names)
        if r.random() < 0.3: found["scene"] = r.choice([True, True, False, None, 1])
        if r.random() < 0.3: found["inline"] = r.choice([True, False])
        if r.random() < 0.6: found["size"] = r.choice([128, 128, 200, 256.0, 0, -1, 1.5, "128", 5000000000])
        if r.random() < 0.3: found["view"] = r.choice(["iso", "TOP", " left ", "hero", "below", ""])
        if r.random() < 0.3: found["mode"] = r.choice(["wire", "Section", "scale", "clay", "x-ray"])
        return found
    def call():
        way = r.random()
        if way < 0.5:
            script = r.choice([booleans, booleans, exports, exports, assembly, mistakes, queries])(r)
            script = r.choice([script, script, script, "p1 = box(1, 1, 1)\n", "undo()", 'checkpoint("in")', 'a | move(1, 0, 0)', "", 'del("a")', 'units("mm")', "x = 4\n", "a = box(x, 1, 1)"])
            found = {"code": script}
            if r.random() < 0.3: found["strict"] = r.choice([False, False, True, None, "no"])
            if r.random() < 0.3: found |= {"out": files()} | options()
            return "eval", found
        if way < 0.65:
            return "inspect", r.choice([{}, {}, {"lint": True}, {"part": r.choice(names)}, {"topic": r.choice(["uv", "Scene", "cad"])}, {"part": 3}])
        if way < 0.85:
            found = {"action": r.choice(["checkpoint", "checkpoint", "rollback", "rollback", "undo", "undo", "reset", "redo"])}
            return "tx", found | r.choice([{}, {"tag": r.choice(["t", "u", " t ", ""])}])
        return "export", r.choice([{"path": r.choice(["d.stl", "d.png", "e.glb", "f.obj", "g.3mf", "h.ply", "i.svg", "i.svg", "j.dxf"])}, {"paths": files()}, {}]) | options()
    for i in range(r.randint(3, 12)):
        name, arguments = call()
        if r.random() < 0.03: arguments["stirct"] = 1
        out.append(json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": arguments}}, ensure_ascii=r.random() < 0.5))
    return "\n".join(out) + "\n"

def edits(r):
    """A session that sends one script again and again, with small changes, as an agent does."""
    kinds = r.choices([booleans, reshape, hollow, bevel, warps, remakes, bisect, coats, unwraps, rounds, assembly, exports], k=r.randint(1, 3))
    lines = [line for kind in kinds for line in kind(r).splitlines() if not line.startswith("#")]
    out = []
    def send(name, arguments):
        out.append(json.dumps({"jsonrpc": "2.0", "id": len(out), "method": "tools/call", "params": {"name": name, "arguments": arguments}}))
    def changed():
        now, way = list(lines), r.random()
        at = r.randrange(len(now)) if now else 0
        if way < 0.3 or not now:
            pass
        elif way < 0.5:
            found = list(re.finditer(r"(?<![\w.\"#])\d+(\.\d+)?(?![\w.])", now[at]))
            if found:
                m = r.choice(found)
                now[at] = now[at][:m.start()] + str(round(float(m[0]) * r.choice([1, 1.1, 2]), 3)).removesuffix(".0") + now[at][m.end():]
        elif way < 0.6:
            del now[at]
        elif way < 0.75:
            now.insert(at, r.choice(['z0 = box(1, 2, 3) | bevel("sharp", 0.1)', "z0 = sphere(1) | cut(box(1, 1, 3))", 'z0 = box(1, 1, 1) | mat("#ff8800")', "smooth(20)", 'pivot("min")', 'units("mm")', "chord_tol(0.01)"]))
        elif way < 0.9:
            names = re.findall(r"^([a-z]\w*) = ", "\n".join(now), re.M) or ["a"]
            now.append(r.choice(names) + " | " + r.choice(['bevel("sharp", 0.02)', "cut(box(0.3, 9, 0.3))", "add(box(0.3, 9, 0.3))", "shell(0.05)", "subdiv(1)", 'mat("#336699") | cut(cyl(0.2, 9))', "move(1, 2, 3) | cut(sphere(0.5))", 'intent("seated") | add(box(1, 1, 1))']))
        else:
            now = now[:at + 1]
        if r.random() < 0.3:
            lines[:] = now
        return "\n".join(now) + "\n"
    for _ in range(r.randint(3, 9)):
        way = r.random()
        if way < 0.72:
            found = {"code": changed()}
            if r.random() < 0.15: found["strict"] = False
            if r.random() < 0.3: found["out"] = [r.choice(["a", "b"]) + r.choice([".glb", ".glb", ".step", ".3mf", ".obj", ".ply"])]
            if r.random() < 0.3: found["scene"] = True
            send("eval", found)
        elif way < 0.82:
            send("inspect", r.choice([{"lint": True}, {"lint": True}, {}]))
        else:
            send("tx", r.choice([{"action": "reset"}, {"action": "reset"}, {"action": "undo"}, {"action": "checkpoint", "tag": "t"}, {"action": "rollback", "tag": "t"}]))
    return "\n".join(out) + "\n"

def models(r):
    """A model file in one of the formats and a script that loads it."""
    kind = r.choice(["glb", "glb", "glb", "gltf", "obj", "stl", "ply", "ply", "off", "3mf", "3mf", "dxf", "dxf", "svg", "svg", "dae", "dae", "amf", "amf", "x3d", "x3d", "wrl", "wrl", "vox", "usda", "usda", "usdz", "fbx", "fbx", "fbx"])
    MODELS.mkdir(exist_ok=True)
    path = MODELS / f"{r.getrandbits(48):012x}.{kind}"
    path.write_bytes(model_files.WRITERS[kind](r))
    name = path.as_posix()
    yup = r.choice(["", "", ", yup=true", ", yup=false"])
    lines = [f'units("{r.choice(["mm", "cm", "in"])}")'] if r.random() < 0.3 else []
    way = r.random()
    if kind == "glb" and way < 0.4 or kind != "glb" and way < 0.01:
        lines += [f'load_scene("{name}"{yup}{r.choice(["", "", ", frames=true"])})']
        if r.random() < 0.3:
            lines += ["pivot(\"rig\", base)" if r.random() < 0.5 else "extra = box(1)"]
    elif kind == "glb" and way < 0.55 or kind != "glb" and way < 0.02:
        lines += [f'a = load_solid("{name}"{yup})']
    else:
        place = r.choice(["", "", ", union=true", ", at=(1, 2, 3)", ", rot=(0, 0, 30), z0=0", ", at=[(0, 0, 0), (9, 0, 0)]"])
        lines += [f'a = load("{name}"{yup}{place})']
        if r.random() < 0.3:
            lines += ["a = a | " + r.choice(["cut(box(0.5))", "mat(\"m\", color=(1, 0, 0), faces=\"top\")", "mirror(x)", "scale(2)", "shell(0.05)", "bevel(0.02)"])]
    return "\n".join(lines) + "\n"


def conversions(r):
    """Commands of `convert` and `inspect`, and the files they read."""
    read = ["glb", "glb", "gltf", "obj", "obj", "stl", "ply", "off", "3mf", "dxf", "dxf", "svg", "svg", "dae", "dae", "amf", "amf", "x3d", "x3d", "wrl", "wrl", "vox", "usda", "usda", "usdz", "fbx", "fbx", "fbx"]
    write = ["glb", "glb", "gltf", "obj", "stl", "ply", "off", "3mf", "png", "dxf", "dxf", "svg", "svg", "dae", "dae", "amf", "x3d", "x3d", "wrl", "wrl", "vox", "vox", "usda", "usda", "usdz", "step", "step", "stp"]
    files, lines = {}, []
    for n in range(3):
        kind = r.choice(read + ["sculta"] * 4)
        name = f"m{n}.{kind}"
        if kind == "sculta":
            files[name] = r.choice([exports, coats, forms, assembly])(r).encode()
        elif kind == "obj" and r.random() < 0.7:
            # Objects and groups with names, which stay apart.
            text = model_files.obj(r).split(b"\n")
            for _ in range(r.randint(1, 4)):
                text.insert(r.randrange(len(text) + 1), r.choice([b"o one", b"o one", b"o two  words", b"o", b"g part", b"g", b"g a b", b"o part # note"]))
            files[name] = b"\n".join(text)
        else:
            files[name] = model_files.WRITERS[kind](r)
        for k in range(r.choice([1, 1, 2])):
            words = [name]
            outs = [f"out{n}{k}.{r.choice(write)}" for _ in range(r.choice([1, 1, 1, 2, 3]))]
            if len(outs) == 1 and r.random() < 0.6:
                words.append(r.choice(["", "", "", "new/"]) + outs[0])
            else:
                words += [r.choice(["-o", "--out"]), ",".join(dict.fromkeys(outs))]
            for flag, values in [("--from-up", ["y", "z", "auto"]), ("--to-up", ["y", "z", "Z-up"]), ("--from-unit", ["mm", "in", "m"]), ("--to-unit", ["mm", "cm", "ft", "m"]), ("--pivot", ["base", "center"]), ("--smooth", ["30", "0", "200"]), ("--view", ["iso", "top"]), ("--section", ["0", "0.1", "0.3", "-0.2", "1", "5"]), ("--section", ["0.05", "0.5"]), ("--extrude", ["2", "0.5", "-3", "1e-7"]), ("--voxel-res", ["4", "20", "64", "100"]), ("--merge", []), ("--repair", []), ("--ascii", []), ("--json", [])]:
                if r.random() < 0.15:
                    words += [flag] + ([r.choice(values)] if values else [])
            if r.random() < 0.04:
                words.insert(r.randrange(len(words)), r.choice(["--from", "--to", "--size", "--wild", "extra", "--", "--voxel-res", "--section", "-u", "--extrude", "--from-up", "--smooth"]))
            if r.random() < 0.04:
                words += r.choice([["--to", "stl"], ["--to", ".GLB"], ["--from", "obj"], ["--from", "stl"], ["--size", "200"], ["--voxel-res", "3"], ["--section", "1"], ["--extrude", "0"], ["--to", "foo"]])
            lines.append("convert " + " ".join(words))
        for k in range(r.choice([0, 1, 1])):
            words = [name] + ["--json"] * (r.random() < 0.6)
            for flag, values in [("-u", ["mm", "in", "m"]), ("--yup", []), ("--no-yup", [])]:
                if r.random() < 0.15:
                    words += [flag] + ([r.choice(values)] if values else [])
            lines.append("inspect " + " ".join(words))
    return "\n".join(lines) + "\n", files


def journals(r):
    """Commands of `ledger`, and journals of made-up sessions for them."""
    words = ["ERR: line 3: box(): expected (x,y,z)", "ERR: array count 300 exceeds limit (256)", "ERR: invariant violation on 'a'", "ERR: export 'a.glb' failed", "ERR: disk full", "ERR: EXCEEDS MAX SUBDIV",
             "OK [1.20ms] parts=1\n- p: V=8 F=6 WT=ok NM=0", "- p: V=8 WT=BAD", "ERR [2.0ms] parts=2", "lint[WARN|PART_INTERSECTION]: a<->b: clash", "OK exported 'part.glb' V=8", "OK rendered 64x64 iso preview 'a.png'",
             "OK drew 'a.svg'", "NOTE: exported last part 'a'", "note: scene includes 3 parts", "größe — ünïcode", "\ttab \"quote\" \\ slash", "", "Sculta-Pipe // Curves: bezier(), sweep()"]
    text = lambda: "\n".join(r.choice(words) for _ in range(r.randint(0, 5))) + r.choice(["", "", "\n", "\r\n"])
    odd = lambda x: x if r.random() < 0.96 else r.choice([None, 3, -1, 2.5, "x", True, [], {}, [1], {"text": "t"}])
    def call():
        tool = r.choice(["eval"] * 6 + ["inspect", "inspect", "export", "tx", "print_export", "print_check", "cad_iso_fit", "cad_params", "wild"])
        args = {}
        if tool == "eval":
            args["code"] = odd(r.choice(["a = box(1, 1, 1)", "p = cyl(1, 2) | cut(cyl(0.5, 3))\nq = sphere(1e-3)", "", "x = 1.50"]) * r.randint(1, 4))
        for key, values in [("strict", [True, True, False]), ("out", ["a.glb", ["a.glb", "b.png"], "größe.stl"]), ("topic", ["curves", " ", ""]), ("size", [128, 1e3, 0.1, 1.0]), ("view", ["iso"])]:
            if r.random() < 0.3:
                args[key] = odd(r.choice(values))
        made = {"rec": "r", "tool": odd(tool), "rev": 1, "ms": round(r.random() * 9, 3), "ok": odd(r.random() < 0.75), "stale_render": r.random() < 0.1, "stale_export": r.random() < 0.1, "args": odd(args), "text": odd(text())}
        if r.random() < 0.4:
            made["images"] = odd(r.randint(0, 3))
        if r.random() < 0.5:
            made["telemetry"] = odd({"is_retry": odd(r.random() < 0.3), "image_dims": odd([odd([r.choice([64, 512, 2048, 0, 5000000000]), 512]) for _ in range(r.randint(0, 2))])})
        if r.random() < 0.3:
            made["server"] = odd(r.choice(["sculta-mcp", "sculta-cad", "a b"]))
        for key in [k for k in made if r.random() < 0.04]:
            del made[key]
        return made
    def turn():
        name, ident = r.choice(["Read", "grep", "Bash", "view_file", "LS"]), f"t{r.randint(0, 4)}"
        block = lambda: odd(r.choice([{"type": "text", "text": text()}, {"type": "tool_use", "name": odd(name), "id": odd(ident), "input": {"path": text()}},
                                      {"type": "tool_result", "tool_use_id": ident, "content": odd(r.choice([text(), [{"type": "text", "text": text()}, {"content": [{"text": "x"}, text()]}, "y"], {"a": 1, "B": [1.0, None]}]))}]))
        message = r.choice([{"role": "assistant", "content": [block() for _ in range(r.randint(0, 3))]}, {"role": "assistant", "tool_calls": [odd({"id": ident, "function": odd({"name": name, "arguments": odd('{"path":"a"}')}), "name": "read"})]},
                            {"role": "tool", "tool_call_id": ident, "content": odd(text())}])
        usage = odd({r.choice(["prompt_tokens", "input_tokens"]): odd(r.randint(0, 5000)), r.choice(["completion_tokens", "output_tokens"]): r.randint(0, 900), **r.choice([{}, {"cache_read_input_tokens": 99}, {"prompt_tokens_details": {"cached_tokens": 7}}])})
        made = {"message": message} if r.random() < 0.7 else dict(message)
        if r.random() < 0.7:
            (made["message"] if "message" in made and r.random() < 0.5 else made)["usage"] = usage
        return made
    def lines(make):
        out = [json.dumps(make(), ensure_ascii=r.random() < 0.5) for _ in range(r.randint(0, 12))]
        if r.random() < 0.08:
            out.insert(r.randint(0, len(out)), r.choice(["{", "[1, 2]", "nope", '{"a": 1} x', "3"]))
        if r.random() < 0.3:
            out.insert(r.randint(0, len(out)), r.choice(["", "  ", "\t"]))
        return r.choice(["\n", "\n", "\r\n"]).join(out).encode() + r.choice([b"", b"\n"])
    files = {"a.jsonl": lines(call), "b.jsonl": lines(call), "host.jsonl": lines(turn), "more.jsonl": lines(turn), "skill.md": (text() * 40).encode(), "bytes.md": b"ab\xff", "marked.jsonl": b"\xef\xbb\xbf" + lines(call)}
    out = []
    for name in ["a.jsonl", "a.jsonl", "b.jsonl", "b.jsonl", "marked.jsonl"]:
        line = f"ledger {name}"
        for option, chance in [("--json", 0.5), ("--schema-tokens " + r.choice(["0", "12", "+5", "-1", "x", "1.5"][:r.choice([2, 2, 2, 6])]), 0.2), ("--skill-file skill.md", 0.3), ("--skill-file " + r.choice(["bytes.md", "missing.md"]), 0.05),
                               ("--transcript host.jsonl", 0.4), ("--transcript more.jsonl", 0.2), ("--transcript missing.jsonl", 0.03), ("--vision-tokens-per-image " + r.choice(["0", "77", "", "--json"][:r.choice([2, 2, 4])]), 0.2), ("extra.jsonl", 0.02), ("--wild", 0.02)]:
            if r.random() < chance:
                line += " " + option
        out.append(line)
    return "\n".join(out + r.choice([[], [], ["ledger missing.jsonl"], ["ledger bytes.md --json"]])) + "\n", files


def camera(r, size):
    """The JSON of a camera, which is often close to the model or inside it, and now and then wrong."""
    def spot(k):
        return [round(r.uniform(-k, k), r.randint(0, 4)) for _ in range(3)]
    def place(k):
        return [x * size for x in spot(k)]
    c = {"eye": place(10 ** r.uniform(-1, 1.5)), "target": place(r.choice([0, 1, 1, 3])), "up": r.choice([[0, 0, 1], [0, 0, 1], [0, 1, 0], spot(1)])}
    small = r.random() < 0.1
    for side in ("width", "height"):
        c[side] = r.randint(1, 9) if small else r.choice([r.randint(20, 400), r.randint(100, 700)])
    if r.random() < 0.3:
        c["ortho_height"] = size * round(10 ** r.uniform(-3 if r.random() < 0.2 else -0.5, 1.5), 4)
    else:
        c["fov_y_degrees"] = r.choice([r.randint(10, 100), r.randint(10, 100), 1, 0.01, 170, 179.9])
    if r.random() < 0.1:
        c[r.choice([*c, "ortho_height", "fov_y_degrees", "zoom"])] = r.choice([None, 0, -1, 2049, 1.5, "a\"b", [1, 2], [1, 2, 3, 4], [0, 0, 0], [1, "a", 2], True, {}, 1e300])
    if r.random() < 0.05:
        del c[r.choice([*c])]
    text = json.dumps(list(c.values()) if r.random() < 0.05 else c, indent=r.choice([None, None, 2]))
    if r.random() < 0.05:
        at = r.randrange(len(text))
        text = text[:at] + r.choice(["", ",", "}", "]", " ", '"', "1", "null"]) + text[at + r.randint(0, 2):]
    return text


def cameras(r):
    """Commands of `render` with a camera or a turntable, and the files they read."""
    files, lines = {}, []
    for n in range(3):
        script, size = r.choice([exports, coats, coats, forms, booleans, assembly])(r), 1
        if RESIZE:
            size = r.choice(SIZES)
            script = resized(script, r, size)
        files[f"m{n}.sculta"] = script.encode()
        scene = r.choice([" --scene", ""])
        for k in range(3):
            files[f"c{n}{k}.json"] = camera(r, size).encode()
            lines.append(f"render m{n}.sculta --no-strict --camera c{n}{k}.json -o o{n}{k}.png{scene}")
        if r.random() < 0.3:
            lines.append(f"render m{n}.sculta --no-strict --turntable {r.randint(1, 5)} --size {r.choice([64, 100, 200, 333])}{scene}" + r.choice(["", f" -o turn/{n}"]))
    return "\n".join(lines) + "\n", files


def holes(r, name):
    """A part with round holes in some order, some of them on a circle, and bosses."""
    w, d, h = r.choice([(6, 4, 1), (80, 50, 12), (0.3, 0.2, 0.05), (9, 9, 9), (1200, 700, 90)])
    k = min(w, d)
    lines = [f"{name} = " + r.choice([f"box({w}, {d}, {h})", f"box({w}, {d}, {h}) | bevel(\"vertical\", {0.05 * k})", f"cyl({0.5 * k}, {h}, segs={r.choice([24, 48, 65])})"])]
    for n in range(r.randint(0, 5)):
        size, segs = r.choice([0.02, 0.04, 0.05, 0.1, 0.101, round(r.uniform(0.02, 0.15), 3)]) * k, r.choice([8, 12, 16, 24, 32, 33])
        turn = r.choice([""] * 5 + [" | rot(90, 0, 0)", " | rot(0, 90, 0)", " | rot(0, 3, 0)", f" | rot({r.randint(0, 90)}, 0, 0)"])
        tool = f"cyl({size}, {3 * max(w, d, h)}, segs={segs}){turn}"
        kind = r.randint(0, 4)
        if kind < 2:
            x, y = round(r.uniform(-0.4, 0.4) * w, 3), round(r.uniform(-0.4, 0.4) * d, 3)
            lines.append(f"{name} = {name} | {r.choice(['cut', 'cut', 'cut', 'add'])}({tool} | move({x}, {y}, {r.choice([0, 0, round(0.4 * h, 3)])}))")
            continue
        count, far, arc = r.randint(2, 8), round(r.uniform(0.2, 0.42) * k, 3), r.choice([360, 360, 360, 180, 100])
        x, y = r.choice([(0, 0), (0, 0), (0.1 * w, -0.05 * d)])
        lines += [f"{name} = {name} | cut({tool} | move({far}, 0, 0) | rot(0, 0, {arc * i / count:.9g}) | move({x:.6g}, {y:.6g}, 0))" for i in range(count)]
    return lines


def blueprints(r):
    """Commands that make technical drawings."""
    files, lines = {}, []
    for n in range(3):
        if r.random() < 0.8:
            script = "\n".join(holes(r, "plate") + (holes(r, r.choice(["lid", "_tool", "plate"])) if r.random() < 0.4 else [])) + "\n"
        else:
            script = r.choice([exports, coats, forms, booleans, assembly, sketches])(r)
        files[f"m{n}.sculta"] = script.encode()
        for k in range(3):
            fits = "".join(f" --fit {r.choice(['H7', 'H7/g6', 'a<b', '10=H8', '0.2=F7', 'Ø8:G6', '4=E9', ' 24 = X ', '', '5=', 'x=H7', '-4=H7', '1e1=K7'][:r.choice([8, 8, 8, 13])])!r}" for _ in range(r.choice([0, 0, 1, 1, 2, 3])))
            options = fits + r.choice([" --callouts", " --callouts", ""]) + r.choice([" --scene", ""]) + r.choice(["", f" -u {r.choice(['mm', 'in', 'um', 'cm'])}"]) + r.choice([" --json", ""]) + r.choice([" --no-strict"] * 5 + [""])
            out = f"d{n}{k}.{r.choice(['svg', 'svg', 'svg', 'pdf', 'pdf', 'dxf'] + ['SVG', 'png', 'no/a.svg', 'no/a.dxf', 'no/a.pdf'] * (r.random() < 0.1))}"
            lines.append(f"draw m{n}.sculta -o {out}{options}" if r.random() < 0.7 else f"{r.choice(['eval', 'lint'])} m{n}.sculta --draw {out}{options}" + r.choice(["", "", " -o x.svg", " -o x.dxf", " -o x.pdf", " -o x.pdf,x.dxf", " --draw y.svg"]))
    return "\n".join(lines) + "\n", files


def compact(r):
    """Scripts of the compact dialect, now and then with a mistake."""
    def n(lo, hi):
        x = max(lo, round(r.uniform(lo, hi), r.choice([1, 2, 3])))
        return r.choice(["nan", "1e999", "x", "1/0", "0"] if r.random() < 0.005 else [f"{x:g}"] * 12 + [f"{x:g}/2", f"0.5*{x:g}", f"{x:.1e}"])
    def sides():
        return r.choice(["", "", "", " 12", " 24", " 7", " 32", " 3", " 2", " 200", " 16.7", " -5"][:r.choice([7, 7, 12])])
    def places(many):
        return r.choice([" , ", ", ", ","]).join(f"{n(-2, 2)} {n(-2, 2)} {n(-1, 1)}" for _ in range(r.randint(1, 4) if many else 1))
    def shape(small):
        k = 0.5 if small else 1.5
        kind = r.choice(["box"] * 3 + ["cyl"] * 3 + ["cone", "sph", "sphere", "ico", "icosphere", "tor", "torus", "rev", "arc", "tube", "ext2"])
        if kind == "box":
            out = f"{n(0.3, 2 * k)} {n(0.3, 2 * k)} {n(0.3, 2 * k)}"
        elif kind == "cyl":
            out = f"{n(0.1, k)} {n(0.3, 4)}{sides()}{r.choice(['', '', ' x', ' y', ' Z'])}"
        elif kind == "cone":
            out = f"{n(0.1, k)} {r.choice(['0', n(0, k)])} {n(0.3, 2)}{sides()}{r.choice(['', '', ' x', ' Y'])}"
        elif kind in ("sph", "sphere"):
            out = n(0.2, k) + sides()
        elif kind in ("ico", "icosphere"):
            out = n(0.2, k) + r.choice(["", " 2", " 0", " 1.5", " 9"][:r.choice([3, 3, 5])])
        elif kind in ("tor", "torus"):
            out = f"{n(0.6, 2 * k)} {n(0.05, 0.6)}"
        elif kind == "rev":
            p = [(0, -k)] * r.choice([0, 1, 1]) + [(round(r.uniform(0.1, k), 2), round(-k + 2 * k * i / 5 + 0.1, 2)) for i in range(r.randint(2, 5))] + [(0, k + 0.2)] * r.choice([0, 1, 1])
            out = f"{r.choice([8, 16, 24, 24, 2])} " + " ".join(f"{a},{b}" for a, b in p + p[:1] * r.choice([0, 0, 1]))
        elif kind == "arc":
            out = f"{n(-1, 1)} {n(-1, 1)} {n(-1, 1)} {n(0.5, 2)} {n(0.5, 2)} {r.choice([0, -90, 30])} {r.choice([90, 180, 270, 360])} {n(0.05, 0.3)}{sides()}"
        elif kind == "tube":
            out = f"{n(0.05, 0.2)} " + " ".join(f"{i},{round(r.uniform(-1, 1), 1)},{round(r.uniform(-1, 1), 1)}" for i in range(r.randint(2, 5)))
        else:
            out = f"{n(-1, 0)} {n(0.2, 1)} " + " ".join(f"{k * math.cos(i * 6.28318 / m):.3f},{k * math.sin(i * 6.28318 / m):.3f}" for m in [r.choice([3, 4, 6, 9])] for i in range(m))
        out = kind + " " + out
        if r.random() < 0.15:
            out += f" rot {r.choice([0, 30, 90])} {r.choice([0, 20, 45])} {r.choice([0, 15, 90])}"
        if r.random() < 0.1:
            out += " ax " + r.choice(["x", "y", "z", "X", "w"][:r.choice([4, 4, 5])])
        if r.random() < 0.15:
            out += " z0 " + n(-1, 1)
        if r.random() < (0.7 if small else 0.3):
            out += " @ " + places(small and r.random() < 0.4)
        return out
    lines, names = [], []
    for _ in range(r.randint(2, 9)):
        name = r.choice(names) if names else None
        way = r.random()
        if not names or way < 0.2:
            new = r.choice(["a", "b", "c", "lid", "a"])
            text = shape(False)
            kind, rest = text.split(" ", 1)
            lines.append(f"new {new} {text}" if r.random() < 0.7 else f"{kind} {new} {rest}")
            names.append(new)
        elif way < 0.5:
            lines.append(f"{r.choice(['add', 'sub', 'sub', 'sub', 'int'])} {name} {shape(True)}")
        elif way < 0.58:
            # A part with itself takes minutes if it has many faces.
            other = r.choice([x for x in names if x != name] or names if r.random() < 0.95 else names)
            lines.append(f"{r.choice(['add', 'sub', 'int'])} {name} {other}")
            names = [x for x in names if x != other or x == name] or names
        elif way < 0.9:
            lines.append(r.choice([
                f"bev {name} {r.choice(['vertical', 'top_rim', 'bottom_rim', 'outer_rim', 'sharp', 'all', 'sharp:50', 'seam', 'between:top,sides', 'wild'][:r.choice([6, 9, 10])])} {n(0.01, 0.1)}{r.choice(['', ' 2', ' 3', ' 9', ' 1.5'][:r.choice([3, 3, 5])])}",
                f"shl {name} {n(0.03, 0.15)}{r.choice(['', ' open', ' closed'])}", f"ext {name} {r.choice(['top', 'bottom', 'sides', '+x', 'slope(0,20)'])} {n(0.1, 0.6)}",
                f"ins {name} {r.choice(['top', 'bottom', 'sides'])} {n(0.02, 0.2)}{r.choice(['', ' 0.1', ' -0.1'])}", f"subdiv {name} {r.choice([1, 1, 1, 0]) if 'subdiv' not in str(lines) else 0}", f"mov {name} {n(-2, 2)} {n(-2, 2)} {n(-2, 2)}",
                f"rot {name} {r.choice([0, 30, 90])} {r.choice([0, 20])} {r.choice([0, 45])}", f"scl {name} {n(0.5, 2)} {n(0.5, 2)} {n(0.5, 2)}", f"scl {name} 2 2 2", f"z0 {name} {n(-1, 1)}", f"mir {name} {r.choice('xyz')}"]))
        else:
            lines.append(r.choice([f"del {name}", "ckpt t", "ckpt t", "rb t", "undo", "units mm", "units in", "units yards", "", "# note", f"z0 {name} 1 2", f"mir {name} q", "wild 1", "new x", "bev a", f"sub nobody {shape(True)}", f"add {name} nobody", f"new {name} blob 1", "box", "box q"][:r.choice([10, 10, 20])]))
    return "\n".join(line + r.choice([""] * 9 + ["  # why", " "]) for line in lines) + "\n"


# These kinds get a folder of their own with the files that their commands read.
COMMANDS = (conversions, cameras, blueprints, journals)


SIZES = [1000, 1000, 25.4, 0.001, 300.7]


def enlarge(script):
    """Make all parts that the script leaves 1e11 times as large."""
    made = script.read_text(encoding="utf-8")
    if "--dialect" not in made:
        listed = [name for name in run(ORACLE, script)["parts"] or {} if name.isidentifier()]
        script.write_text("\n".join([made.rstrip()] + [f"{name} = {name} | scale(1e11)" for name in listed]) + "\n", encoding="utf-8")


def resized(script, r, k=None):
    """The script with its parts in another size, as models in millimetres have, and with more operations on them."""
    k = k or r.choice(SIZES)
    lines = [script.rstrip()]
    for name in dict.fromkeys(re.findall(r"^([a-z_][a-z0-9_]*) = ", script, re.M)):
        more = r.choice([""] * 10 + [f" | cut(box({0.5 * k}, {3 * k}, {0.7 * k}) | rot(10, 20, 30))"] * 4
                        + [f" | add(cyl({0.4 * k}, {4 * k}, segs={r.choice([7, 16, 33])}))"] * 2 + [f' | bevel("vertical", {0.02 * k})'] * 2
                        + [f" | shell({0.03 * k})", f" | move({1e3 * k}, {-2e3 * k}, 7)"])
        lines.append(f"{name} = {name} | scale({k}){more}")
    return "\n".join(lines) + "\n"


def check(script):
    """The exit code of the reference, and what our result has different."""
    if script.suffix == ".jsonl":
        return None, compare_session(script)
    if script.suffix == ".args":
        return None, compare_commands(script)
    if BITS:
        enlarge(script)
    want = run(ORACLE, script, TEXT)
    out = diff(want, run(OURS, script, TEXT)) + (compare_files(script, TEXT) if FILES else [])
    if PICTURES:
        r = random.Random(script.stem)
        out += [d for _ in range(3) for d in compare_preview(script, picture(r), TEXT)]
    if LINT:
        out += compare_lint(script, "--no-strict " + random.Random(script.stem).choice(parity.LINTS)) + compare_lint(script, "")
    return want["exit"], out

KINDS = {"models": models, "rounds": rounds, "cameras": cameras, "compact": compact, "profiles": profiles, "blueprints": blueprints, "unwraps": unwraps, "booleans": booleans, "reshape": reshape, "hollow": hollow, "bevel": bevel, "forms": forms, "sketches": sketches, "curves": curves, "warps": warps, "remakes": remakes, "drawings": drawings, "queries": queries, "fits": fits, "exports": exports, "coats": coats, "bisect": bisect,
         "assembly": assembly, "mistakes": mistakes, "sessions": sessions, "edits": edits, "conversions": conversions, "journals": journals}

# The kinds that talk to the MCP servers.
SESSIONS = (sessions, edits)

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    kind = KINDS[args[0]]
    count = int(args[1]) if len(args) > 1 else 100
    first = int(args[2]) if len(args) > 2 else 0
    folder = pathlib.Path(tempfile.mkdtemp(prefix="sculta-fuzz-"))
    scripts = []
    for seed in range(first, first + count):
        path = folder / f"{args[0]}{seed}.{'jsonl' if kind in SESSIONS else 'sculta'}"
        made = kind(random.Random(seed))
        if RESIZE and kind not in (*COMMANDS, compact):
            made = resized(made, random.Random(seed))
        if kind in COMMANDS:
            made, files = made
            path = folder / path.stem / "commands.args"
            path.parent.mkdir()
            for name, data in files.items():
                (path.parent / name).write_bytes(data)
        if kind is compact:
            made = "# flags: --dialect compact\n" + made
        path.write_text(made, encoding="utf-8")
        scripts.append(path)
    failed, solids = 0, 0
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        for path, (code, problems) in zip(scripts, pool.map(check, scripts)):
            solids += code == 0
            if problems:
                failed += 1
                print(f"FAIL {path.parent.name if kind in COMMANDS else path.stem}  " + "; ".join(problems[:3])[:240])
            elif kind in COMMANDS:
                shutil.rmtree(path.parent)
            else:
                path.unlink()
    ran = "" if kind in (*SESSIONS, *COMMANDS) else f", {solids} scripts run without an error"
    print(f"\n{count - failed}/{count} match{ran}, {len(parity.WRITTEN)} files compared" + (f"; the others are in {folder}" if failed else ""))
    if not failed:
        folder.rmdir()
        if MODELS.exists():
            shutil.rmtree(MODELS)
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
