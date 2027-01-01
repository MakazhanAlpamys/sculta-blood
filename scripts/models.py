"""Random model files (GLB, glTF, OBJ, STL, PLY, OFF, 3MF, DXF, SVG) for fuzz.py: many layouts that the formats allow, and broken ones."""
import base64
import json
import math
import re
import struct
import zlib

KINDS = {5120: ("b", 127), 5121: ("B", 255), 5122: ("h", 32767), 5123: ("H", 65535), 5125: ("I", None), 5126: ("f", None)}


def shape(r):
    """Points and triangles of a closed solid, sometimes with a flaw."""
    kind = r.choice(["box", "box", "prism", "ball", "two"])
    if kind in ("box", "two"):
        x, y, z = (round(r.uniform(0.2, 2), 2) for _ in range(3))
        pts = [(x * (i & 1), y * (i >> 1 & 1), z * (i >> 2)) for i in range(8)]
        quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
        tris = [t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))]
        if kind == "two":
            d = r.choice([0.1, 0.5, 3.0])
            pts += [(p[0] + d, p[1] + d, p[2] + d) for p in pts]
            tris += [tuple(i + 8 for i in t) for t in tris]
    elif kind == "prism":
        n = r.randint(3, 20)
        ring = [(math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)) for i in range(n)]
        pts = [(x, y, 0.0) for x, y in ring] + [(x, y, 1.5) for x, y in ring]
        tris = [(0, i + 1, i) for i in range(1, n - 1)] + [(n, n + i, n + i + 1) for i in range(1, n - 1)]
        tris += [t for i in range(n) for t in ((i, (i + 1) % n, n + (i + 1) % n), (i, n + (i + 1) % n, n + i))]
    else:
        n, m = r.randint(4, 10), r.randint(3, 6)
        pts = [(0.0, 0.0, 1.0), (0.0, 0.0, -1.0)]
        for j in range(1, m):
            a = math.pi * j / m
            pts += [(math.sin(a) * math.cos(2 * math.pi * i / n), math.sin(a) * math.sin(2 * math.pi * i / n), math.cos(a)) for i in range(n)]
        at = lambda j, i: 2 + (j - 1) * n + i % n
        tris = [(0, at(1, i), at(1, i + 1)) for i in range(n)] + [(1, at(m - 1, i + 1), at(m - 1, i)) for i in range(n)]
        tris += [t for j in range(1, m - 1) for i in range(n) for t in ((at(j, i), at(j + 1, i), at(j + 1, i + 1)), (at(j, i), at(j + 1, i + 1), at(j, i + 1)))]
    if r.random() < 0.15:
        tris.pop(r.randrange(len(tris)))
    if r.random() < 0.1:
        tris = [(a, c, b) for a, b, c in tris]
    if r.random() < 0.1:
        tris.append((0, 0, 1))
    if r.random() < 0.5:
        # A point for every corner, as exporters with flat shading write them.
        pts, tris = [pts[i] for t in tris for i in t], [(i, i + 1, i + 2) for i in range(0, 3 * len(tris), 3)]
    return pts, tris


def png(r):
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    row = b"\0" + bytes(r.randrange(256) for _ in range(6))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(row)) + chunk(b"IEND", b"")


class Doc:
    def __init__(self, r):
        self.r, self.bin = r, bytearray()
        self.json = {"asset": {"version": "2.0", "generator": r.choice(["sculta-core 0.4", "sculta-core 0.2.1", "Blender", "Blender"])}, "accessors": [], "bufferViews": [], "meshes": [], "nodes": []}
        if r.random() < 0.3:
            self.json["asset"]["extras"] = {"sculta_yup": r.random() < 0.7}

    def view(self, data, stride=None):
        while len(self.bin) % 4:
            self.bin.append(0)
        v = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if stride:
            v["byteStride"] = stride
        if v["byteOffset"] == 0 and self.r.random() < 0.5:
            del v["byteOffset"]
        self.bin += data
        self.json["bufferViews"].append(v)
        return len(self.json["bufferViews"]) - 1

    def accessor(self, rows, kind, shape=None, normalized=False):
        code, top = KINDS[kind]
        lanes = len(rows[0]) if rows else 1
        whole = lambda x: int(x) if top is None else max(-top - 1 if code in "bh" else 0, min(top, round(x * top) if normalized else int(x)))
        put = [[x if kind == 5126 else whole(x) for x in row] for row in rows]
        size = struct.calcsize("<" + code) * lanes
        gap = self.r.choice([0, 0, 0, 4, 8]) if lanes > 1 else 0
        lead = self.r.choice([0, 0, 4])
        data = b"\0" * lead + b"".join(struct.pack(f"<{lanes}{code}", *row) + b"\0" * gap for row in put)
        a = {"bufferView": self.view(data, size + gap if gap else None), "componentType": kind, "count": len(rows), "type": shape or {1: "SCALAR", 2: "VEC2", 3: "VEC3", 4: "VEC4"}[lanes]}
        if lead:
            a["byteOffset"] = lead
        if normalized:
            a["normalized"] = True
        self.json["accessors"].append(a)
        return len(self.json["accessors"]) - 1


