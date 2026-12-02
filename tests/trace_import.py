"""mayapy trace_import.py <file.i3d> <trace.txt>

Imports headless while logging every mesh/quad/material step to a file that is
flushed + fsynced each line, so a hard Maya crash still shows the last step.
"""
import os
import sys
import time

import maya.standalone
maya.standalone.initialize()
import maya.cmds as cmds

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "modules", "giants_i3d_importer", "scripts"))
from giants_i3d_importer import importer, mesh_builder, materials  # noqa: E402

trace = open(sys.argv[2], "w", encoding="utf-8")


def log(msg):
    trace.write("%.2f %s\n" % (time.time(), msg))
    trace.flush()
    os.fsync(trace.fileno())


def wrap(owner, name, describe):
    orig = getattr(owner, name)

    def wrapper(*a, **k):
        log("ENTER %s %s" % (name, describe(*a, **k)))
        r = orig(*a, **k)
        log("LEAVE %s" % name)
        return r
    setattr(owner, name, wrapper)


def mesh_desc(shape, piece, parent, name, report, weld=True):
    return "%s verts=%d tris=%d weld=%s normals=%s colors=%s uvs=%d" % (
        name, len(shape.positions), len(piece.tris), weld, shape.normals is not None,
        shape.vertex_colors is not None, sum(1 for u in shape.uv_sets if u is not None))


wrap(mesh_builder, "build_mesh", mesh_desc)
wrap(importer._Importer, "_quad_collision", lambda self, node, path, info: node.name)
wrap(importer._Importer, "_assign_materials", lambda self, node, *a: node.name)
wrap(importer._Importer, "_build_light", lambda self, node, *a: node.name)
wrap(importer._Importer, "_process_skins", lambda self: "")
wrap(importer._Importer, "_process_merge_groups", lambda self: "")
wrap(importer._Importer, "_declutter", lambda self: "")
wrap(materials.MaterialFactory, "_build", lambda self, mat: mat.name)

cmds.currentUnit(linear="m")
log("START " + sys.argv[1])
res = importer.import_i3d(sys.argv[1])
log("DONE warnings=%d errors=%d" % (res.count("warning"), res.count("error")))
