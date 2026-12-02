"""Lossless model of an .i3d XML file (scene graph, materials, files, user attributes).

Unlike the Blender add-on's parser, every XML attribute and material sub-element is
kept, so nothing is silently dropped on the way into Maya.  No Maya imports here so
the module can be unit tested with plain Python.
"""
import os
import xml.etree.ElementTree as ET

SCENE_NODE_TAGS = ("TransformGroup", "Shape", "Light", "Camera", "ReferenceNode",
                   "Note", "TerrainTransformGroup")


class I3DNode(object):
    __slots__ = ("tag", "name", "node_id", "attrs", "children", "parent",
                 "translation", "rotation", "scale", "elem")

    def __init__(self, elem, parent):
        self.elem = elem
        self.tag = elem.tag
        self.parent = parent
        self.attrs = dict(elem.attrib)
        self.name = self.attrs.pop("name", "")
        self.node_id = _int(self.attrs.pop("nodeId", None), -1)
        self.translation = _vec3(self.attrs.pop("translation", None), (0.0, 0.0, 0.0))
        self.rotation = _vec3(self.attrs.pop("rotation", None), (0.0, 0.0, 0.0))
        self.scale = _vec3(self.attrs.pop("scale", None), (1.0, 1.0, 1.0))
        self.children = []

    # Convenience accessors -------------------------------------------------
    @property
    def shape_id(self):
        return _int(self.attrs.get("shapeId"), None)

    @property
    def material_ids(self):
        s = self.attrs.get("materialIds", "")
        return [int(t) for t in s.replace(",", " ").split() if t.strip().lstrip("-").isdigit()]

    @property
    def skin_bind_node_ids(self):
        s = self.attrs.get("skinBindNodeIds", "")
        return [int(t) for t in s.split() if t.strip().lstrip("-").isdigit()]

    def walk(self):
        yield self
        for c in self.children:
            for n in c.walk():
                yield n

    def path(self):
        parts = []
        n = self
        while n is not None:
            parts.append(n.name)
            n = n.parent
        return "/".join(reversed(parts))

    def __repr__(self):
        return "<%s %r id=%d>" % (self.tag, self.name, self.node_id)


class I3DMaterial(object):
    def __init__(self, elem):
        self.attrs = dict(elem.attrib)
        self.name = self.attrs.pop("name", "material")
        self.material_id = _int(self.attrs.pop("materialId", None), -1)
        # Standard maps: tag -> dict(attrs) (fileId, bumpDepth, wrap, ...)
        self.maps = {}
        self.custom_maps = []        # list of dict(name=..., fileId=..., ...)
        self.custom_parameters = []  # list of (name, value_str)
        self.other_children = []     # any unknown sub-element (tag, attrs)
        for sub in elem:
            if sub.tag == "Custommap":
                self.custom_maps.append(dict(sub.attrib))
            elif sub.tag == "CustomParameter":
                self.custom_parameters.append((sub.get("name", ""), sub.get("value", "")))
            elif sub.tag in ("Texture", "Normalmap", "Glossmap", "Emissivemap",
                             "Reflectionmap", "Refractionmap", "Alphamap"):
                self.maps[sub.tag] = dict(sub.attrib)
            else:
                self.other_children.append((sub.tag, dict(sub.attrib)))


class I3DDocument(object):
    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.dir = os.path.dirname(self.path)
        tree = ET.parse(self.path)
        root = tree.getroot()
        self.root_attrs = dict(root.attrib)

        self.files = {}
        files_elem = root.find("Files")
        if files_elem is not None:
            for f in files_elem.findall("File"):
                fid = _int(f.get("fileId"), None)
                if fid is not None and f.get("filename") is not None:
                    self.files[fid] = f.get("filename")

        self.materials = {}
        mats = root.find("Materials")
        if mats is not None:
            for m in mats.findall("Material"):
                mat = I3DMaterial(m)
                self.materials[mat.material_id] = mat

        self.external_shapes_file = None
        self.has_inline_shapes = False
        shapes = root.find("Shapes")
        if shapes is not None:
            self.external_shapes_file = shapes.get("externalShapesFile")
            self.has_inline_shapes = len(list(shapes)) > 0

        self.roots = []
        scene = root.find("Scene")
        if scene is not None:
            for child in scene:
                n = self._parse_node(child, None)
                if n is not None:
                    self.roots.append(n)

        # Animation / other top-level sections are not imported but reported.
        self.unsupported_sections = [c.tag for c in root
                                     if c.tag not in ("Asset", "Files", "Materials", "Shapes",
                                                      "Dynamics", "Scene", "UserAttributes")]
        self.has_dynamics = root.find("Dynamics") is not None and len(list(root.find("Dynamics"))) > 0

        self.user_attributes = {}  # nodeId -> list of (name, type, value)
        ua = root.find("UserAttributes")
        if ua is not None:
            for u in ua.findall("UserAttribute"):
                nid = _int(u.get("nodeId"), None)
                if nid is None:
                    continue
                self.user_attributes[nid] = [(a.get("name"), a.get("type"), a.get("value"))
                                             for a in u.findall("Attribute")
                                             if a.get("name") is not None]

        self.nodes_by_id = {}
        for n in self.walk():
            if n.node_id >= 0:
                self.nodes_by_id[n.node_id] = n

    def _parse_node(self, elem, parent):
        if elem.tag not in SCENE_NODE_TAGS:
            return None
        node = I3DNode(elem, parent)
        if elem.tag != "TerrainTransformGroup":
            for c in elem:
                cn = self._parse_node(c, node)
                if cn is not None:
                    node.children.append(cn)
        return node

    def walk(self):
        for r in self.roots:
            for n in r.walk():
                yield n

    def shapes_path(self):
        if not self.external_shapes_file:
            return None
        return os.path.join(self.dir, self.external_shapes_file)


def _int(s, default):
    if s is None:
        return default
    try:
        return int(str(s).strip(), 0)
    except (TypeError, ValueError):
        return default


def _vec3(s, default):
    if not s:
        return default
    p = s.split()
    if len(p) < 3:
        return default
    try:
        return (float(p[0]), float(p[1]), float(p[2]))
    except ValueError:
        return default
