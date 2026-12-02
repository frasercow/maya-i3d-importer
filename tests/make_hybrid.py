"""Bisect helper: combine the XML of one i3d with the .shapes file of another.

    mayapy make_hybrid.py <xml_source.i3d> <shapes_source.i3d> <out_dir>

shapeIds in the XML are remapped (by node path) to the ids used in the shapes
source, so either half can be tested in-game on its own.
"""
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "modules", "giants_i3d_importer", "scripts"))
from giants_i3d_importer import i3d_document  # noqa: E402

xml_src, shapes_src, out_dir = sys.argv[1:4]
dx = i3d_document.I3DDocument(xml_src)
ds = i3d_document.I3DDocument(shapes_src)
by_path = {n.path(): n for n in ds.walk() if n.tag == "Shape"}
remap = {}
for n in dx.walk():
    if n.tag != "Shape" or n.shape_id is None:
        continue
    other = by_path.get(n.path())
    if other is None or other.shape_id is None:
        sys.exit("no matching shape for %s" % n.path())
    remap[n.node_id] = other.shape_id

text = open(xml_src, encoding="iso-8859-1").read()


def fix(m):
    tag = m.group(0)
    nid = re.search(r'nodeId="(\d+)"', tag)
    if nid and int(nid.group(1)) in remap and 'shapeId="' in tag:
        tag = re.sub(r'shapeId="\d+"', 'shapeId="%d"' % remap[int(nid.group(1))], tag)
    return tag


text = re.sub(r"<Shape\b[^>]*>", fix, text)
base = os.path.splitext(os.path.basename(xml_src))[0]
text = re.sub(r'externalShapesFile="[^"]*"', 'externalShapesFile="%s.i3d.shapes"' % base, text)

os.makedirs(out_dir, exist_ok=True)
# copy the rest of the mod (xml, textures, modDesc) from the xml source folder
for f in os.listdir(os.path.dirname(xml_src)):
    p = os.path.join(os.path.dirname(xml_src), f)
    if os.path.isfile(p) and not f.lower().endswith((".i3d", ".shapes")):
        shutil.copy2(p, out_dir)
with open(os.path.join(out_dir, base + ".i3d"), "w", encoding="iso-8859-1") as f:
    f.write(text)
shutil.copy2(ds.shapes_path(), os.path.join(out_dir, base + ".i3d.shapes"))
print("hybrid written to", out_dir, "(%d shapes remapped)" % len(remap))
