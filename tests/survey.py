"""mayapy survey.py a.i3d [b.i3d ...] : list which i3d features each file uses."""
import collections
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "modules", "giants_i3d_importer", "scripts"))
from giants_i3d_importer import i3d_document, i3d_shapes_reader, i3d_shapes_models  # noqa: E402

for path in sys.argv[1:]:
    doc = i3d_document.I3DDocument(path)
    c = collections.Counter()
    sf = i3d_shapes_reader.read_shapes_file(doc.shapes_path())
    for e in sf.entities:
        c["entity_" + e.entity_type.name] += 1
        if e.entity_type.name != "SHAPE":
            continue
        s = i3d_shapes_models.parse_shape_entity(e, sf.header.version)
        if s.vertex_colors is not None:
            c["vertexColors"] += 1
        c["uvsets_%d" % sum(1 for u in s.uv_sets if u is not None)] += 1
        if s.is_merge_group:
            c["mergeGroup" + ("(noBindPose)" if s.no_bind_pose else "(rootSpace)")] += 1
        if s.is_armature_skin:
            c["skin4"] += 1
        if s.generic_data is not None and not s.has_skin:
            c["generic(mergeChildren?)"] += 1
        if s.unread_bytes:
            c["unreadBytes"] += 1
    tags = collections.Counter(n.tag for n in doc.walk())
    print("==", os.path.basename(path), "v%d" % sf.header.version, dict(tags))
    print("  ", dict(c))
    print("   materials:", len(doc.materials), "shaders:",
          sorted({doc.files.get(int(m.attrs["customShaderId"]), "?") for m in doc.materials.values() if "customShaderId" in m.attrs}))
    print("   variations:", sorted({m.attrs.get("customShaderVariation") for m in doc.materials.values() if m.attrs.get("customShaderVariation")}))
    print("   unsupported sections:", doc.unsupported_sections, "dynamics:", doc.has_dynamics)
