"""mayapy check_physics.py <file.i3d> : validate the cooked collision data in the .shapes file.

Every physics shape carries a cooked block whose first floats are mass properties
(volume, centre of mass, inertia). Zero volume or NaN/inf values make the engine
drop the body (vehicles fall through the ground). Exit code 1 if any are bad.
"""
import math
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "modules", "giants_i3d_importer", "scripts"))
from giants_i3d_importer import i3d_document, i3d_shapes_reader, i3d_shapes_models  # noqa: E402

PHYS = ("static", "dynamic", "kinematic", "compoundChild")


def check(path):
    doc = i3d_document.I3DDocument(path)
    sf = i3d_shapes_reader.read_shapes_file(doc.shapes_path())
    shapes = {}
    for e in sf.entities:
        if e.entity_type.name == "SHAPE":
            s = i3d_shapes_models.parse_shape_entity(e, sf.header.version)
            shapes[s.id] = s
    bad = []
    seen = set()
    for n in doc.walk():
        if n.tag != "Shape" or not any(k in n.attrs for k in PHYS) or n.shape_id in seen:
            continue
        seen.add(n.shape_id)
        s = shapes.get(n.shape_id)
        if s is None or not s.attachments:
            bad.append((n.path(), "no cooked collision data"))
            continue
        d = s.attachments[0].data
        f = struct.unpack("<%df" % ((len(d) - 8) // 4), d[8:8 + (len(d) - 8) // 4 * 4])
        props = f[:14]   # [0] margin?, [1] volume, [2:5] centre of mass, [5:14] inertia
        if any(math.isnan(x) or math.isinf(x) for x in props) or props[1] <= 0.0:
            bad.append((n.path(), "volume=%r com/inertia=%s" % (props[1], [round(x, 4) for x in props[2:8]])))
    return bad, len(seen)


if __name__ == "__main__":
    bad, total = check(sys.argv[1])
    print("%d physics shapes checked, %d broken" % (total, len(bad)))
    for p, why in bad:
        print("  BROKEN %s: %s" % (p, why))
    sys.exit(1 if bad else 0)
