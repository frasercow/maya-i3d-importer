"""Runs inside GUI Maya (see run_gui.ps1): import an i3d, save .mb, export with GIANTS, quit.

Config via environment:
  I3D_RT_INPUT   source .i3d
  I3D_RT_OUTDIR  output folder (gets roundtrip.i3d, roundtrip.mb, import_log.txt)
"""
import os
import sys
import traceback

import maya.cmds as cmds
import maya.utils

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "modules", "giants_i3d_importer", "scripts"))
sys.path.insert(0, HERE)


def run():
    src = os.environ["I3D_RT_INPUT"]
    out = os.environ["I3D_RT_OUTDIR"]
    log = []
    try:
        if not os.path.isdir(out):
            os.makedirs(out)
        cmds.file(new=True, force=True)
        cmds.currentUnit(linear="m")
        for m in [m for m in list(sys.modules) if m.startswith("giants_i3d_importer")]:
            del sys.modules[m]
        import giants_i3d_importer
        res = giants_i3d_importer.import_i3d(src)
        log += ["%s: %s" % m for m in res.messages]
        cmds.file(rename=os.path.join(out, "roundtrip.mb"))
        cmds.file(save=True, type="mayaBinary", force=True)
        import export_headless
        export_headless.export(os.path.join(out, "roundtrip.i3d"))
        log.append("ROUNDTRIP DONE")
    except Exception:
        log.append("EXCEPTION\n" + traceback.format_exc())
    finally:
        with open(os.path.join(out, "import_log.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(log))
        cmds.quit(force=True)


maya.utils.executeDeferred(run)
