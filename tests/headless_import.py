"""mayapy headless_import.py <file.i3d> : run the importer without a GUI (GLSL falls back to phong)."""
import os
import sys
import maya.standalone
maya.standalone.initialize()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "modules", "giants_i3d_importer", "scripts"))
import giants_i3d_importer  # noqa: E402

res = giants_i3d_importer.import_i3d(sys.argv[1])
print("HEADLESS OK", len(res.messages))
