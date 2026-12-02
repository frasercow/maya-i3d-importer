"""Build Maya meshes from decoded .i3d.shapes data (OpenMaya 2.0).

The binary format stores one vertex per unique (position, normal, uv, color,
skin) combination, i.e. vertices are split along every UV seam and hard edge.
To give the artist a normal, editable Maya mesh the vertices are welded by
position (+ skin influence), while UVs, normals and colours are assigned per
face-vertex from the original split vertices.  Because the normals are set
explicitly (locked), the GIANTS exporter re-splits the mesh into exactly the same
vertex streams it was imported from.
"""
import maya.api.OpenMaya as om

UV_SET_NAMES = ("map1", "map2", "map3", "map4")
COLOR_SET_NAME = "colorSet1"


def internal_unit_scale():
    """Factor from i3d metres to Maya internal units (centimetres)."""
    return om.MDistance(1.0, om.MDistance.kMeters).asUnits(om.MDistance.internalUnit())


class MeshPiece(object):
    """A subset of a shape that becomes one Maya mesh.

    vert_ids: global vertex indices used (order defines nothing special)
    tris:     list of (g1, g2, g3) global vertex indices
    tri_subsets: per-tri subset (material slot) index
    matrix:   optional om.MMatrix applied to positions (and normals)
    """

    def __init__(self, tris, tri_subsets, matrix=None):
        self.tris = tris
        self.tri_subsets = tri_subsets
        self.matrix = matrix


def full_piece(shape):
    tris = [(t.p1 - 1, t.p2 - 1, t.p3 - 1) for t in shape.triangles]
    return MeshPiece(tris, tri_subsets_of(shape))


