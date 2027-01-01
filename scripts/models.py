"""Random model files (GLB, glTF, OBJ, STL, PLY, OFF, 3MF, DAE, AMF, X3D, WRL, VOX, USDA, USDZ, FBX, DXF, SVG) for fuzz.py: many layouts that the formats allow, and broken ones."""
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
    if r.random() < 0.06:
        # A point far away leaves only the last bits for the volume.
        i, k = r.randrange(len(pts)), r.randrange(3)
        pts[i] = tuple(c + (n == k) * r.choice([-1, 1]) * 10.0 ** r.randint(6, 15) for n, c in enumerate(pts[i]))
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


def polygons(r):
    """Points and faces, which are not all triangles."""
    if r.random() < 0.5:
        pts, faces = shape(r)
        return pts, [list(f) for f in faces]
    x, y, z = (round(r.uniform(0.2, 2), 2) for _ in range(3))
    pts = [(x * (i & 1), y * (i >> 1 & 1), z * (i >> 2)) for i in range(8)]
    faces = [[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]]
    if r.random() < 0.3:
        n = r.randint(3, 9)
        ring = [(math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)) for i in range(n)]
        pts = [(a, b, 0.0) for a, b in ring] + [(a, b, z) for a, b in ring]
        faces = [list(range(n))[::-1], list(range(n, 2 * n))] + [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
    if r.random() < 0.15:
        faces.pop(r.randrange(len(faces)))
    if r.random() < 0.15:
        f = r.choice(faces)
        f.insert(r.randrange(len(f) + 1), r.choice(f + [99] * (r.random() < 0.2)))
    if r.random() < 0.1:
        faces.append([0, 1])
    return pts, faces


NAMES = ["Box", "Box", "part 1", "a &amp; b", "", "  ", "деталь", "&lt;x&gt;", "Box_2"]


def numbers(r, list_, digits=None):
    gap = r.choice([" ", " ", " ", "\n", ", ", "  \t"])
    words = [f"{x:.{digits or r.choice([6, 9, 17])}g}" if isinstance(x, float) else str(x) for x in list_]
    if words and r.random() < 0.03:
        words[r.randrange(len(words))] = r.choice(["x", "nan", "1e400", "-", "+2", "1.5", "-1", "0x3", ""])
    return gap.join(words)


def spoilt(r, text):
    """The text with a flaw now and then."""
    for _ in range(r.random() < 0.12):
        at = r.randrange(len(text))
        text = text[:at] + r.choice(["", "<", ">", '"', "&", "/", " ", "'", "-", "<!--", "]]>"]) + text[at + r.choice([0, 1, 1, 9]):]
    return text.encode()


def prefixed(r, text, prefix):
    return re.sub(r"<(/?)(\w)", lambda m: f"<{m[1]}{prefix}{m[2]}", text) if r.random() < 0.06 else text


def dae(r):
    """Shapes with several lists of numbers, materials, and nodes inside others."""
    out = []
    effects = r.randint(0, 3)
    color = lambda: numbers(r, [round(r.uniform(-0.1, 1.1), 3) for _ in range(r.choice([4, 4, 4, 3, 2]))])
    for i in range(effects):
        shine = f"<ambient><color>{color()}</color></ambient>" * (r.random() < 0.3)
        look = f"<diffuse><color sid=\"c\">{color()}</color></diffuse>" if r.random() < 0.9 else '<diffuse><texture texture="t"/></diffuse>'
        out.append(f'<effect id="e{i}"><profile_COMMON><technique sid="common"><phong>{shine}{look}</phong></technique></profile_COMMON></effect>')
    materials = [(f"m{i}", f"e{r.randrange(effects + 1)}") for i in range(effects)]
    out += [f'<material id="{m}" name="x"><instance_effect url="#{e}"/></material>' for m, e in materials]
    pick = lambda: r.choice([m for m, _ in materials] + ["e0", "none"])
    ids = []
    for i in range(r.choice([1, 1, 2, 3])):
        pts, faces = polygons(r)
        ids.append(f"g{i}" if r.random() < 0.95 else "g0")
        inner = ""
        lists = ["pos", "nrm"] if r.random() < 0.5 else ["pos"]
        if r.random() < 0.2:
            lists = lists[::-1]
        for s in lists:
            values = [float(c) for p in (pts if s == "pos" else [(0.0, 0.0, 1.0)] * r.choice([1, 9])) for c in p]
            inner += f'<source id="g{i}-{s}"><float_array id="g{i}-{s}-a" count="{len(values)}">{numbers(r, values)}</float_array><technique_common><accessor source="#g{i}-{s}-a" count="{len(values) // 3}" stride="3"/></technique_common></source>'
        direct = r.random() < 0.1  # The points are named by the faces, not by a list of vertices.
        if not direct:
            inner += f'<vertices id="g{i}-v"><input semantic="POSITION" source="#g{i}-pos"/></vertices>'
        cut = r.randrange(len(faces)) if r.random() < 0.2 else 0
        for group in [faces[:cut], faces[cut:]]:
            if not group:
                continue
            kind = r.choice(["triangles", "polylist", "polylist", "polygons"])
            fans = [[f[0], f[k], f[k + 1]] for f in group for k in range(1, len(f) - 1)] if kind == "triangles" else group
            at = r.choice([0, 0, 0, 1])
            extra = r.choice([0, 0, 1, 2])
            stride = max(at, extra) + 1
            corner = lambda v: [v if k == at else 0 for k in range(stride)]
            inputs = [f'<input semantic="{"POSITION" if direct else r.choice(["VERTEX"] * 9 + ["vertex"])}" source="#g{i}-{"pos" if direct else "v"}" offset="{at}"/>']
            if extra != at:
                inputs.append(f'<input semantic="NORMAL" source="#g{i}-nrm" offset="{extra}"/>')
            if r.random() < 0.3:
                inputs = inputs[::-1]
            words = lambda fs: numbers(r, [x for f in fs for v in f for x in corner(v)])
            body = "".join(inputs)
            if kind == "polylist":
                sizes = [len(f) for f in fans] + [3] * (r.random() < 0.05)
                body += f"<vcount>{numbers(r, sizes)}</vcount>"
            body += "".join(f"<p>{words([f])}</p>" for f in fans) if kind == "polygons" else f"<p>{words(fans)}</p>"
            look = f' material="{pick()}"' if r.random() < 0.6 else ""
            inner += f'<{kind}{look} count="{len(fans)}">{body}</{kind}>'
        label = f' name="{r.choice(NAMES)}"' if r.random() < 0.7 else ""
        out.append(f'<geometry id="{ids[-1]}"{label}><mesh>{inner}</mesh></geometry>')
    def move():
        k = r.choice(["matrix", "translate", "rotate", "scale", "scale"])
        v = lambda: round(r.uniform(-3, 3), 2)
        if k == "matrix":
            a, s = r.choice([0, 0.5, math.pi / 2]), r.choice([1, 1, 2, -1])
            values = [math.cos(a) * s, -math.sin(a), 0, v(), math.sin(a) * s, math.cos(a), 0, v(), 0, 0, 1, v(), 0, 0, 0, 1][:r.choice([16] * 19 + [12])]
        else:
            values = {"translate": [v(), v(), v()], "rotate": [*r.choice([(1, 0, 0), (0, 0, 1), (1, 2, 3), (0, 0, 0)]), r.choice([90, 30, -45, 12.5])], "scale": r.choice([[2, 2, 2], [0.5, 1, 3], [-1, 1, 1]])}[k]
        return f'<{k} sid="t">{numbers(r, [float(x) for x in values])}</{k}>'
    def node(depth, n=[0]):
        n[0] += 1
        inner = "".join(move() for _ in range(r.choice([0, 1, 1, 2, 3])))
        if r.random() < 0.8:
            bind = f'<bind_material><technique_common><instance_material symbol="s" target="#{pick()}"/></technique_common></bind_material>' if r.random() < 0.5 else ""
            link = f'url="#{r.choice(ids + ["g9"] * (r.random() < 0.1))}"'
            inner += f"<instance_geometry {link}>{bind}</instance_geometry>" if bind or r.random() < 0.5 else f"<instance_geometry {link}/>"
        if depth < 2:
            inner += "".join(node(depth + 1) for _ in range(r.choice([0, 0, 1, 2])))
        return f'<node id="n{n[0]}"' + (f' name="{r.choice(NAMES)}"' if r.random() < 0.7 else "") + f">{inner}</node>"
    if r.random() < 0.85:
        out.append(f'<library_visual_scenes><visual_scene id="S">{"".join(node(0) for _ in range(r.randint(1, 3)))}</visual_scene></library_visual_scenes>')
    if r.random() < 0.1:
        r.shuffle(out)
    unit = r.choice(["", '<unit name="meter" meter="1"/>', '<unit meter="0.01" name="centimeter"/>', '<unit name="mm" meter="0.001"/>', '<unit name="in" meter="0.0254"/>', '<unit meter="0.3"/>', '<unit meter="-1"/>', '<unit meter="x"/>'])
    up = r.choice(["", "<up_axis>Z_UP</up_axis>", "<up_axis>Z_UP</up_axis>", "<up_axis>Y_UP</up_axis>", "<up_axis> y_up </up_axis>", "<up_axis>X_UP</up_axis>", "<up_axis/>", "<up_axis>W</up_axis>"])
    space = r.choice(["", "\n", "<!-- a -->"])
    text = '<?xml version="1.0" encoding="utf-8"?>' + space + f'<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1"><asset>{unit}{up}</asset>{space.join(out)}<scene><instance_visual_scene url="#S"/></scene></COLLADA>'
    return spoilt(r, prefixed(r, text, "c:"))


def amf(r):
    """Objects with volumes, and colours of their own or of materials."""
    share = lambda: r.choice([f"{r.uniform(0, 1):.3f}", "1", "0", "1.5", "-0.2", "x"] if r.random() < 0.3 else ["0.25", "0.8"])
    color = lambda: "<color>" + "".join(f"<{c}>{share()}</{c}>" for c in "rgba"[:r.choice([3, 4, 4])]) + "</color>"
    out = []
    count = r.randint(0, 2)
    for i in range(count):
        out.append(f'<material id="{i + 1}"><metadata type="name">M{i}</metadata>{color() if r.random() < 0.9 else ""}</material>')
    for i in range(r.choice([1, 1, 2, 3])):
        pts, tris = shape(r)
        space = r.choice(["", "", "\n  "])
        digits = r.choice([6, 9, 17])
        point = lambda p: "<vertex><coordinates>" + "".join(f"<{n}>{space}{c:.{digits}g}{space}</{n}>" for n, c in zip("xyz", p)) + "</coordinates></vertex>"
        rows = [point(p) for p in pts]
        if r.random() < 0.04:
            k = r.randrange(len(rows))
            rows[k] = re.sub(r"<y>.*</y>", r.choice(["", "<y/>", "<y></y>", "<y>a</y>", "<y>inf</y>", "<y>1<b/>2</y>"]), rows[k], flags=re.S)
        cut = r.randrange(1, len(tris)) if r.random() < 0.3 else len(tris)
        body = ""
        for part in [tris[:cut], tris[cut:]]:
            look = f' materialid="{r.randint(1, 3)}"' if r.random() < 0.5 else ""
            faces = [f"<triangle><v1>{a}</v1><v2>{b}</v2><v3>{c}</v3></triangle>" for a, b, c in part]
            if faces and r.random() < 0.03:
                k = r.randrange(len(faces))
                faces[k] = re.sub(r"<v2>.*</v2>", r.choice(["", "<v2></v2>", "<v2>-1</v2>", "<v2>999</v2>", "<v2>1.5</v2>"]), faces[k])
            body += f"<volume{look}>{color() if r.random() < 0.3 else ''}{''.join(faces)}</volume>" if part else ""
        label = f'<metadata type="{r.choice(["name", "Name", "other"])}">{r.choice(NAMES)}</metadata>' if r.random() < 0.7 else ""
        number = f' id="{r.choice([i + 1, i + 1, 7])}"' if r.random() < 0.9 else ""
        out.append(f"<object{number}>{label}{color() if r.random() < 0.2 else ''}<mesh><vertices>{''.join(rows)}</vertices>{body}</mesh></object>")
    if r.random() < 0.2:
        out = out[count:] + out[:count]
    unit = r.choice(["", ' unit="millimeter"', ' unit="inch"', ' unit="feet"', ' unit="Meter"', ' unit="micron"', ' unit="cm"'])
    text = f'<?xml version="1.0"?>\n<amf{unit} version="1.1">{"".join(out)}</amf>'
    data = spoilt(r, prefixed(r, text, "a:"))
    if r.random() < 0.2:
        return zipped(r, [(r.choice(["thing.amf", "thing.AMF", "a/b.xml", "a.txt"]), data)] + [("readme.txt", b"hello")] * (r.random() < 0.3))
    return data


def x3d(r):
    """Shapes inside transforms and groups."""
    label = lambda: f' DEF="{r.choice(NAMES)}"' if r.random() < 0.6 else ""
    def geometry():
        pts, faces = polygons(r)
        points = f'<Coordinate point="{numbers(r, [float(c) for p in pts for c in p])}"/>'
        if r.random() < 0.05:
            points = ""
        if r.random() < 0.25:
            list_ = [v for f in faces for k in range(1, len(f) - 1) for v in (f[0], f[k], f[k + 1])]
            return f'<IndexedTriangleSet index="{numbers(r, list_)}">{points}</IndexedTriangleSet>'
        list_ = [v for f in faces for v in f + [-1]]
        return f'<IndexedFaceSet solid="true" coordIndex="{numbers(r, list_[:r.choice([-1, None])])}">{points}</IndexedFaceSet>'
    def part():
        color = numbers(r, [round(r.uniform(-0.1, 1.1), 3) for _ in range(r.choice([3, 3, 3, 3, 2]))])
        look = f'<Appearance><Material diffuseColor="{color}"{r.choice(["", "", " transparency=" + chr(34) + "0.25" + chr(34), " transparency=" + chr(34) + "x" + chr(34)])}/></Appearance>' if r.random() < 0.6 else ""
        return f"<Shape{label()}>" + (look + geometry() if r.random() < 0.9 else geometry() + look) + "</Shape>"
    def node(depth):
        inner = "".join(part() for _ in range(r.choice([0, 1, 1, 2])))
        if depth < 2:
            inner += "".join(node(depth + 1) for _ in range(r.choice([0, 0, 1, 2])))
        if r.random() < 0.3:
            return f"<Group{label()}>{inner}</Group>"
        v = lambda: round(r.uniform(-3, 3), 2)
        moves = ""
        if r.random() < 0.5:
            moves += f' translation="{numbers(r, [v(), v(), v()])}"'
        if r.random() < 0.4:
            moves += f' rotation="{numbers(r, [*r.choice([(1, 0, 0), (0, 0, 1), (1, 2, 3), (0, 0, 0)]), r.choice([1.5707963, 0.3, -2])])}"'
        if r.random() < 0.3:
            moves += f' scale="{numbers(r, r.choice([[2, 2, 2], [0.5, 1, 3], [-1, 1, 1], [2]]))}"'
        return f"<Transform{label()}{moves}>{inner}</Transform>"
    inner = "".join(r.choice([node, node, lambda d: part()])(0) for _ in range(r.randint(1, 3)))
    text = f'<?xml version="1.0" encoding="UTF-8"?>\n<X3D profile="Interchange" version="3.3"><head><meta name="a" content="b"/></head><Scene>{inner}</Scene></X3D>'
    return spoilt(r, prefixed(r, text, "x:"))


def wrl(r):
    """Shapes inside transforms and groups, with fields in any order."""
    gap = lambda: r.choice([" ", " ", "\n", "\n\t", " , ", " # a { note\n"])
    label = lambda: "DEF " + r.choice(["Box", "Box", "part_1", '"a b"', "деталь", "Shape", "{"]) + gap() if r.random() < 0.5 else ""
    v = lambda: round(r.uniform(-3, 3), 2)
    def geometry():
        pts, faces = polygons(r)
        list_ = [v for f in faces for v in f + [-1]]
        fields = [f"coord Coordinate {{ point [ {numbers(r, [float(c) for p in pts for c in p])} ] }}", f"coordIndex [{numbers(r, list_[:r.choice([-1, None])])}]"]
        fields += r.sample(["solid TRUE", "normal Normal { vector [ 0 0 1, 0 1 0 ] }", "creaseAngle 0.5", "colorIndex [ 0 1 2 -1 ]", "texCoord TextureCoordinate { point [ ] }"] if r.random() < 0.9 else ["point [ 0 0 1, 1 0 0 ]"], r.choice([0, 0, 1]))
        if r.random() < 0.3:
            r.shuffle(fields)
        return f"IndexedFaceSet{gap()}{{{gap()}{gap().join(fields)}{gap()}}}"
    def part():
        if r.random() < 0.1:
            return label() + geometry()
        color = numbers(r, [round(r.uniform(-0.1, 1.1), 3) for _ in range(r.choice([3, 3, 3, 3, 2]))])
        look = f"diffuseColor {color}" * (r.random() < 0.9) + r.choice(["", " transparency 0.25", " transparency x", " shininess 0.3", " emissiveColor 0 0 1"])
        fields = ["geometry " + (geometry() if r.random() < 0.9 else r.choice(["Box { size 1 1 1 }", "NULL", "USE Box"]))]
        if r.random() < 0.7:
            fields.append(f"appearance Appearance {{ material {r.choice(['', '', 'DEF M '])}Material {{ {look} }} }}")
        if r.random() < 0.5:
            r.shuffle(fields)
        return label() + f"Shape {{{gap()}{gap().join(fields)}{gap()}}}"
    def node(depth):
        fields = []
        if r.random() < 0.5:
            fields.append(f"translation {numbers(r, [v(), v(), v()][:r.choice([3] * 19 + [2])])}")
        if r.random() < 0.4:
            fields.append(f"rotation {numbers(r, [*r.choice([(1, 0, 0), (0, 0, 1), (1, 2, 3), (0, 0, 0)]), r.choice([1.5707963, 0.3, -2])])}")
        if r.random() < 0.3:
            fields.append(f"scale {numbers(r, r.choice([[2, 2, 2], [0.5, 1, 3], [-1, 1, 1], [2]]))}")
        if r.random() < 0.1:
            fields.append(r.choice(["bboxSize 1 1 1", "center 0 0 1", "children [ ]", "children NULL", "name { a [ b }"]))
        inner = [part() for _ in range(r.choice([0, 1, 1, 2]))]
        if depth < 3:
            inner += [node(depth + 1) for _ in range(r.choice([0, 0, 1, 2]))]
        fields.append("children " + (inner[0] if len(inner) == 1 and r.random() < 0.5 else f"[ {gap().join(inner)} ]"))
        if r.random() < 0.2:
            r.shuffle(fields)
        return label() + f"{r.choice(['Transform', 'Transform', 'Group'])} {{{gap()}{gap().join(fields)}{gap()}}}"
    nodes = [r.choice([node, node, lambda d: part()])(0) for _ in range(r.randint(1, 3))]
    nodes += r.sample(['WorldInfo { title "a { b" info [ "x" ] }', "Viewpoint { position 0 0 5 }", "PROTO Thing [ ] { Shape { } }", 'NavigationInfo { type "EXAMINE\\"}" }', "DEF X"], r.choice([0, 0, 1, 2]))
    if r.random() < 0.3:
        r.shuffle(nodes)
    return spoilt(r, r.choice(["#VRML V2.0 utf8\n"] * 9 + [""]) + gap().join(nodes) + "\n")


def vox(r):
    """Models of MagicaVoxel: blobs, boxes and loose voxels, with and without a palette."""
    chunk = lambda name, data, inner=b"": name + struct.pack("<II", len(data), len(inner)) + data + inner
    inner = b""
    for _ in range(r.choice([1, 1, 1, 2, 3])):
        size = [r.randint(1, 12) for _ in range(3)]
        cells = [(x, y, z) for x in range(size[0]) for y in range(size[1]) for z in range(size[2])]
        way = r.random()
        if way < 0.4:
            cells = [c for c in cells if sum((c[k] + 0.5 - size[k] / 2) ** 2 / (size[k] / 2) ** 2 for k in range(3)) <= 1]
        elif way < 0.7:
            cells = r.sample(cells, r.randint(0, len(cells)))
        if r.random() < 0.2:
            cells = [tuple(c[k] + 255 - (size[k] - 1) for k in range(3)) for c in cells]
        if cells and r.random() < 0.1:
            cells.append(r.choice(cells))
        colors = [r.randrange(256) for _ in range(r.choice([1, 2, 5]))]
        data = struct.pack("<I", len(cells) + (r.random() < 0.02)) + b"".join(bytes([*c, r.choice(colors)]) for c in cells)
        inner += chunk(b"SIZE", struct.pack("<III", *size)) + chunk(b"XYZI", data)
    if r.random() < 0.6:
        inner += chunk(b"RGBA", bytes(r.randrange(256) for _ in range(r.choice([1024] * 9 + [1000]))))
    if r.random() < 0.3:
        inner = chunk(b"PACK", struct.pack("<I", 1)) + inner + chunk(r.choice([b"nTRN", b"MATL"]), bytes(r.randrange(20)))
    data = b"VOX " + struct.pack("<I", r.choice([150, 150, 200])) + (chunk(b"MAIN", b"", inner) if r.random() < 0.95 else inner)
    if r.random() < 0.06:
        at = r.randrange(len(data))
        data = r.choice([data[:at], data[:at] + bytes([r.randrange(256)]) + data[at + 1:]])
    return data


def usda(r):
    """Meshes inside transforms and other meshes, with steps of placement in any order."""
    v = lambda: round(r.uniform(-3, 3), 2)
    triple = lambda t: "(" + ", ".join(str(x) for x in t) + ")"
    def moves():
        """Lines that place a thing."""
        ops = []
        for _ in range(r.choice([0, 0, 1, 1, 2, 3])):
            k = r.choice(["translate", "translate", "rotateXYZ", "rotateX", "rotateY", "rotateZ", "scale", "transform", "rotateZYX"])
            tail = r.choice(["", "", "", ":pivot", ":a:b"])
            if k == "transform":
                a, s = r.choice([0, 0.5, math.pi / 2]), r.choice([1, 2, -1])
                c, d = math.cos(a), math.sin(a)
                value = "( " + ", ".join(triple(row) for row in [(c * s, d * s, 0, 0), (-d, c, 0, 0), (0, 0, 1, 0), (v(), v(), v(), 1)][:r.choice([4] * 9 + [3])]) + " )"
            elif k in ("rotateX", "rotateY", "rotateZ"):
                value = str(r.choice([90, 30, -45.5]))
            else:
                value = triple({"translate": [v(), v(), v()], "scale": r.choice([[2, 2, 2], [0.5, 1, 3], [-1, 1, 1]])}.get(k, [r.choice([0, 30, 90]), r.choice([0, -20]), r.choice([0, 45])]))
            ops.append((f"xformOp:{k}{tail}", value))
        kind = lambda o: "double3" if "translate" in o else "matrix4d" if "transform" in o else "float"
        lines = [f"{kind(o)} {o} ={r.choice([' ', '', '  '])}{x}" for o, x in ops]
        if r.random() < 0.7:
            names = [o for o, _ in ops] + [f"!invert!{o}" for o, _ in ops[:1] if r.random() < 0.1]
            if r.random() < 0.2:
                r.shuffle(names)
            lines.append("uniform token[] xformOpOrder = [" + ", ".join(f'"{n}"' for n in names) + "]")
        if r.random() < 0.3:
            r.shuffle(lines)
        return lines
    def block(head, lines, inner, depth):
        pad = "    " * depth
        body = "".join(f"{pad}    {x}{r.choice(['', '', ';'])}\n" for x in lines) + "".join(inner)
        extra = r.choice(["", "", "", ' (\n    prepend apiSchemas = ["MaterialBindingAPI"]\n)', ' ( kind = "component" )'])
        return f"{pad}{head}{extra}\n{pad}{{\n{body}{pad}}}\n"
    label = lambda: r.choice(["Box", "Box", "part_1", "a b", "", "Box_2", "деталь", "def x"])
    def mesh(depth):
        pts, faces = polygons(r)
        digits = r.choice([6, 9, 17])
        points = ", ".join("(" + ", ".join(f"{float(c):.{digits}g}" for c in p) + ")" for p in pts)
        corners = [i for f in faces for i in f]
        if r.random() < 0.04:
            corners[r.randrange(len(corners))] = r.choice([-1, 99, 1.5])
        if r.random() < 0.03:
            corners.pop()
        lines = [f"point3f[] points = [{points}]", f"int[] faceVertexCounts = [{', '.join(str(len(f)) for f in faces)}]", f"int[] faceVertexIndices = [{', '.join(map(str, corners))}]"]
        lines += r.sample(['uniform token subdivisionScheme = "none"', "normal3f[] normals = [(0, 0, 1)]", "float3[] extent = [(0, 0, 0), (1, 1, 1)]", "point3f[] points.timeSamples = { 0: [(0, 0, 0)], }", "rel material:binding = </Looks/A>", 'string note = "a { b # c"', "# point3f[] points = [(1, 2, 3)]"], r.choice([0, 1, 2]))
        if r.random() < 0.5:
            lines.append(f"color3f[] primvars:displayColor = [{', '.join(triple([round(r.uniform(-0.1, 1.1), 3) for _ in range(3)]) for _ in range(r.choice([1, 1, 2, 0])))}]" + r.choice(["", ' ( interpolation = "constant" )']))
            if r.random() < 0.4:
                lines.append(f"float[] primvars:displayOpacity = [{r.choice(['0.5', '1', '', '2', '0'])}]")
        if r.random() < 0.05:
            lines.pop(r.randrange(3))
        lines += moves()
        if r.random() < 0.3:
            r.shuffle(lines)
        inner = [r.choice([mesh, thing, look])(depth + 1) for _ in range(r.choice([0] * 8 + [1, 2]))] if depth < 3 else []
        return block(f'{r.choice(["def"] * 9 + ["over"])} Mesh "{label()}"', lines, inner, depth)
    def look(depth):
        return block('def Material "A"', ["token outputs:surface.connect = </Looks/A/S.outputs:surface>"], [block('def Shader "S"', ['uniform token info:id = "UsdPreviewSurface"', "color3f inputs:diffuseColor = (0.5, 0.1, 0.1)"], [], depth + 1)], depth)
    def thing(depth):
        inner = [r.choice([mesh, mesh, thing, look])(depth + 1) for _ in range(r.choice([1, 1, 2, 3] if depth < 2 else [0, 1]))] if depth < 4 else []
        head = r.choice(["def Xform", "def Xform", "def Xform", "def Scope", "over", "def", "class"])
        return block(f'{head} "{label()}"', moves(), inner, depth)
    settings = r.sample(["metersPerUnit = " + r.choice(["0.01", "1", "0.001", "0.0254", "-1", "x", "1e-6", "0.3"]), "upAxis = " + r.choice(['"Y"', '"Z"', '"Z"', '"z"', '"X"', "Z"]), 'defaultPrim = "Box"', 'doc = """two ( lines\n    "here" """', 'customLayerData = { string a = "b" }'], r.randint(0, 4))
    head = "(\n" + "".join(f"    {s}\n" for s in settings) + ")\n" if r.random() < 0.9 else ""
    text = r.choice(["#usda 1.0\n"] * 19 + ["#sdf 1.4\n", "\n  #usda 1.0\n", "\ufeff#usda 1.0\n"]) + head + "\n" + "".join(r.choice([mesh, thing, thing])(0) for _ in range(r.randint(1, 3)))
    return spoilt(r, text)


def usdz(r):
    files = [(r.choice(["scene.usda", "scene.usda", "Scene.USDA", "a/b.usda"]), usda(r))]
    if r.random() < 0.1:
        files[0] = (r.choice(["scene.usdc", "scene.usd", "picture.png"]), files[0][1])
    if r.random() < 0.3:
        files.insert(r.randrange(2), r.choice([("0/picture.png", b"png"), ("other.usdc", b"PXR-USDC"), ("second.usda", usda(r))]))
    return zipped(r, files)


def fbx_bytes(r, nodes, version):
    """A binary file of nodes, each with a name, values and children."""
    wide = version >= 7500
    size = lambda *n: struct.pack("<QQQ" if wide else "<III", *n)
    def value(v):
        if isinstance(v, str):
            b = v.encode() if r.random() < 0.98 else v.encode() + r.choice([b"\xff", b"\xe2\x82", b"\xf0\x9f\x98x"])
            return b"S" + struct.pack("<I", len(b)) + b
        if isinstance(v, bytes):
            return b"R" + struct.pack("<I", len(v)) + v
        if isinstance(v, bool):
            return b"C" + bytes([v])
        if isinstance(v, int):
            return b"L" + struct.pack("<q", v) if abs(v) > 30000 or r.random() < 0.5 else r.choice([b"I" + struct.pack("<i", v), b"Y" + struct.pack("<h", v)])
        if isinstance(v, float):
            return b"D" + struct.pack("<d", v) if r.random() < 0.8 else b"F" + struct.pack("<f", v)
        kind = "i" if all(isinstance(x, int) for x in v) else r.choice("dddf") if max(map(abs, v)) < 1e38 else "d"
        data = struct.pack(f"<{len(v)}{kind}", *v)
        packing = r.choice([0, 1, 1])
        body = zlib.compress(data) if packing else data
        if r.random() < 0.01:
            body = body[:-2] + b"ab"
        return kind.encode() + struct.pack("<III", len(v) + (r.random() < 0.005), packing if r.random() < 0.995 else 2, len(body)) + body
    empty = bytes(25 if wide else 13)
    def put(node, at):
        name, values, children = node
        body = b"".join(map(value, values))
        head = (25 if wide else 13) + len(name)
        inner, here = b"", at + head + len(body)
        for c in children:
            b = put(c, here)
            inner, here = inner + b, here + len(b)
        if children or r.random() < 0.1:
            inner, here = inner + empty, here + len(empty)
        return size(here, len(values), len(body)) + bytes([len(name)]) + name.encode() + body + inner
    out = b"Kaydara FBX Binary  \x00\x1a\x00" + struct.pack("<I", version)
    for n in nodes:
        out += put(n, len(out))
    return out + empty + bytes(r.choice([0, 160]))


def fbx_text(r, nodes):
    """The same as text."""
    def value(v):
        if isinstance(v, str):
            return f'"{v}"'
        return repr(int(v)) if isinstance(v, (bool, int)) else f"{v:.{r.choice([6, 9, 17])}g}" if isinstance(v, float) else '"raw"'
    def put(node, pad):
        name, values, children = node
        if len(values) == 1 and isinstance(values[0], list):
            if r.random() < 0.03:
                return f"{pad}{name}: {','.join(map(value, values[0]))}\n"
            return f"{pad}{name}: *{len(values[0])} {{\n{pad}\ta: {r.choice([',', ', ', ',' + chr(10)]).join(map(value, values[0]))}\n{pad}}}\n"
        inner = f" {{{r.choice(['', '  ; note: a'])}\n" + "".join(put(c, pad + "\t") for c in children) + pad + "}" if children or r.random() < 0.1 else ""
        return f"{pad}{name}: {', '.join(map(value, values))}{inner}\n"
    return spoilt(r, r.choice(["; FBX 7.4.0 project file\n", "", "; a { b\n\n"]) + "".join(put(n, "") for n in nodes))


def fbx(r):
    """Shapes that models show, models around others, and materials."""
    is_text = r.random() < 0.45
    v = lambda: round(r.uniform(-3, 3), 2)
    name = lambda kind: (lambda n: f"{kind}::{n}" if is_text else f"{n}\0\x01{kind}" if r.random() < 0.95 else n)(r.choice(["Box", "Box", "part 1", "", "a::b", "деталь", "Box_2"]))
    setting = lambda n, kind, *x: ("P", [n, kind, "", "A", *x], [])
    numbers_ = iter(r.sample(range(1, 10 ** r.choice([3, 6, 12])), 60))
    nodes, objects, links = [], [], []
    known = [setting("UnitScaleFactor", "double", r.choice([1.0, 1.0, 100.0, 2.54, 0.1, -1.0, 30.48])), setting("UpAxis", "int", r.choice([1, 1, 2, 2, 0, -1])), setting("FrontAxis", "int", 2)]
    r.shuffle(known)
    nodes.append(("FBXHeaderExtension", [], [("FBXVersion", [7400], []), ("Creator", ["test"], [])]))
    if r.random() < 0.9:
        nodes.append(("GlobalSettings", [], [("Version", [1000], []), (r.choice(["Properties70"] * 9 + ["Properties60"]), [], known[:r.randint(1, 3)])]))
    shapes, models_, looks = [], [], []
    for _ in range(r.choice([1, 1, 2, 3])):
        pts, faces = polygons(r)
        k = next(numbers_) if r.random() < 0.95 else r.choice(shapes or [5])
        corners = [i for f in faces for i in f[:-1] + [-1 - f[-1]]]
        if r.random() < 0.04:
            corners = corners[:-1]
        points = [float(c) for p in pts for c in p]
        if r.random() < 0.01:
            points[r.randrange(len(points))] = r.choice([float("inf"), 1e300])
        inner = [("Vertices", [points], []), ("PolygonVertexIndex", [corners], []), ("Edges", [[0, 1, 2]], []), ("LayerElementNormal", [0], [("Normals", [[0.0, 0.0, 1.0]], [])])]
        if r.random() < 0.2:
            r.shuffle(inner)
        if r.random() < 0.04:
            inner.pop(0)
        head = [k, name("Geometry"), "Mesh"] if r.random() < 0.95 else [name("Geometry"), "Mesh"]
        objects.append(("Geometry", head, inner))
        shapes.append(k)
    for _ in range(r.choice([0, 1, 2, 3, 4])):
        k = next(numbers_)
        t = []
        if r.random() < 0.7:
            t.append(setting("Lcl Translation", "Lcl Translation", v(), v(), v()))
        if r.random() < 0.5:
            t.append(setting("Lcl Rotation", "Lcl Rotation", *(float(r.choice([0, 30, 90, -45])) for _ in range(3))))
        if r.random() < 0.2:
            t.append(setting("PreRotation", "Vector3D", -90.0, 0.0, r.choice([0.0, 10.0])))
        if r.random() < 0.4:
            t.append(setting("Lcl Scaling", "Lcl Scaling", *r.choice([(2.0, 2.0, 2.0), (100, 100, 100), (0.5, 1.0, 3.0), (-1.0, 1.0, 1.0), (1.0, 1.0)])))
        t.append(setting("InheritType", "enum", 1))
        objects.append(("Model", [k, name("Model"), "Mesh"], [("Version", [232], []), ("Properties70", [], t)]))
        models_.append(k)
    for _ in range(r.choice([0, 1, 2])):
        k = next(numbers_)
        share = lambda: round(r.uniform(-0.1, 1.1), 3)
        t = [setting(r.choice(["DiffuseColor", "Diffuse"]), "Color", share(), share(), share())] if r.random() < 0.9 else []
        t += r.sample([setting("Opacity", "double", share()), setting("TransparencyFactor", "double", share()), setting("Shininess", "double", 20.0)], r.choice([0, 0, 1, 2]))
        objects.append(("Material", [k, name("Material"), ""], [("Properties70", [], t)]))
        looks.append(k)
    if r.random() < 0.2:
        r.shuffle(objects)
    nodes.append(("Objects", [], objects))
    link = lambda a, b: links.append((r.choice(["C"] * 9 + ["Connect"]), [r.choice(["OO"] * 19 + ["OP"]), a, b], []))
    for a in shapes:
        for b in r.sample(models_, min(len(models_), r.choice([0, 1, 1, 1, 2]))):
            link(a, b)
    for a in models_:
        link(a, r.choice([0, 0, *models_]))
    for a in looks:
        for b in r.sample(models_, min(len(models_), r.choice([1, 1, 2]))):
            link(a, b)
    if r.random() < 0.3:
        r.shuffle(links)
    nodes.append(("Connections", [], links))
    if is_text:
        return fbx_text(r, nodes)
    data = fbx_bytes(r, nodes, r.choice([7300, 7400, 7400, 7500, 7700]))
    if r.random() < 0.08:
        at = r.randrange(len(data))
        data = r.choice([data[:at], data[:at] + bytes([r.randrange(256)]) + data[at + 1:]])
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


WRITERS = {"glb": glb, "gltf": gltf, "obj": obj, "stl": stl, "ply": ply, "off": off, "3mf": threemf, "dae": dae, "amf": amf, "x3d": x3d, "wrl": wrl, "vox": vox, "usda": usda, "usdz": usdz, "fbx": fbx, "dxf": dxf, "svg": svg}
