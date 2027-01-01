"""Random model files (GLB, glTF, OBJ, STL) for fuzz.py: many layouts that the formats allow, and broken ones."""
import base64
import json
import math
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


WRITERS = {"glb": glb, "gltf": gltf, "obj": obj, "stl": stl}
