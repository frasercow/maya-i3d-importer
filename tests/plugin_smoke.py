"""mayapy plugin_smoke.py <file.i3d> : loads the plug-in and imports through File > Import's translator."""
import os
import sys
import maya.standalone
maya.standalone.initialize()
import maya.cmds as cmds

HERE = os.path.dirname(os.path.abspath(__file__))
cmds.loadPlugin(os.path.join(HERE, "..", "modules", "giants_i3d_importer", "plug-ins", "giantsI3DImport.py"))
print("translators:", [t for t in cmds.translator(q=True, list=True) if "GIANTS" in t])
cmds.file(sys.argv[1], i=True, type="GIANTS I3D", force=True)
print("meshes:", len(cmds.ls(type="mesh")), "joints:", len(cmds.ls(type="joint")),
      "skinClusters:", len(cmds.ls(type="skinCluster")))
print("SMOKE OK")
