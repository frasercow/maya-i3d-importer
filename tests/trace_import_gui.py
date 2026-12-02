"""GUI variant of trace_import.py (run with run_gui.ps1). Env: I3D_TRACE_INPUT, I3D_TRACE_OUT."""
import os
import sys
import time
import traceback

import maya.cmds as cmds
import maya.utils

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "modules", "giants_i3d_importer", "scripts"))


def run():
    trace = open(os.environ["I3D_TRACE_OUT"], "w", encoding="utf-8")

    def log(msg):
        trace.write("%.2f %s\n" % (time.time(), msg))
        trace.flush()
        os.fsync(trace.fileno())

    try:
        from giants_i3d_importer import importer, mesh_builder, materials

        def wrap(owner, name, describe):
            orig = getattr(owner, name)

            def wrapper(*a, **k):
                log("ENTER %s %s" % (name, describe(*a, **k)))
                r = orig(*a, **k)
                log("LEAVE %s" % name)
                return r
            setattr(owner, name, wrapper)

        wrap(mesh_builder, "build_mesh", lambda shape, piece, parent, name, report, weld=True:
             "%s verts=%d tris=%d" % (name, len(shape.positions), len(piece.tris)))
        wrap(importer._Importer, "_quad_collision", lambda self, node, path, info: node.name)
        wrap(importer._Importer, "_assign_materials", lambda self, node, *a: node.name)
        wrap(materials.MaterialFactory, "_build", lambda self, mat: mat.name)
        wrap(materials.MaterialFactory, "_build_glsl", lambda self, mat, ogsfx: mat.name)
        wrap(materials.MaterialFactory, "_set_param", lambda self, node, attr, value, mn: "%s %s=%s" % (mn, attr, value))
        wrap(materials.MaterialFactory, "_connect", lambda self, tex, node, attr: "%s.%s <- %s" % (node, attr, tex))
        cmds.file(new=True, force=True)
        cmds.currentUnit(linear="m")
        if os.environ.get("I3D_TRACE_TEXTURED"):
            for p in cmds.getPanel(type="modelPanel") or []:
                cmds.modelEditor(p, e=True, displayAppearance="smoothShaded", displayTextures=True,
                                 displayLights="default")
            log("VIEWPORTS TEXTURED")
        if os.environ.get("I3D_TRACE_EXPORTER_UI"):
            sys.path.insert(0, HERE)
            import test_config
            exp = test_config.exporter_dir()
            for p in (exp, os.path.join(exp, "plugins"), os.path.join(exp, "plugins", "external")):
                if p not in sys.path:
                    sys.path.insert(0, p)
            cmds.loadPlugin(os.path.join(exp, "I3DExporter2027-x64.mll"), quiet=True)
            import I3DExporter
            I3DExporter.I3DExport()
            log("EXPORTER UI OPEN")
        if os.environ.get("I3D_TRACE_TRANSLATOR"):
            # Go through File > Import (plug-in translator), dialog logged not shown.
            orig_dialog = cmds.confirmDialog

            def fake_dialog(*a, **k):
                msg = k.get("message", "")
                log("DIALOG len=%d lines=%d longest_line=%d" % (
                    len(msg), msg.count("\n") + 1, max(len(x) for x in msg.split("\n"))))
                return "OK"
            cmds.confirmDialog = fake_dialog
            cmds.loadPlugin(os.path.join(HERE, "..", "modules", "giants_i3d_importer", "plug-ins", "giantsI3DImport.py"))
            log("START translator")
            cmds.file(os.environ["I3D_TRACE_INPUT"], i=True, type="GIANTS I3D")
            log("IMPORT DONE (translator)")
        else:
            log("START")
            res = importer.import_i3d(os.environ["I3D_TRACE_INPUT"])
            log("IMPORT DONE warnings=%d" % res.count("warning"))
        cmds.refresh(force=True)
        log("REFRESH DONE")
        cmds.viewFit(all=True)
        cmds.refresh(force=True)
        log("VIEWFIT REFRESH DONE")
    except Exception:
        log("EXCEPTION " + traceback.format_exc())
    finally:
        trace.close()
        cmds.quit(force=True)


maya.utils.executeDeferred(run)