def texture(d):
    r, j = d.r, d.json
    images = j.setdefault("images", [])
    if len(images) < 2:
        data = r.choice([png(r), png(r), b"\xff\xd8\xff\xe0fake", b"GIF89a"])
        image = {"bufferView": d.view(data), "mimeType": "image/png"} if r.random() < 0.8 else {"uri": "data:image/png;base64," + base64.b64encode(data).decode()}
        if r.random() < 0.5:
            image["name"] = r.choice(["wood", "a b", ""])
        images.append(image)
    textures = j.setdefault("textures", [])
    textures.append({"source": r.randrange(len(images))})
    if r.random() < 0.4:
        samplers = j.setdefault("samplers", [])
        samplers.append({k: r.choice([9728, 9729, 10497, 33071]) for k in ("magFilter", "minFilter", "wrapS", "wrapT") if r.random() < 0.6})
        textures[-1]["sampler"] = r.randrange(len(samplers))
    info = {"index": len(textures) - 1}
    if r.random() < 0.2:
        info["texCoord"] = r.choice([0, 1])
    if r.random() < 0.4:
        move = {k: v for k, v in (("offset", [0.25, 0.5]), ("scale", [2, 0.5]), ("rotation", 0.7), ("texCoord", 0)) if r.random() < 0.5}
        info["extensions"] = {"KHR_texture_transform": move}
    return info


def material(d):
    r = d.r
    m = {}
    if r.random() < 0.8:
        m["name"] = r.choice(["steel", "glass", "paint"])
    base = m["pbrMetallicRoughness"] = {}
    if r.random() < 0.8:
        base["baseColorFactor"] = [round(r.random(), 3) for _ in range(r.choice([3, 4, 4, 4]))]
    for key, where in (("metallicFactor", base), ("roughnessFactor", base)):
        if r.random() < 0.6:
            where[key] = round(r.random(), 2)
    if r.random() < 0.4:
        base["baseColorTexture"] = texture(d)
    if r.random() < 0.3:
        m["emissiveTexture"] = texture(d)
    if r.random() < 0.3:
        m["emissiveFactor"] = [round(r.random(), 2) for _ in range(3)]
    if r.random() < 0.4:
        m["alphaMode"] = r.choice(["BLEND", "MASK", "OPAQUE"])
    if r.random() < 0.2:
        m["doubleSided"] = True
    for key in ("normalTexture", "occlusionTexture"):
        if r.random() < 0.1:
            m[key] = {"index": 0}
    if r.random() < 0.1:
        base["metallicRoughnessTexture"] = {"index": 0}
    extensions = {"KHR_materials_emissive_strength": {"emissiveStrength": 3}, "KHR_materials_transmission": {"transmissionFactor": 0.5}, "KHR_materials_ior": {"ior": 1.33}}
    chosen = {k: v for k, v in extensions.items() if r.random() < 0.15}
    if chosen:
        m["extensions"] = chosen
    return m


