"""Semantic diff of two .i3d (+ .i3d.shapes) files.

    mayapy compare_i3d.py original.i3d roundtrip.i3d [--game D:/.../Farming Simulator 25]

Compares scene tree (order, tags, names, attributes, transforms), materials (by
name, textures by resolved file path), user attributes and geometry (triangle
corner multiset incl. normals/UVs/colours/skin and per-face material).
nodeId/shapeId/materialId/fileId numbering is ignored.
"""
import argparse
import collections
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "modules", "giants_i3d_importer", "scripts"))

from giants_i3d_importer import i3d_document, i3d_shapes_reader, i3d_shapes_models  # noqa: E402

POS_TOL = 1e-3
VERBOSE = "--verbose" in sys.argv
NRM_DEC = 2
UV_DEC = 4
FLOAT_TOL = 1e-3

sys.path.insert(0, HERE)
import test_config  # noqa: E402
GAME = test_config.GAME_PATH


def load(path):
    doc = i3d_document.I3DDocument(path)
    shapes = {}
    sp = doc.shapes_path()
    if sp and os.path.isfile(sp):
        sf = i3d_shapes_reader.read_shapes_file(sp)
        for e in sf.entities:
            if e.entity_type.name == "SHAPE":
                s = i3d_shapes_models.parse_shape_entity(e, sf.header.version)
                shapes[s.id] = s
            elif e.entity_type.name in ("SPLINE", "SPLINE_L"):
                s = i3d_shapes_models.parse_spline_entity(e, sf.header.version)
                shapes[s.id] = s
    return doc, shapes


def norm_file(doc, filename, game):
    if filename is None:
        return None
    if filename.startswith("$"):
        p = os.path.join(game, filename[1:])
    elif os.path.isabs(filename):
        p = filename
    else:
        p = os.path.join(doc.dir, filename)
    p = os.path.normcase(os.path.normpath(p))
    p = os.path.splitext(p)[0]  # .png vs .dds are the same texture to the game
    g = os.path.normcase(os.path.normpath(game))
    if p.startswith(g):
        return "$" + p[len(g):].replace("\\", "/").lstrip("/")
    # Mod-local textures: compare by file name so a mod copied to another folder
    # (or a round trip exported elsewhere) still matches.
    return "mod:" + os.path.basename(p)


def rot_matrix(r):
    x, y, z = [math.radians(v) for v in r]
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    rx = [[1, 0, 0], [0, cx, sx], [0, -sx, cx]]
    ry = [[cy, 0, -sy], [0, 1, 0], [sy, 0, cy]]
    rz = [[cz, sz, 0], [-sz, cz, 0], [0, 0, 1]]

    def mul(a, b):
        return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    return mul(mul(rx, ry), rz)


class Diff(object):
    def __init__(self):
        self.items = collections.OrderedDict()

    def add(self, category, text):
        self.items.setdefault(category, []).append(text)

    def total(self):
        return sum(len(v) for v in self.items.values())


def floats(s):
    try:
        return [float(x) for x in s.replace(",", " ").split()]
    except ValueError:
        return None


def same_value(a, b):
    if a == b:
        return True
    fa, fb = floats(a), floats(b)
    if fa is not None and fb is not None and len(fa) == len(fb):
        return all(abs(x - y) <= FLOAT_TOL * max(1.0, abs(x)) for x, y in zip(fa, fb))
    try:
        return int(a, 0) == int(b, 0)
    except ValueError:
        return a.lower() == b.lower()


PHYS_KEYS = ("static", "dynamic", "kinematic", "compoundChild")


def is_physics(node):
    return any(node.attrs.get(k, "false").lower() == "true" for k in PHYS_KEYS)


def point_set(sh):
    return sorted({(round(p.x / POS_TOL), round(p.y / POS_TOL), round(p.z / POS_TOL)) for p in sh.positions})