def tri_subsets_of(shape):
    n = len(shape.triangles)
    out = [0] * n
    for si, sub in enumerate(shape.subsets):
        a = max(0, min(n, sub.first_index // 3))
        b = max(0, min(n, (sub.first_index + sub.num_indices) // 3))
        for t in range(a, b):
            out[t] = si
    return out


def build_mesh(shape, piece, parent_mobj, name, report, weld=True):
    """Create the mesh under parent_mobj. Returns (mesh_dag_path, info dict).

    info["faces_per_subset"]: {subset_index: [face ids]}
    info["vertex_source"]: list mapping Maya vertex index -> global shape vertex index
    """
    scale = internal_unit_scale()
    pos = shape.positions
    nrm = shape.normals
    mat = piece.matrix
    nmat = None
    if mat is not None:
        nmat = mat.inverse().transpose()

    skin_key = None
    if shape.blend_indices is not None:
        if shape.blend_weights is not None:
            skin_key = lambda g: (shape.blend_indices[g], tuple(round(w, 6) for w in shape.blend_weights[g]))
        else:
            skin_key = lambda g: shape.blend_indices[g]

    # ---- weld -----------------------------------------------------------
    weld_map = {}      # key -> maya vertex index
    g_to_m = {}        # global vertex -> maya vertex
    vertex_source = []
    points = om.MPointArray()

    def maya_vertex(g, force_new=False):
        if not force_new and g in g_to_m:
            return g_to_m[g]
        p = pos[g]
        key = None
        if weld and not force_new:
            key = (p.x, p.y, p.z) if skin_key is None else (p.x, p.y, p.z, skin_key(g))
            mi = weld_map.get(key)
            if mi is not None:
                g_to_m[g] = mi
                return mi
        mp = om.MPoint(p.x, p.y, p.z)
        if mat is not None:
            mp = mp * mat
        points.append(om.MPoint(mp.x * scale, mp.y * scale, mp.z * scale))
        mi = len(vertex_source)
        vertex_source.append(g)
        if key is not None:
            weld_map[key] = mi
        if not force_new:
            g_to_m[g] = mi
        return mi

    counts = om.MIntArray()
    connects = om.MIntArray()
    corner_src = []      # global vertex per face-vertex, in face order
    face_subset = []
    dropped = 0
    unwelded = 0
    for (a, b, c), sub in zip(piece.tris, piece.tri_subsets):
        if a == b or b == c or a == c:
            dropped += 1
            continue
        ma, mb, mc = maya_vertex(a), maya_vertex(b), maya_vertex(c)
        if ma == mb or mb == mc or ma == mc:
            # Positions coincide after welding (degenerate in space but distinct
            # vertices in the file): keep them as separate vertices.
            ma, mb, mc = (maya_vertex(a, True), maya_vertex(b, True), maya_vertex(c, True))
            unwelded += 1
        counts.append(3)
        connects.append(ma)
        connects.append(mb)
        connects.append(mc)
        corner_src.extend((a, b, c))
        face_subset.append(sub)

    if dropped:
        report("info", "%s: %d degenerate triangle(s) skipped" % (name, dropped))
    if len(counts) == 0:
        report("warning", "%s: no valid triangles" % name)
        return None, None

    fn = om.MFnMesh()
    try:
        mobj = fn.create(points, counts, connects, parent=parent_mobj)
    except RuntimeError:
        # Non-manifold topology Maya refuses: fall back to unwelded vertices.
        report("info", "%s: welded topology rejected by Maya, importing unwelded" % name)
        return build_mesh(shape, piece, parent_mobj, name, report, weld=False)

    # ---- UV sets --------------------------------------------------------
    uv_ids = om.MIntArray()
    for g in corner_src:
        uv_ids.append(g)
    first_set = True
    for i, uvs in enumerate(shape.uv_sets):
        if uvs is None:
            continue
        set_name = UV_SET_NAMES[i]
        if first_set:
            cur = fn.currentUVSetName()
            if cur != set_name:
                fn.renameUVSet(cur, set_name)
        else:
            fn.createUVSet(set_name)
        u = om.MFloatArray([uv.u for uv in uvs])
        v = om.MFloatArray([uv.v for uv in uvs])
        fn.setUVs(u, v, set_name)
        fn.assignUVs(counts, uv_ids, set_name)
        first_set = False

    # ---- face-vertex arrays shared by normals / colours -------------------
    face_ids = om.MIntArray()
    vert_ids = om.MIntArray()
    k = 0
    for f in range(len(counts)):
        for _ in range(3):
            face_ids.append(f)
            vert_ids.append(connects[k])
            k += 1

    if nrm is not None:
        normals = om.MVectorArray()
        for g in corner_src:
            n = nrm[g]
            vec = om.MVector(n.x, n.y, n.z)
            if nmat is not None:
                vec = (vec * nmat).normalize()
            normals.append(vec)
        fn.setFaceVertexNormals(normals, face_ids, vert_ids)

    if shape.vertex_colors is not None:
        fn.createColorSet(COLOR_SET_NAME, False)
        fn.setCurrentColorSetName(COLOR_SET_NAME)
        cols = om.MColorArray()
        for g in corner_src:
            c = shape.vertex_colors[g]
            cols.append(om.MColor((c.x, c.y, c.z, c.w)))
        fn.setFaceVertexColors(cols, face_ids, vert_ids)

    fn.updateSurface()

    faces_per_subset = {}
    for f, s in enumerate(face_subset):
        faces_per_subset.setdefault(s, []).append(f)

    dag = om.MDagPath.getAPathTo(mobj)
    return dag, {"faces_per_subset": faces_per_subset,
                 "vertex_source": vertex_source,
                 "unwelded_tris": unwelded}


def split_by_slot(shape, slot_of_vertex, num_slots):
    """Split a shape's triangles into per-slot MeshPieces (merge groups/children).

    Triangles whose corners disagree are assigned to the first corner's slot,
    mirroring the Blender importer behaviour.
    """
    subsets = tri_subsets_of(shape)
    pieces = [MeshPiece([], []) for _ in range(num_slots)]
    cross = 0
    for t, tri in enumerate(shape.triangles):
        g = (tri.p1 - 1, tri.p2 - 1, tri.p3 - 1)
        s = [slot_of_vertex(x) for x in g]
        if not (s[0] == s[1] == s[2]):
            cross += 1
        slot = s[0] if 0 <= s[0] < num_slots else 0
        pieces[slot].tris.append(g)
        pieces[slot].tri_subsets.append(subsets[t])
    return pieces, cross
