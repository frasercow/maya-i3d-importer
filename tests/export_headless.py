"""Headless GIANTS I3D export: mayapy export_headless.py <scene.mb|.ma> <out.i3d>

Mirrors the options the GIANTS exporter UI passes by default.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_config  # noqa: E402

GAME_PATH = test_config.GAME_PATH


def load_exporter_plugin():
    import maya.cmds as cmds
    mll = os.path.join(test_config.exporter_dir(), "I3DExporter2027-x64.mll")
    if not cmds.pluginInfo(mll, q=True, loaded=True):
        cmds.loadPlugin(mll)


def export(out_path):
    import maya.mel as mel
    load_exporter_plugin()
    out_path = os.path.abspath(out_path).replace("\\", "/")
    open(out_path, "w").close()
    gp = GAME_PATH.replace("\\", "$").replace("/", "$")
    cmd = ('I3DExporter -file "%s" -shapes -nurbscurves -lights -cameras -userattributes '
           '-binaryfiles -n -c -uvs -sw -mg -rp -grp -gp "%s" -ev "10.0.1"'
           % (out_path, gp))
    print(cmd)
    mel.eval(cmd)
    return out_path


if __name__ == "__main__":
    import maya.standalone
    maya.standalone.initialize()
    import maya.cmds as cmds
    cmds.file(sys.argv[1], open=True, force=True, ignoreVersion=True)
    export(sys.argv[2])
    print("EXPORT DONE")