def signed_volume(sh):
    P = sh.positions
    v = 0.0
    for t in sh.triangles:
        a, b, c = P[t.p1 - 1], P[t.p2 - 1], P[t.p3 - 1]
        v += (a.x * (b.y * c.z - b.z * c.y) - a.y * (b.x * c.z - b.z * c.x) + a.z * (b.x * c.y - b.y * c.x)) / 6.0
    return v


def cooked_problem(sh):
    """Cooked collision block: [u32 tag, u32 n][f32 margin, volume, com xyz, inertia 3x3]..."""
    import struct
    if not sh.attachments:
        return "no cooked data"
    d = sh.attachments[0].data
    if len(d) < 8 + 14 * 4:
        return None
    f = struct.unpack("<14f", d[8:8 + 56])
    if any(math.isnan(x) or math.isinf(x) for x in f):
        return "NaN/inf mass properties"
    if f[1] <= 0.0:
        return "zero volume"
    return None


def _close(x, y):
    """Corner/triangle equality with tolerance (grid units for positions)."""
    if isinstance(x, tuple) and isinstance(y, tuple):
        return len(x) == len(y) and all(_close(a, b) for a, b in zip(x, y))
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        if isinstance(x, int) and isinstance(y, int):
            return abs(x - y) <= 1          # position grid (1 mm)
        return abs(x - y) <= 0.02           # normals / uvs / colours / weights
    return x == y


