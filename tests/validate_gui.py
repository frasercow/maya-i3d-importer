"""Runs inside GUI Maya (run_gui.ps1): opens each scene in I3D_VALIDATE_SCENES (';'-separated),
runs the GIANTS exporter's 'Check for errors' and writes the Validation & Errors list
to <scene>.validation.txt.
"""
import os
import re
import sys
import traceback

import maya.cmds as cmds
import maya.utils

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_config  # noqa: E402
EXPORTER_DIR = test_config.exporter_dir()
for p in (EXPORTER_DIR, os.path.join(EXPORTER_DIR, "plugins"), os.path.join(EXPORTER_DIR, "plugins", "external")):
    if p not in sys.path:
        sys.path.insert(0, p)


def dump(path):
    import I3DExporter
    out = []
    for line in I3DExporter.g_errorBox.lines:
        try:
            txt = cmds.text(line["text"], q=True, label=True)
        except RuntimeError:
            continue
        txt = re.sub(r"<[^>]+>", "", txt)
        txt = txt.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").replace("&quot;", '"').replace("&#x27;", "'")
        out.append(txt)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def run():
    try:
        cmds.loadPlugin(os.path.join(EXPORTER_DIR, "I3DExporter2027-x64.mll"), quiet=True)
        import I3DExporter
        for scene in os.environ["I3D_VALIDATE_SCENES"].split(";"):
            try:
                cmds.file(scene, open=True, force=True, ignoreVersion=True)
                I3DExporter.I3DExport()          # opens/refreshes the exporter window
                I3DExporter.I3DClearErrors()
                I3DExporter.I3DErrorCheck(None)  # "Check for errors" button
                dump(scene + ".validation.txt")
            except Exception:
                with open(scene + ".validation.txt", "w") as f:
                    f.write("EXCEPTION\n" + traceback.format_exc())
    finally:
        cmds.quit(force=True)


maya.utils.executeDeferred(run)