def primitive(d):
    r = d.r
    pts, tris = shape(r)
    if r.random() < 0.15:
        # Whole numbers, as KHR_mesh_quantization stores places.
        normalized = r.random() < 0.5
        kind = r.choice([5120, 5121, 5122, 5123])
        scale = 1 / 2.5 if normalized else 40
        places = d.accessor([[c * scale for c in p] for p in pts], kind, normalized=normalized)
    else:
        places = d.accessor([list(p) for p in pts], 5126)
    p = {"attributes": {"POSITION": places}}
    if r.random() < 0.5:
        kind = r.choice([5121, 5123, 5126])
        lanes = r.choice([3, 4])
        p["attributes"]["COLOR_0"] = d.accessor([[round(r.random(), 2) for _ in range(lanes)] for _ in pts], kind, normalized=kind != 5126)
    for i in range(2):
        if r.random() < (0.6, 0.1)[i]:
            kind = r.choice([5126, 5126, 5121, 5123])
            p["attributes"][f"TEXCOORD_{i}"] = d.accessor([[round(r.random(), 2) for _ in range(2)] for _ in pts], kind, normalized=kind != 5126)
    flat = [i for t in tris for i in t]
    if flat != list(range(len(pts))) or r.random() < 0.5:
        kind = r.choice([5121, 5123, 5125] if len(pts) < 256 else [5123, 5125])
        p["indices"] = d.accessor([[i] for i in flat], kind)
    if r.random() < 0.08:
        p["mode"] = 5
    elif r.random() < 0.3:
        p["mode"] = r.choice([4, 4, 4, 1])
    if r.random() < 0.3:
        extras = p["extras"] = {}
        if r.random() < 0.6:
            extras["quad_tris"] = [[r.choice([0, 0, 2, 4]), r.randint(0, len(tris) // 2)]]
        if r.random() < 0.5:
            extras["quad_pairs"] = [[r.randrange(len(tris)), r.randrange(len(tris))] for _ in range(3)]
        if r.random() < 0.5:
            extras["sculta_tri_surfaces"] = [[r.randint(0, 6), r.randint(-3, 3)] for _ in range(4)]
    return p


def surfaces(r):
    way = lambda: r.choice([[0, 0, 1], [0, 1, 0], [1, 0, 0], [0.6, 0, 0.8], [0, 0, 0]])
    spot = lambda: [round(r.uniform(-1, 1), 2) for _ in range(3)]
    return [r.choice([
        lambda: {"k": "plane", "o": spot(), "n": way(), "x": way()},
        lambda: {"k": "cyl", "o": spot(), "a": way(), "x": way(), "r": 0.5},
        lambda: {"k": "cone", "o": spot(), "a": way(), "r": 0.5, "sa": 0.3},
        lambda: {"k": "sphere", "c": spot(), "r": 1.0},
        lambda: {"k": "torus", "c": spot(), "a": way(), "r": 1.0, "r2": 0.25},
        lambda: {"k": "blob"},
    ])() for _ in range(r.randint(1, 4))]


def place(r, node):
    if r.random() < 0.2:
        a = r.uniform(0, 6)
        k = r.choice([1, 1, 2, -1])
        node["matrix"] = [math.cos(a) * k, math.sin(a) * k, 0, 0, -math.sin(a), math.cos(a), 0, 0, 0, 0, r.choice([1, 1, 0.5]), 0, round(r.uniform(-3, 3), 2), 1, 2, 1]
        return
    if r.random() < 0.6:
        node["translation"] = [round(r.uniform(-3, 3), 2) for _ in range(3)]
    if r.random() < 0.4:
        a = r.choice([math.pi / 2, math.pi, 0.5])
        axis = r.randrange(3)
        node["rotation"] = [math.sin(a / 2) if i == axis else 0.0 for i in range(3)] + [math.cos(a / 2)]
    if r.random() < 0.3:
        node["scale"] = r.choice([[2, 2, 2], [1, 2, 0.5], [-1, 1, 1], [1, 1, 1]])


def document(r):
    d = Doc(r)
    j = d.json
    materials = [material(d) for _ in range(r.choice([0, 1, 2, 3]))]
    if materials:
        j["materials"] = materials
    for i in range(r.choice([1, 1, 2, 3])):
        m = {"primitives": [primitive(d) for _ in range(r.choice([1, 1, 2]))]}
        for p in m["primitives"]:
            if materials and r.random() < 0.8:
                p["material"] = r.randrange(len(materials))
        if r.random() < 0.6:
            m["name"] = f"mesh{i}"
        if r.random() < 0.3:
            m["extras"] = {"sculta_surfaces": surfaces(r)}
        j["meshes"].append(m)
    names = ["hull", "deck", "mast", "UCX_hull", "deck_LOD0", "deck_LOD1", "rig", " rig ", "a/b", ""]
    for i in range(r.randint(1, 6)):
        node = {}
        if r.random() < 0.85:
            node["name"] = r.choice(names)
        if r.random() < 0.7:
            node["mesh"] = r.randrange(len(j["meshes"]))
            if r.random() < 0.1:
                n = r.randint(1, 3)
                at = {"TRANSLATION": d.accessor([[round(r.uniform(-5, 5), 1) for _ in range(3)] for _ in range(n)], 5126)}
                if r.random() < 0.5:
                    at["ROTATION"] = d.accessor([[0, 0, 0.6, 0.8] for _ in range(n)], r.choice([5126, 5122, 5120]), normalized=True)
                    if j["accessors"][-1]["componentType"] == 5126:
                        del j["accessors"][-1]["normalized"]
                if r.random() < 0.3:
                    at["SCALE"] = d.accessor([[1, 2, 1] for _ in range(n)], 5126)
                node["extensions"] = {"EXT_mesh_gpu_instancing": {"attributes": at}}
        place(r, node)
        j["nodes"].append(node)
    # Every node goes under an earlier one or stays at the top.
    top = []
    for i in range(len(j["nodes"])):
        if i and r.random() < 0.5:
            j["nodes"][r.randrange(i)].setdefault("children", []).append(i)
        else:
            top.append(i)
    if r.random() < 0.9:
        j["scenes"] = [{"nodes": top}]
        if r.random() < 0.7:
            j["scene"] = 0
    return d


def spoil(r, j):
    """Change one value somewhere in a JSON tree."""
    at = j
    while True:
        keys = list(at) if isinstance(at, dict) else range(len(at))
        if not keys:
            return
        k = r.choice(list(keys))
        if isinstance(at[k], (dict, list)) and at[k] and r.random() < 0.85:
            at = at[k]
            continue
        if r.random() < 0.4:
            del at[k]
        else:
            at[k] = r.choice([0, 1, 7, -1, 1.5, 1e300, "x", None, True, [], {}, 2 ** 40, 2 ** 64 - 1])
        return


def glb(r):
    d = document(r)
    for _ in range(r.choice([0, 0, 0, 1, 2])):
        spoil(r, d.json)
    while len(d.bin) % 4:
        d.bin.append(0)
    if isinstance(d.json, dict):
        d.json["buffers"] = [{"byteLength": len(d.bin)}]
    text = json.dumps(d.json).encode()
    text += b" " * (-len(text) % 4)
    out = b"glTF" + struct.pack("<II", 2, 28 + len(text) + len(d.bin)) + struct.pack("<I", len(text)) + b"JSON" + text + struct.pack("<I", len(d.bin)) + b"BIN\0" + bytes(d.bin)
    if r.random() < 0.05:
        out = out[:r.randrange(len(out))]
    elif r.random() < 0.05:
        i = r.randrange(len(out))
        out = out[:i] + bytes([r.randrange(256)]) + out[i + 1:]
    return out


def gltf(r):
    d = document(r)
    d.json["buffers"] = [{"byteLength": len(d.bin), "uri": "data:application/octet-stream;base64," + base64.b64encode(bytes(d.bin)).decode()}]
    for _ in range(r.choice([0, 0, 0, 1])):
        spoil(r, d.json)
    return json.dumps(d.json, indent=r.choice([None, 2])).encode()


def obj(r):
    lines = [r.choice(["# made by hand", "# up: Y", "# up: Z", "#up: yup", "", "mtllib x.mtl", "o thing"]) for _ in range(r.randint(0, 3))]
    count = 0
    for _ in range(r.choice([1, 1, 2])):
        pts, tris = shape(r)
        digits = r.choice([3, 6, 17])
        for p in pts:
            lines.append(r.choice(["v ", "v  ", "v\t"]) + r.choice([" ", "  ", "\t"]).join(f"{c:.{digits}g}" for c in p) + r.choice(["", "", "", " 1.0", " # point", " "]))
        style = r.choice(["{0}", "{0}/1", "{0}//1", "{0}/1/1"])
        for t in tris:
            index = [i - len(pts) if r.random() < 0.05 else i + 1 + count for i in t]
            line = "f " + " ".join(style.format(i) for i in index)
            if r.random() < 0.03:
                line = line.replace(" ", " \\\n", 2)
            lines.append(line)
        if r.random() < 0.3 and len(pts) == 8:
            lines.append(f"f {count + 1} {count + 2} {count + 4} {count + 3}")
        count += len(pts)
    for _ in range(r.choice([0, 0, 0, 1])):
        i = r.randrange(len(lines))
        lines[i] = r.choice(["v 1 2", "v 1 2 x", "v 1e999 0 0", "v nan 0 0", "f 1 2 99999", "f 0 1 2", "f 1 2 a", "f 1 2", "f -900 1 2", "v\u00a01\u00a02\u20033", "f 1/2/3 2 3 \\", "v .5 5. +1", "f 99999999999999999999 1 2", "v 1_0 2 3", "l 1 2"])
    return r.choice(["\n", "\n", "\r\n", "\r"]).join(lines).encode() + r.choice([b"", b"\n", b"\xff" if r.random() < 0.2 else b"\n"])


def stl(r):
    pts, tris = shape(r)
    if r.random() < 0.5:
        head = r.choice([b"solid binary", b"made", b""]).ljust(80, b"\0")
        out = head + struct.pack("<I", len(tris)) + b"".join(struct.pack("<12fH", 0, 0, 0, *(c for i in t for c in pts[i]), 0) for t in tris)
        if r.random() < 0.1:
            out = out[:r.randrange(len(out))]
        if r.random() < 0.05:
            out = out[:96] + struct.pack("<f", float("nan")) + out[100:]
        return out
    lines = ["solid thing"]
    for t in tris:
        lines += ["facet normal 0 0 1", " outer loop"] + [f"  vertex {' '.join(f'{c:.{r.choice([6, 17])}g}' for c in pts[i])}" for i in t] + [" endloop", "endfacet"]
    lines.append("endsolid thing")
    for _ in range(r.choice([0, 0, 0, 1])):
        i = r.randrange(len(lines))
        lines[i] = r.choice(["", "VERTEX 1 2 3", "vertex 1 2", "vertex 1 2 z", "vertex inf 0 0", "endfacet", "facet", "solid", "\u00a0vertex\u00a01 2 3", "junk", "\x0bvertex 1 2 3", "endsolid"])
    return r.choice(["\n", "\r\n"]).join(lines).encode()


def damaged(r, lines, wrong):
    """The lines, sometimes with one of them replaced, removed or doubled."""
    if r.random() < 0.3:
        i = r.randrange(len(lines))
        lines[i:i + 1] = r.choice([[r.choice(wrong)], [], [lines[i]] * 2, [lines[i] + " 1"], [lines[i].rsplit(" ", 1)[0]]])
    return lines


PLY_TYPES = {"char": "b", "int8": "b", "uchar": "B", "uint8": "B", "short": "h", "int16": "h", "ushort": "H", "uint16": "H",
             "int": "i", "int32": "i", "uint": "I", "uint32": "I", "float": "f", "float32": "f", "double": "d", "float64": "d"}


def ply(r):
    """Tables with the columns in any order, colours of points or faces, and columns that nobody knows."""
    pts, tris = shape(r)
    form = r.choice(["ascii", "binary_little_endian", "binary_big_endian"])
    real, whole, short = r.choice(["float", "double", "float32", "float64"]), r.choice(["int", "uint", "int32", "uint32", "ushort", "short"]), r.choice(["uchar", "uint8", "int", "char"])
    def paint():
        kind = r.choice(["uchar", "uchar", "float", "ushort"])
        names = r.choice([["red", "green", "blue"], ["red", "green", "blue", "alpha"], ["r", "g", "b"], ["green"], ["alpha"]])
        return [(kind, n, lambda _, kind=kind: round(r.random(), 3) if kind == "float" else r.randrange(256)) for n in names]
    points = [(real, "xyz"[k], lambda i, k=k: pts[i][k]) for k in range(3)]
    if r.random() < 0.3:
        points += [(real, n, lambda _: 0.5) for n in ("nx", "ny", "nz")]
    if r.random() < 0.4:
        points += paint()
    if r.random() < 0.1:
        points.append((("uchar", "int"), "groups", lambda _: [1, 2]))
    if r.random() < 0.15:
        r.shuffle(points)
    faces = [((short, whole), r.choice(["vertex_indices", "vertex_indices", "vertex_index", "corners"]), lambda i: list(tris[i]))]
    if r.random() < 0.3:
        faces += paint()
    if r.random() < 0.15:
        faces.append((("uchar", "float"), "texcoord", lambda _: [0, 0.5, 1, 1, 0, 0]))
    if r.random() < 0.15:
        r.shuffle(faces)
    tables = [("vertex", len(pts), points), ("face", len(tris), faces)]
    if r.random() < 0.15:
        tables.insert(r.randrange(3), ("edge", 2, [("int", "vertex1", lambda i: i), (("uchar", "short"), "more", lambda i: [7] * i)]))
    head = [r.choice(["ply", "ply", "ply", "ply ", " ply"] if r.random() < 0.1 else ["ply"]), f"format {form} 1.0"]
    if r.random() < 0.4:
        head.append(r.choice(["comment made by hand", "obj_info x", "comment", ""]))
    for name, count, fields in tables:
        head.append(f"element {name} {count}")
        head += [f"property {k} {n}" if isinstance(k, str) else f"property list {k[0]} {k[1]} {n}" for k, n, _ in fields]
    head = damaged(r, head, ["format utf8 1.0", "format", "element", "element face", "element face x", "element vertex 99999999999", "element face 4294967296", "property", "property real x", "property list uchar", "property list uchar int", "property float", "end_header", "junk", "element vertex -3", "element vertex 2"]) if r.random() < 0.4 else head
    body, lines = bytearray(), []
    sign = ">" if form.endswith("big_endian") else "<"
    clip = lambda kind, x: x if PLY_TYPES[kind] in "fd" else min(max(int(x), -128 if PLY_TYPES[kind] == "b" else 0), {"b": 127, "B": 255, "h": 32767, "H": 65535}.get(PLY_TYPES[kind], 2 ** 31 - 1))
    digits = r.choice([6, 9, 17])
    for _, count, fields in tables:
        for i in range(count):
            row = []
            for kind, _, value in fields:
                found = value(i)
                kinds = [kind] if isinstance(kind, str) else [kind[0]] + [kind[1]] * len(found)
                for k, x in zip(kinds, [found] if isinstance(kind, str) else [len(found)] + found):
                    x = clip(k, x)
                    row.append(f"{x:.{digits}g}" if isinstance(x, float) else str(x))
                    body += struct.pack(sign + PLY_TYPES[k], x)
            lines.append(" ".join(row))
    end = r.choice(["\n", "\n", "\n", "\r\n"])
    text = end.join(head + ["end_header"]) + end
    if form == "ascii":
        lines = damaged(r, lines, ["", "1 2", "nan 0 0", "1e999 0 0", "3 0 1 99999", "3 0 1 -1", "3 0 1 1.5", "x y z", "0", "-1 2", "2 0 1", "4 0 1 2"])
        return (text + end.join(lines)).encode() + r.choice([b"", b"\n", b"\n", b"\xff" if r.random() < 0.2 else b" "])
    if r.random() < 0.1:
        body = body[:r.randrange(len(body))]
    elif r.random() < 0.1:
        at = r.randrange(len(body))
        body[at:at + 4] = r.choice([b"\xff\xff\xff\xff", b"\0\0\xc0\x7f", b"\x7f\xc0\0\0", b"\0\0\0\0"])
    return text.encode() + bytes(body)


def off(r):
    pts, tris = shape(r)
    kind = r.choice(["", "", "", "C", "C", "N", "CN", "4", "C4", "ST", "4N"])
    digits = r.choice([6, 9, 17])
    style = r.choice(["whole", "parts", "mixed"])
    def paint():
        n = r.choice([3, 4])
        if style == "whole" or style == "mixed" and r.random() < 0.5:
            return [str(r.randrange(256)) for _ in range(n)]
        return [f"{r.random():.3f}" for _ in range(n)]
    lines = []
    for p in pts:
        h = r.choice([1, 1, 2, 0]) if "4" in kind else 1
        row = [f"{c * (h or 1):.{digits}g}" for c in p] + ([str(h)] if "4" in kind else [])
        lines.append(" ".join(row + (["0", "0", "1"] if "N" in kind else []) + (paint() if "C" in kind and r.random() < 0.97 else [])))
    colored = r.random() < 0.3
    lines += [" ".join(["3", *map(str, t), *(paint() if colored else [])]) for t in tris]
    counts = f"{len(pts)} {len(tris)}" + r.choice([" 0", " 0", "", " x"])
    head = r.choice([[kind + "OFF", counts], [kind + "OFF", counts], [f"{kind}OFF {counts}"], [counts], ["# made by hand", kind + "OFF", "", counts + " # counts"], [kind + "OFF 5", counts]])
    lines = damaged(r, head + lines, ["", "1 2", "nan 0 0", "3 0 1 99999", "3 0 1 -1", "3 0 1 1.5", "x y z", "0", "2 0 1", "4 0 1 2 3", "OFF", "OFF BINARY", "9999999999 1 0", "3 0 1 2 0.5 0.5", "1 9999999999", "3 0 1 2 x y z"])
    return r.choice(["\n", "\n", "\r\n"]).join(lines).encode() + r.choice([b"", b"\n", b"\xff" if r.random() < 0.2 else b"\n"])


def zipped(r, files):
    """A ZIP archive, written by hand because broken ones are needed too."""
    out, table = bytearray(), bytearray()
    for name, data in files:
        method = r.choice([0, 8, 8, 8])
        press = zlib.compressobj(r.choice([1, 6, 9]), zlib.DEFLATED, -15, 8, r.choice([zlib.Z_DEFAULT_STRATEGY, zlib.Z_DEFAULT_STRATEGY, zlib.Z_FIXED, zlib.Z_HUFFMAN_ONLY]))
        packed = press.compress(data) + press.flush() if method else data
        crc, size = zlib.crc32(data), len(data)
        if r.random() < 0.02:
            crc ^= 1
        if r.random() < 0.02:
            size += r.choice([-1, 1, 2 ** 30])
        if r.random() < 0.02:
            method = r.choice([9, 12, 14])
        if r.random() < 0.03 and packed:
            at = r.randrange(len(packed))
            packed = packed[:at] + bytes([r.randrange(256)]) + packed[at + 1:]
        label, extra = name.encode(), b"\1\0\4\0abcd" if r.random() < 0.1 else b""
        late = r.random() < 0.1  # The sizes come after the data.
        sizes = struct.pack("<III", crc, len(packed), size)
        offset = len(out)
        out += struct.pack("<IHHHHH", 0x04034B50, 20, 8 if late else 0, method, 0, 33) + (bytes(12) if late else sizes) + struct.pack("<HH", len(label), len(extra)) + label + extra + packed
        if late:
            out += struct.pack("<I", 0x08074B50) + sizes
        table += struct.pack("<IHHHHHH", 0x02014B50, 20, 20, 8 if late else 0, method, 0, 33) + sizes + struct.pack("<HHHHHII", len(label), len(extra), 0, 0, 0, 0, offset) + label + extra
    note = b"a note" if r.random() < 0.1 else b""
    return bytes(out + table + struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, len(files), len(files), len(table), len(out), len(note)) + note)


def threemf(r):
    """Objects, parts made of other objects, materials of both kinds, and some models in other files."""
    prefix = r.choice(["", "", "", "m:", "core:"])
    groups = []  # For every group: the number and how many colours it has.
    out, number = [], 1
    for _ in range(r.choice([0, 0, 1, 2])):
        n = r.randint(1, 4)
        color = lambda: "#" + "".join(r.choice("0123456789abcdefABCDEF") for _ in range(r.choice([6, 8, 6, 8, 6, 8, 3])))
        if r.random() < 0.6:
            out.append(f'<basematerials id="{number}">' + "".join(f'<base name="{r.choice(["Red", "blue &amp; green", "", "Red", "&#x42;ox"])}" displaycolor="{color()}"/>' for _ in range(n)) + "</basematerials>")
        else:
            out.append(f'<m:colorgroup id="{number}">' + "".join(f'<m:color color="{color()}"/>' for _ in range(n)) + "</m:colorgroup>")
        groups.append((number, n))
        number += 1
    def look(corners):
        if not groups or r.random() < 0.4:
            return ""
        g, n = r.choice(groups)
        pick = lambda: r.randrange(n + (r.random() < 0.05))
        if not corners:
            return f' pid="{g}" pindex="{pick()}"'
        return f' pid="{g}" p1="{pick()}"' + (f' p2="{pick()}" p3="{pick()}"' if r.random() < 0.3 else "")
    def turn():
        if r.random() < 0.5:
            return ""
        a = r.choice([0, 0, math.pi / 6, math.pi / 2])
        c, s, k = math.cos(a), math.sin(a), r.choice([1, 1, 2, -1])
        m = [c * k, s, 0, -s * k, c, 0, 0, 0, 1, r.randint(-5, 5), r.randint(-5, 5), 0.5]
        text = " ".join(f"{x:.6g}" for x in m)
        return f' transform="{r.choice([text] * 90 + [text + " 1", text[:9], "a b", "", text.replace("0.5", "inf")])}"'
    def label():
        return r.choice(["", "", f' name="{r.choice(["thing", "a b", "Box", "thing", "&lt;x&gt;", "деталь", ""])}"'])
    objects = []
    for _ in range(r.choice([1, 1, 1, 2, 3])):
        pts, tris = shape(r)
        digits = r.choice([6, 9, 17])
        rows = "".join("<vertex " + " ".join(f'{n}="{c:.{digits}g}"' for n, c in zip("xyz", p)) + "/>" for p in pts)
        faces = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"{look(True)}/>' for a, b, c in tris)
        out.append(f'<object id="{number}" type="{r.choice(["model", "model", "model", "support", "other"])}"{label()}{look(False)}><mesh><vertices>{rows}</vertices><triangles>{faces}</triangles></mesh></object>')
        objects.append(number)
        number += 1
    other = r.random() < 0.15  # Some objects are in a file of their own, as slicers write them.
    for _ in range(r.choice([0, 0, 1, 2]) or other):
        where = lambda: f' p:path="{r.choice(["/", "", "/"])}{r.choice(["3D/Objects/part_1.model"] * 9 + ["3d/objects/PART_1.model", "3D/none.model"])}"' if other and r.random() < 0.7 else ""
        parts = "".join(f'<component{where()} objectid="{r.choice(objects + [number] * (r.random() < 0.05))}"{turn()}/>' for _ in range(r.randint(1, 3)))
        out.append(f'<object id="{number}"{label()}><components>{parts}</components></object>')
        objects.append(number)
        number += 1
    items = "".join(f'<item objectid="{r.choice(objects + [99] * (r.random() < 0.03))}"{turn()}{r.choice(["", "", "", " printable=\"0\""])}/>' for _ in range(r.choice([0, 1, 1, 1, 2, 3])))
    unit = r.choice(["", ' unit="millimeter"', ' unit="millimeter"', ' unit="inch"', ' unit="centimeter"', ' unit="meter"', ' unit="micron"', ' unit="foot"', ' unit="yard"'])
    space = r.choice(["", "\n", "\n  ", "<!-- a > b -->"])
    text = '<?xml version="1.0" encoding="UTF-8"?>' * (r.random() < 0.9) + space + f'<model{unit} xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">' + space + f'<metadata name="Title">a &amp; b</metadata><resources>{space.join(out)}</resources><build>{items}</build></model>'
    if prefix == "core:":
        for tag in ("model", "resources", "object", "mesh", "vertices", "vertex", "triangles", "triangle", "build", "item"):
            text = text.replace(f"<{tag} ", f"<core:{tag} ").replace(f"<{tag}>", f"<core:{tag}>").replace(f"</{tag}>", f"</core:{tag}>")
    if r.random() < 0.15:
        at = r.randrange(len(text))
        text = text[:at] + r.choice(["", "<", ">", '"', "&", "&#0;", "/", " ", "'", "&#xD800;", "-"]) + text[at + 1:]
    name = r.choice(["3D/3dmodel.model", "3D/3dmodel.model", "3D/3dmodel.model", "3d/other.model", "thing.MODEL", "3D/thing.xml"])
    files = [("[Content_Types].xml", b'<?xml version="1.0"?><Types/>')] * (r.random() < 0.8)
    if r.random() < 0.8:
        target = r.choice(["/", ""]) + r.choice([name, name, name, "3D/nowhere.model"])
        files.append(("_rels/.rels", f'<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="{target}" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'.encode()))
    files.append((name, text.encode()))
    if other:
        pts, tris = shape(r)
        rows = "".join(f'<vertex x="{x:.6g}" y="{y:.6g}" z="{z:.6g}"/>' for x, y, z in pts)
        faces = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
        files.append(("3D/Objects/part_1.model", f'<model unit="{r.choice(["millimeter", "inch"])}"><resources><object id="{r.choice(objects)}" name="far"><mesh><vertices>{rows}</vertices><triangles>{faces}</triangles></mesh></object></resources><build/></model>'.encode()))
    if r.random() < 0.1:
        r.shuffle(files)
    data = zipped(r, files)
    if r.random() < 0.04:
        data = data[:r.randrange(len(data))]
    return data


def outline(r, k=1.0, at=(0.0, 0.0)):
    """Points around `at`, at most `k` away from it."""
    n, turn = r.choice([3, 4, 4, 5, 8, 20]), r.choice([0, 0.3, r.uniform(0, 6)])
    far = [k * r.choice([1, 1, r.uniform(0.5, 1)]) for _ in range(n)]
    p = [(at[0] + d * math.cos(turn + 2 * math.pi * i / n), at[1] + d * math.sin(turn + 2 * math.pi * i / n)) for i, d in enumerate(far)]
    return p[::-1] if r.random() < 0.3 else p


def nested(r):
    """Places and sizes of outlines, some of them inside of others."""
    spots = []
    if r.random() < 0.7:
        for i in range(r.randint(1, 3)):
            at, k = (25 * i - 30, r.uniform(-5, 5)), r.choice([1, 2, 10])
            spots.append((at, k))
            for j in range(r.choice([0, 1, 1, 2])):
                spots.append(((at[0] + 0.25 * k * (2 * j - 1), at[1]), k * r.choice([0.2, 0.15])))
            if r.random() < 0.3:
                spots.append((spots[-1][0], 0.3 * spots[-1][1]))
        return spots
    for _ in range(r.randint(1, 3)):
        at, k = (r.choice([0, 3, -3, r.uniform(-5, 5)]), r.choice([0, 3, r.uniform(-5, 5)])), r.choice([1, 2, 10])
        spots.append((at, k))
        for _ in range(r.choice([0, 0, 1, 2, 3])):
            spots.append(((at[0] + 0.5 * k * r.choice([0, 0, r.uniform(-1, 1)]), at[1]), k * r.choice([0.4, 0.3, 0.1, 0.7])))
            if r.random() < 0.3:
                at, k = spots[-1]
    return spots


def dxf(r):
    """Outlines as single lines, polylines with and without arcs, circles and arcs, among other things."""
    digits = r.choice([3, 6, 6, 12])
    def groups(*pairs):
        return [line for code, value in pairs for line in (r.choice(["", " ", "  "]) + str(code), f"{value:.{digits}f}" if isinstance(value, float) else str(value))]
    def head(name):
        return groups((0, r.choice([name, name, name.lower()])), *[(8, "0"), (62, 7)][:r.choice([0, 1, 1, 2])])
    def bend():
        return [(42, r.choice([1.0, -1.0, 0.4, 0.1, -0.2, 1e-7, r.uniform(-2, 2)]))] if r.random() < 0.2 else []
    what = []
    for at, k in nested(r):
        kind = r.choice(["LINE", "LINE", "LWPOLYLINE", "LWPOLYLINE", "POLYLINE", "CIRCLE", "ARC"])
        p = outline(r, k, at)
        if kind == "LINE":
            sides = [(a, b) if r.random() < 0.8 else (b, a) for a, b in zip(p, p[1:] + p[:1])]
            r.shuffle(sides) if r.random() < 0.5 else None
            for a, b in sides[:-1] if r.random() < 0.05 else sides:
                what.append(head("LINE") + groups((10, a[0]), (20, a[1]), (30, 0.0), (11, b[0]), (21, b[1]), (31, 0.0)))
        elif kind == "LWPOLYLINE":
            closed = r.random() < 0.8
            ends = p if closed or r.random() < 0.3 else p + p[:1]
            what.append(head(kind) + groups((90, len(ends)), *[(70, r.choice([1, 129]) if closed else 0)] * (r.random() < 0.95), *[g for q in ends for g in [(10, q[0]), (20, q[1]), *bend()]]))
        elif kind == "POLYLINE":
            lines = head(kind) + groups((66, 1), (70, r.choice([1, 1, 1, 0])))
            for q in p:
                lines += head("VERTEX") + groups((10, q[0]), (20, q[1]), *bend())
            what.append(lines + (head("SEQEND") if r.random() < 0.95 else []))
        elif kind == "CIRCLE":
            what.append(head(kind) + groups((10, at[0] * 1.0), (20, at[1] * 1.0), (40, k * 1.0)))
        else:
            cut = sorted(r.uniform(0, 360) for _ in range(r.choice([2, 2, 3])))
            for a, b in zip(cut, cut[1:] + cut[:1]):
                what.append(head(kind) + groups((10, at[0] * 1.0), (20, at[1] * 1.0), (40, k * 1.0), (50, a), (51, b)))
    if r.random() < 0.3:
        what.insert(r.randrange(len(what) + 1), head(r.choice(["TEXT", "POINT", "SPLINE", "LINE"])) + groups((10, 1.0), (20, 2.0), (1, "a note")))
    lines = groups((0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1015"), (0, "ENDSEC")) if r.random() < 0.7 else []
    lines += groups((0, "SECTION"), (2, r.choice(["ENTITIES"] * 15 + ["entities", "BLOCKS"])))
    lines += [line for w in what for line in w] + groups((0, "ENDSEC"), (0, "EOF"))
    if r.random() < 0.2:
        for _ in range(r.randint(1, 3)):
            i = r.randrange(len(lines))
            lines[i:i + 1] = r.choice([[], ["x"], ["1e9"], ["nan"], ["inf"], ["-"], [""], [lines[i]] * 2, ["99999999999"], ["+10"], ["70"]])
    return r.choice(["\n", "\n", "\r\n"]).join(lines + [""] * r.choice([0, 1, 1, 2])).encode() + (b"\xff" if r.random() < 0.01 else b"")


def svg_path(r, k, at):
    """A path with all kinds of commands, which now and then crosses itself or is broken."""
    def n(x):
        return f"{x:.{r.choice([0, 2, 3, 6])}f}" if r.random() < 0.95 else f"{x:.3e}"
    gap = r.choice([" ", ",", ", "])
    def pairs(*points):
        return " ".join(n(x) + gap + n(y) for x, y in points)
    p = outline(r, k, at)
    out, last = [f"{r.choice('MMMm')}{pairs(p[0])}"], p[0]
    curvy = r.random() < 0.6
    for q in p[1:]:
        small = r.random() < 0.4
        base = last if small else (0, 0)
        def near(t):
            return (last[0] + (q[0] - last[0]) * t + r.uniform(-0.1, 0.1) * k - base[0], last[1] + (q[1] - last[1]) * t + r.uniform(-0.1, 0.1) * k - base[1])
        end = (q[0] - base[0], q[1] - base[1])
        kind = r.choice("LLCSQTA") if curvy else r.choice("LLLLHV-")
        if kind == "H":
            text, q = "H" + n(end[0]), (q[0], last[1])
        elif kind == "V":
            text, q = "V" + n(end[1]), (last[0], q[1])
        elif kind == "C":
            text = "C" + pairs(near(0.3), near(0.7), end)
        elif kind == "S" or kind == "Q":
            text = kind + pairs(near(0.5), end)
        elif kind == "A":
            size = k * r.choice([1, 0.3, 2, 0])
            text = f"A{n(size)} {n(size * r.choice([1, 1, 0.6]))} {r.choice([0, 30, -45])} " + r.choice(["{0} {1} {2}", "{0},{1},{2}", "{0}{1}{2}"]).format(r.choice([0, 0, 1]), r.choice([0, 1]), pairs(end))
        elif kind == "-":
            # More numbers go on with the last command, which was a line.
            text = ("L" if out[-1][0] not in "LlMm" or out[-1][0].islower() != small else " ") + pairs(end)
        else:
            text = kind + pairs(end)
        out.append(text.lower() if small and "e" not in text else text)
        if small and "e" in text:
            out[-1] = text[0].lower() + text[1:]
        last = q
    out.append(r.choice(["Z", "z", " Z ", ""]))
    return r.choice(["", " "]).join(out)


def svg(r):
    """Shapes, paths and groups with transforms."""
    def turn():
        one = lambda: r.choice([f"translate({r.randint(-5, 5)},{r.randint(-5, 5)})", f"translate({r.randint(-5, 5)})", f"scale({r.choice([2, 0.5, -1, 25.4])})", "scale(1 -1)", f"rotate({r.randint(-90, 90)})",
                                f"rotate({r.randint(0, 360)}, 1 2)", "matrix(1 0.2 0 1 3 4)", "skewX(20)", "matrix(1 2 3)", "ROTATE(10)", "scale()", "scale(2"][:r.choice([7, 7, 12])])
        return f' transform="{r.choice([" ", ",", ", "]).join(one() for _ in range(r.choice([1, 1, 2, 3])))}"' if r.random() < 0.3 else ""
    def shape_at(at, k):
        (x, y), kind = at, r.choice(["rect", "circle", "ellipse", "polygon", "polyline", "path", "path", "path"])
        if kind == "rect":
            return f'<rect x="{x - k:.3f}" y="{y - k:.3f}" width="{2 * k}" height="{k * r.choice([1, 2])}"{r.choice(["", " rx=\'1\'"])}{turn()}/>'
        if kind == "circle":
            return f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{k}"{turn()}/>'
        if kind == "ellipse":
            return f"<ellipse cx='{x:.3f}' cy='{y:.3f}' rx='{k}' ry='{k * r.choice([0.5, 1, 1.2])}'{turn()}></ellipse>"
        if kind == "path":
            return f'<path fill="none" d="{" ".join(svg_path(r, k * s, at) for s in ([1, 0.5] if r.random() < 0.3 else [1]))}"{turn()}/>'
        return f'<{kind} points="{r.choice([" ", ", "]).join(f"{a:.3f}{r.choice([",", " "])}{b:.3f}" for a, b in outline(r, k, at))}"{turn()}/>'
    out = ['<?xml version="1.0"?>'] * (r.random() < 0.5) + ["<!-- a < b -->"] * (r.random() < 0.2)
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"{turn() if r.random() < 0.1 else ""}>')
    depth = 0
    for at, k in nested(r):
        if r.random() < 0.3:
            out.append(f"<{r.choice(['g', 'g', 'svg:g'])}{turn()}>")
            depth += 1
        out.append(shape_at(at, k))
        if depth and r.random() < 0.4:
            out.append("</g>")
            depth -= 1
    if r.random() < 0.2:
        out.insert(r.randrange(1, len(out) + 1), r.choice(['<text x="1">a</text>', "<g/>", '<path d=""/>', '<rect width="5px" height="3"/>', '<path d="M1 1 X 3 L 2 2 3 0"/>', "<defs><circle r='1'/></defs>", '<path d="L 1 2 , 3 4 5 1 z m 5 5 l 1 0 0 1 z"/>', "</g>", '<path d="M0 0 L 4 0 L 4 4 L # 1 1"/>', '<circle r="nan"/>', '<rect width=" 4" height="4"/>']))
    text = "\n".join(out + ["</g>"] * depth + ["</svg>"])
    if r.random() < 0.1:
        at = r.randrange(len(text))
        text = text[:at] + r.choice(["", "<", "\"", "&", "1", "e", "-", "."]) + text[at + 1:]
    # A number after Z lets the reference run forever.
    return re.sub(r"([zZ][\s,]*)(?=[^A-Za-z\s,\"'<>/])", r"\1M", text).encode()


WRITERS = {"glb": glb, "gltf": gltf, "obj": obj, "stl": stl, "ply": ply, "off": off, "3mf": threemf, "dxf": dxf, "svg": svg}
