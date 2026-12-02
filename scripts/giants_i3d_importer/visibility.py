"""Declutter the viewport after import by putting helper meshes in display layers.

Verified: the GIANTS exporter ignores display layers (and per-object draw
overrides), so these layers can stay hidden while exporting; no 'prepare for
export' step is needed. The real '.visibility' attribute is never touched,
because the exporter writes that as visibility="false".

Layers (all start hidden when the option is on):
  i3d_collisions   nonRenderable physics meshes (collisions, triggers)
  i3d_helpers      other nonRenderable meshes (fill volumes, emitters, ...)
  i3d_snow         snow-heap shader meshes
  i3d_lod_hidden   LOD levels 1+ of every LOD group (LOD0 stays visible)

Only mesh *shapes* go into layers: a layer on a transform would also hide its
children (component roots are often collision meshes with the whole vehicle
underneath).
"""
import maya.cmds as cmds

OPT_HIDE = "giantsI3DImporter_hideHelpers"

LAYERS = (
    ("i3d_collisions", "collision / trigger meshes (nonRenderable)"),
    ("i3d_helpers", "other nonRenderable helpers (fill volumes, emitters, ...)"),
    ("i3d_snow", "snow heaps"),
    ("i3d_lod_hidden", "LOD levels 1 and higher"),
)
PHYSICS = ("static", "dynamic", "kinematic", "compoundChild")


def hide_helpers_enabled():
    if cmds.optionVar(exists=OPT_HIDE):
        return bool(cmds.optionVar(q=OPT_HIDE))
    return True


def set_hide_helpers(on):
    cmds.optionVar(iv=(OPT_HIDE, int(bool(on))))


def _true(node, key):
    return node.attrs.get(key, "false").lower() == "true"


def _mesh_shapes(path, recursive=False):
    if not path or not cmds.objExists(path):
        return []
    if recursive:
        shapes = cmds.listRelatives(path, allDescendents=True, fullPath=True, type="mesh") or []
    else:
        shapes = cmds.listRelatives(path, shapes=True, fullPath=True, type="mesh") or []
    return [s for s in shapes if not cmds.getAttr(s + ".intermediateObject")]


def classify(doc, path_of, snow_material_ids):
    """Return {layer: [mesh shape paths]} for an imported document.

    path_of(nodeId) -> Maya path of the node's transform (or None).
    """
    groups = {name: [] for name, _ in LAYERS}
    for n in doc.walk():
        path = path_of(n.node_id)
        if path is None:
            continue
        if n.tag == "Shape":
            if _true(n, "nonRenderable") and not _true(n, "terrainDecal"):
                layer = "i3d_collisions" if any(_true(n, k) for k in PHYSICS) else "i3d_helpers"
                groups[layer].extend(_mesh_shapes(path))
            elif any(m in snow_material_ids for m in n.material_ids):
                groups["i3d_snow"].extend(_mesh_shapes(path))
        if "lodDistance" in n.attrs:
            for level, child in enumerate(n.children):
                if level == 0:
                    continue
                groups["i3d_lod_hidden"].extend(_mesh_shapes(path_of(child.node_id), recursive=True))
    return groups


def apply(groups, hidden=True, report=None):
    """Create/extend the layers and set their visibility."""
    total = 0
    for name, desc in LAYERS:
        members = sorted(set(groups.get(name, [])))
        if not members:
            continue
        try:
            if not cmds.objExists(name):
                cmds.createDisplayLayer(name=name, empty=True, noRecurse=True)
            cmds.editDisplayLayerMembers(name, members, noRecurse=True)
            cmds.setAttr(name + ".visibility", not hidden)
        except RuntimeError as e:
            if report:
                report("warning", "display layer %s could not be set up: %s" % (name, e))
            continue
        total += len(members)
        if report:
            report("info", "display layer %s: %d %s%s" % (name, len(members), desc,
                                                          " (hidden)" if hidden else ""))
    return total


def existing_layers():
    return [name for name, _ in LAYERS if cmds.objExists(name)]


def set_all_visible(visible):
    for name in existing_layers():
        cmds.setAttr(name + ".visibility", bool(visible))
    return len(existing_layers())


def remove_layers():
    """Delete the i3d display layers (members become normal, visible objects)."""
    layers = existing_layers()
    if layers:
        cmds.delete(layers)
    return len(layers)