def tolerant_residual(only_a, only_b):
    """Pair up leftover triangles that are equal within tolerance (rounding at
    grid boundaries); return what is really different."""
    # Bucket B by (material, coarse first-corner position) so each A triangle is
    # only compared with nearby candidates (was O(n^2): hung on large mods).
    def keys(t):
        p = t[1][0][:3]
        base = [v // 8 for v in p]   # 8 grid units = 8 mm cells
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    yield (t[0], base[0] + dx, base[1] + dy, base[2] + dz)

    buckets = collections.defaultdict(list)
    for tb in only_b.elements():
        p = tb[1][0][:3]
        buckets[(tb[0], p[0] // 8, p[1] // 8, p[2] // 8)].append(tb)
    left_a = []
    matched_b = collections.Counter()
    for ta in only_a.elements():
        found = None
        cs = ta[1]
        # Rounding at a grid boundary can change which corner sorts first, so try
        # every rotation (winding is kept).
        for rot in (cs, cs[1:] + cs[:1], cs[2:] + cs[:2]):
            tr = (ta[0], rot)
            for k in keys(tr):
                for i, tb in enumerate(buckets.get(k, ())):
                    if _close(rot, tb[1]):
                        found = (k, i)
                        break
                if found:
                    break
            if found:
                break
        if found:
            matched_b[buckets[found[0]].pop(found[1])] += 1
        else:
            left_a.append(ta)
    left_b = collections.Counter()
    for lst in buckets.values():
        left_b.update(lst)
    return collections.Counter(left_a), left_b


def material_content(doc, m):
    """Everything that defines a material's look, independent of name/ids."""
    f = lambda fid: norm_file(doc, doc.files.get(int(fid)), GAME) if fid is not None else None
    params = []
    for k, v in sorted(m.custom_parameters):
        fl = floats(v)
        params.append((k, tuple(round(x, 3) for x in fl) if fl else v))
    attrs = []
    for k, v in sorted(m.attrs.items()):
        if k in ("diffuseColor", "specularColor", "emissiveColor"):
            continue  # colour values are checked in the materials section
        if k == "customShaderId":
            attrs.append((k, f(v)))
        else:
            fl = floats(v)
            attrs.append((k, tuple(round(x, 2) for x in fl) if fl else v))
    return (tuple(attrs),
            tuple(sorted((t, f(d.get("fileId"))) for t, d in m.maps.items())),
            tuple(sorted((c.get("name"), f(c.get("fileId"))) for c in m.custom_maps)),
            tuple(params))


_canon_cache = {}


def canon(doc, mid):
    """Material identity = name without Maya's rename digits + content hash.

    Same-named materials with different textures stay distinct; Maya's
    'name1/name2' renames of the same material compare equal."""
    if mid not in doc.materials:
        return "<missing %s>" % mid
    key = (id(doc), mid)
    if key not in _canon_cache:
        m = doc.materials[mid]
        h = hash(material_content(doc, m)) & 0xffff
        _canon_cache[key] = "%s#%04x" % (maya_name(m.name).rstrip("0123456789_"), h)
    return _canon_cache[key]


def maya_name(name):
    """Name as Maya can store it ('.', spaces etc. become '_')."""
    return re.sub(r"[^A-Za-z0-9_]", "_", name)


MESH_ONLY = {"static", "dynamic", "kinematic", "compound", "compoundChild", "collision",
             "collisionFilterGroup", "collisionFilterMask", "solverIterationCount",
             "restitution", "staticFriction", "dynamicFriction", "linearDamping",
             "angularDamping", "density", "trigger"}

IGNORED_NODE_ATTRS = {"shapeId", "materialIds", "skinBindNodeIds", "referenceId"}


def compare_scene(da, db, sa, sb, diff, game):
    def node_path(doc, nid):
        n = doc.nodes_by_id.get(nid)
        return n.path() if n else "<missing %d>" % nid

    def mats(doc, n):
        return [canon(doc, m) for m in n.material_ids]

    def same_after_maya_rename(an, bn):
        a, b = maya_name(an), maya_name(bn)
        return a == b or (b.startswith(a) and b[len(a):].isdigit()) \
            or (b + "_i3d") == a or a + "_i3d" == b

    def walk(la, lb, parent_path):
        if [c.name for c in la] != [c.name for c in lb]:
            if len(la) == len(lb) and all(same_after_maya_rename(x.name, y.name) for x, y in zip(la, lb)):
                # Only Maya's renames ('.'->'_', unique sibling suffix): pair by position.
                renamed = ["%s -> %s" % (x.name, y.name) for x, y in zip(la, lb) if x.name != y.name]
                diff.add("names (Maya renames)", "%s: %s" % (parent_path or "<scene>", ", ".join(renamed)))
                for a, b in zip(la, lb):
                    compare_node(a, b)
                    walk(a.children, b.children, a.path())
                return
            diff.add("hierarchy", "%s children differ:\n      A=%s\n      B=%s"
                     % (parent_path or "<scene>", [c.name for c in la], [c.name for c in lb]))
        bmap = collections.defaultdict(list)
        for c in lb:
            bmap[c.name].append(c)
        for a in la:
            if not bmap.get(a.name):
                continue
            b = bmap[a.name].pop(0)
            compare_node(a, b)
            walk(a.children, b.children, a.path())

    def compare_node(a, b):
        p = a.path()
        if a.tag != b.tag:
            diff.add("node type", "%s: %s -> %s" % (p, a.tag, b.tag))
        for i, (va, vb) in enumerate(zip(a.translation, b.translation)):
            if abs(va - vb) > POS_TOL * max(1.0, abs(va)):
                diff.add("transform", "%s: translation %s -> %s" % (p, a.translation, b.translation))
                break
        ra, rb = rot_matrix(a.rotation), rot_matrix(b.rotation)
        if any(abs(ra[i][j] - rb[i][j]) > 1e-4 for i in range(3) for j in range(3)):
            diff.add("transform", "%s: rotation %s -> %s" % (p, a.rotation, b.rotation))
        if any(abs(x - y) > 1e-4 for x, y in zip(a.scale, b.scale)):
            diff.add("transform", "%s: scale %s -> %s" % (p, a.scale, b.scale))
        keys = (set(a.attrs) | set(b.attrs)) - IGNORED_NODE_ATTRS
        if a.tag != "Shape":
            keys -= MESH_ONLY  # GE leftovers on groups; no effect, never exported by Maya
        for k in sorted(keys):
            va, vb = a.attrs.get(k), b.attrs.get(k)
            if va is None or vb is None or not same_value(va, vb):
                diff.add("node attributes", "%s: %s %r -> %r" % (p, k, va, vb))
        if a.tag == "Shape":
            if mats(da, a) != mats(db, b) and sorted(mats(da, a)) != sorted(mats(db, b)):
                diff.add("material assignment", "%s: %s -> %s" % (p, mats(da, a), mats(db, b)))
            ba = [node_path(da, i) for i in a.skin_bind_node_ids]
            bb = [node_path(db, i) for i in b.skin_bind_node_ids]
            if sorted(ba) != sorted(bb):
                diff.add("skin binding", "%s:\n      A=%s\n      B=%s" % (p, ba, bb))
            compare_geometry(a, b, p)
        ua = sorted(da.user_attributes.get(a.node_id, []))
        ub = sorted(db.user_attributes.get(b.node_id, []))
        if ua != ub:
            diff.add("user attributes", "%s: %s -> %s" % (p, ua, ub))

    seen = set()

    def compare_geometry(a, b, p):
        key = (a.shape_id, b.shape_id)
        if key in seen:
            return
        seen.add(key)
        sha, shb = sa.get(a.shape_id), sb.get(b.shape_id)
        if sha is None or shb is None:
            if sha is not shb:
                diff.add("geometry", "%s: shape missing (A=%s B=%s)" % (p, sha is not None, shb is not None))
            return
        if isinstance(sha, i3d_shapes_models.Spline) or isinstance(shb, i3d_shapes_models.Spline):
            if type(sha) is not type(shb):
                diff.add("splines", "%s: %s -> %s" % (p, type(sha).__name__, type(shb).__name__))
                return
            ka = (sha.kind, sha.form_closed, [(round(q.x / POS_TOL), round(q.y / POS_TOL), round(q.z / POS_TOL)) for q in sha.points])
            kb = (shb.kind, shb.form_closed, [(round(q.x / POS_TOL), round(q.y / POS_TOL), round(q.z / POS_TOL)) for q in shb.points])
            if ka[:2] != kb[:2] or not _close(tuple(ka[2]), tuple(kb[2])):
                diff.add("splines", "%s: %s %s %d pts -> %s %s %d pts" % (
                    p, ka[0], "closed" if ka[1] else "open", len(ka[2]), kb[0], "closed" if kb[1] else "open", len(kb[2])))
            return
        if is_physics(a):
            # Collision meshes: physics only uses the points/volume; the triangulation
            # of planar faces may legitimately differ. Also verify the cooked data.
            pa_, pb_ = point_set(sha), point_set(shb)
            va, vb = signed_volume(sha), signed_volume(shb)
            if pa_ != pb_:
                diff.add("collision", "%s: point sets differ (%d vs %d points)" % (p, len(pa_), len(pb_)))
            if abs(va - vb) > 1e-4 * max(1.0, abs(va)):
                diff.add("collision", "%s: volume %.5f -> %.5f" % (p, va, vb))
            for lbl, sh in (("A", sha), ("B", shb)):
                why = cooked_problem(sh)
                if why:
                    diff.add("collision", "%s: cooked physics in %s broken (%s)" % (p, lbl, why))
            return
        ca = corner_signature(da, a, sha)
        cb = corner_signature(db, b, shb)
        if len(sha.triangles) != len(shb.triangles):
            diff.add("geometry", "%s: triangles %d -> %d" % (p, len(sha.triangles), len(shb.triangles)))
        only_a, only_b = tolerant_residual(ca - cb, cb - ca)
        if only_a or only_b:
            n_a, n_b = sum(only_a.values()), sum(only_b.values())
            what = classify(only_a, only_b)
            diff.add("geometry", "%s: %d/%d triangle(s) differ%s" % (p, n_a, n_b, what))
            if VERBOSE:
                for lbl, items in (("A", only_a), ("B", only_b)):
                    for k, cnt in list(items.items())[:3]:
                        diff.add("geometry", "      only %s x%d: %s %s" % (lbl, cnt, k[0], k[1]))
        for flag, label in ((lambda s: s.normals is not None, "normals"),
                            (lambda s: s.vertex_colors is not None, "vertex colours"),
                            (lambda s: s.tangents is not None, "tangents"),
                            (lambda s: sum(1 for u in s.uv_sets if u is not None), "uv set count"),
                            (lambda s: s.has_skin, "skin"),
                            (lambda s: s.generic_data is not None, "generic data")):
            if flag(sha) != flag(shb):
                diff.add("geometry", "%s: %s %r -> %r" % (p, label, flag(sha), flag(shb)))
        def slots(doc, node, sh):
            return sorted((canon(doc, m), s) for m, s in zip(node.material_ids, sh.material_slot_names))
        if slots(da, a, sha) != slots(db, b, shb):
            diff.add("material slot names", "%s: %s -> %s" % (p, slots(da, a, sha), slots(db, b, shb)))
        hb_a = sha.options_high_bits & ~0x80000000
        hb_b = shb.options_high_bits & ~0x80000000
        if hb_a != hb_b:
            diff.add("geometry", "%s: shape flags 0x%x -> 0x%x" % (p, hb_a, hb_b))

    def corner_signature(doc, node, sh):
        subs = [0] * len(sh.triangles)
        for si, s in enumerate(sh.subsets):
            for t in range(s.first_index // 3, (s.first_index + s.num_indices) // 3):
                if t < len(subs):
                    subs[t] = si
        mids = node.material_ids
        bind = [node_path(doc, i) for i in node.skin_bind_node_ids]

        def corner(g):
            pp = sh.positions[g]
            c = [round(pp.x / POS_TOL), round(pp.y / POS_TOL), round(pp.z / POS_TOL)]
            if sh.normals is not None:
                n = sh.normals[g]
                c += [round(n.x, NRM_DEC), round(n.y, NRM_DEC), round(n.z, NRM_DEC)]
            for uvs in sh.uv_sets:
                if uvs is not None:
                    c += [round(uvs[g].u, UV_DEC), round(uvs[g].v, UV_DEC)]
            if sh.vertex_colors is not None:
                vc = sh.vertex_colors[g]
                c += [round(vc.x, 3), round(vc.y, 3), round(vc.z, 3), round(vc.w, 3)]
            if sh.blend_indices is not None:
                ws = sh.blend_weights[g] if sh.blend_weights is not None else (1.0,)
                infl = sorted((bind[i] if i < len(bind) else i, round(w, 2))
                              for i, w in zip(sh.blend_indices[g], ws) if w > 0.001)
                c.append(tuple(infl))
            return tuple(c)

        sig = collections.Counter()
        for t, tri in enumerate(sh.triangles):
            if tri.p1 == tri.p2 or tri.p2 == tri.p3 or tri.p1 == tri.p3:
                continue  # degenerate (zero-area) triangles cannot exist in Maya
            cs = [corner(tri.p1 - 1), corner(tri.p2 - 1), corner(tri.p3 - 1)]
            # rotation-invariant (keeps winding), robust to repeated corners
            cs = min(cs[k:] + cs[:k] for k in range(3))
            mid = mids[subs[t]] if subs[t] < len(mids) else None
            mname = canon(doc, mid)
            sig[(mname, tuple(cs))] += 1
        return sig

    def classify(only_a, only_b):
        if not only_a or not only_b:
            return ""
        a = next(iter(only_a))
        best = None
        for b in only_b:
            if len(b[1][0]) == len(a[1][0]):
                best = b
                break
        if best is None:
            return ""
        ca, cb = a[1][0], best[1][0]
        parts = []
        if a[0] != best[0]:
            parts.append("material %s->%s" % (a[0], best[0]))
        if ca[:3] != cb[:3]:
            parts.append("pos")
        if ca[3:] != cb[3:]:
            parts.append("attrs")
        return " (e.g. %s; A=%s B=%s)" % (",".join(parts) or "winding/order", a[1][0], best[1][0])

    walk(da.roots, db.roots, "")


def compare_materials(da, db, diff, game):
    used_a = set()
    used_b = set()
    for n in da.walk():
        used_a.update(n.material_ids)
    for n in db.walk():
        used_b.update(n.material_ids)
    ma = {canon(da, i): m for i, m in da.materials.items() if i in used_a}
    mb = {canon(db, i): m for i, m in db.materials.items() if i in used_b}
    # Identical content on both sides needs no detail; pair the rest by base name
    # so the report shows *what* changed.
    rest_a = sorted(k for k in ma if k not in mb)
    rest_b = sorted(k for k in mb if k not in ma)
    pairs = []
    for ka in rest_a:
        base = ka.split("#")[0]
        kb = next((k for k in rest_b if k.split("#")[0] == base), None)
        if kb is None:
            diff.add("materials", "%s: only in A" % ka)
            continue
        rest_b.remove(kb)
        pairs.append((ka, ma[ka], mb[kb]))
    for kb in rest_b:
        diff.add("materials", "%s: only in B" % kb)
    for name, a, b in pairs:

        def shader(doc, m):
            fid = m.attrs.get("customShaderId")
            return norm_file(doc, doc.files.get(int(fid)), game) if fid else None
        if shader(da, a) != shader(db, b):
            diff.add("materials", "%s: shader %s -> %s" % (name, shader(da, a), shader(db, b)))
        keys = (set(a.attrs) | set(b.attrs)) - {"customShaderId"}
        for k in sorted(keys):
            va, vb = a.attrs.get(k), b.attrs.get(k)
            if va is None or vb is None or not same_value(va, vb):
                diff.add("materials", "%s: %s %r -> %r" % (name, k, va, vb))
        for tag in sorted(set(a.maps) | set(b.maps)):
            fa = norm_file(da, da.files.get(int(a.maps[tag].get("fileId", -1))), game) if tag in a.maps else None
            fb = norm_file(db, db.files.get(int(b.maps[tag].get("fileId", -1))), game) if tag in b.maps else None
            if fa != fb:
                diff.add("materials", "%s: <%s> %s -> %s" % (name, tag, fa, fb))
            if tag in a.maps and tag in b.maps:
                for k in (set(a.maps[tag]) | set(b.maps[tag])) - {"fileId"}:
                    if a.maps[tag].get(k) != b.maps[tag].get(k):
                        diff.add("materials", "%s: <%s %s> %r -> %r" % (name, tag, k, a.maps[tag].get(k), b.maps[tag].get(k)))
        cma = {c.get("name"): norm_file(da, da.files.get(int(c.get("fileId", -1))), game) for c in a.custom_maps}
        cmb = {c.get("name"): norm_file(db, db.files.get(int(c.get("fileId", -1))), game) for c in b.custom_maps}
        for k in sorted(set(cma) | set(cmb)):
            if cma.get(k) != cmb.get(k):
                diff.add("materials", "%s: Custommap %s %s -> %s" % (name, k, cma.get(k), cmb.get(k)))
        cpa, cpb = dict(a.custom_parameters), dict(b.custom_parameters)
        for k in sorted(set(cpa) | set(cpb)):
            if cpa.get(k) is None or cpb.get(k) is None or not same_value(cpa[k], cpb[k]):
                diff.add("materials", "%s: CustomParameter %s %r -> %r" % (name, k, cpa.get(k), cpb.get(k)))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--game", default=GAME)
    ap.add_argument("--out")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)
    da, sa = load(args.a)
    db, sb = load(args.b)
    diff = Diff()
    compare_scene(da, db, sa, sb, diff, args.game)
    compare_materials(da, db, diff, args.game)
    lines = ["A = %s" % args.a, "B = %s" % args.b,
             "nodes: %d -> %d, shapes: %d -> %d, materials used: see below"
             % (sum(1 for _ in da.walk()), sum(1 for _ in db.walk()), len(sa), len(sb)), ""]
    if diff.total() == 0:
        lines.append("NO DIFFERENCES")
    for cat, items in diff.items.items():
        lines.append("== %s (%d)" % (cat, len(items)))
        lines.extend("   " + i for i in items)
    text = "\n".join(lines)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    return 0 if diff.total() == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
