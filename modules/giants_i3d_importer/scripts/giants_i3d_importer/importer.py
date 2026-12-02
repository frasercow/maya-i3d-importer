"""GIANTS .i3d -> Maya importer (FS25).

Entry point: import_i3d(path) -> ImportResult
"""
import math
import os
import re
import time

import maya.cmds as cmds
import maya.api.OpenMaya as om
import maya.api.OpenMayaAnim as oma

from . import attributes
from . import i3d_document
from . import materials
from . import mesh_builder
from . import i3d_shapes_reader
from . import i3d_shapes_models
from . import settings
from . import visibility

VALID_NAME = re.compile(r"[^A-Za-z0-9_]")
STARTUP_CAMERA_NAMES = {"persp", "top", "front", "side"}


class ImportResult(object):
    def __init__(self):
        self.messages = []   # (level, text)
        self.roots = []
        self.seconds = 0.0

    def report(self, level, text):
        self.messages.append((level, text))
        if level == "error":
            om.MGlobal.displayError("[GIANTS I3D] " + text)
        elif level == "warning":
            om.MGlobal.displayWarning("[GIANTS I3D] " + text)
        else:
            print("[GIANTS I3D] " + text)

    def count(self, level):
        return sum(1 for l, _ in self.messages if l == level)


def import_i3d(path, game_path=None, hide_helpers=None):
    """hide_helpers: None = use the saved setting (default on)."""
    if game_path:
        settings.set_game_path(game_path)
    res = ImportResult()
    t0 = time.time()
    chunk = False
    try:
        cmds.undoInfo(openChunk=True, chunkName="GIANTS I3D import")
        chunk = True
    except RuntimeError:
        pass
    try:
        _Importer(path, res, hide_helpers=hide_helpers).run()
    finally:
        if chunk:
            cmds.undoInfo(closeChunk=True)
    res.seconds = time.time() - t0
    res.report("info", "Imported %s in %.1fs (%d warnings, %d errors)"
               % (os.path.basename(path), res.seconds, res.count("warning"), res.count("error")))
    return res


class _Importer(object):
    def __init__(self, path, res, hide_helpers=None):
        self.path = path
        self.hide_helpers = hide_helpers
        self.res = res
        self.report = res.report
        self.doc = None
        self.shapes = {}          # shapeId -> Shape
        self.splines = {}         # shapeId -> Spline
        self.mobj = {}            # nodeId -> MObjectHandle of the transform/joint
        self.mesh_of_shape = {}   # shapeId -> (MDagPath of the first mesh shape, info)
        self.deferred_merge_groups = []
        self.deferred_merge_children = []
        self.deferred_skins = []
        self.armature_bind_ids = set()
        self.merge_group_bind_ids = set()
        self.mg_counter = 0
        self.collision_quadded = 0
        self.renamed_invalid = []   # (i3d name, maya name)
        self.renamed_sibling = []   # (wanted name, maya name)
        self.translate_scale = om.MDistance(1.0, om.MDistance.kMeters).asUnits(
            om.MDistance.internalUnit())

    # ------------------------------------------------------------------ main
    def run(self):
        self.doc = i3d_document.I3DDocument(self.path)
        if self.doc.has_inline_shapes:
            self.report("error", "Inline <Shapes> (ASCII i3d) are not supported; "
                        "re-save the file with external shapes in GIANTS Editor")
        if self.doc.unsupported_sections:
            self.report("warning", "Sections not imported: %s"
                        % ", ".join(self.doc.unsupported_sections))
        if om.MDistance.uiUnit() != om.MDistance.kMeters:
            self.report("warning", "Maya working units are not metres. The GIANTS exporter "
                        "expects metres; geometry was converted, but set "
                        "Preferences > Settings > Working Units > Linear to 'meter'.")
        self._load_shapes()
        self.materials = materials.MaterialFactory(self.doc, self.report)
        self._classify_skins()

        for root in self.doc.roots:
            self._build_node(root, om.MObject.kNullObj)

        self._process_merge_groups()
        self._process_merge_children()
        self._process_skins()
        self._apply_user_attributes()
        self.materials.summary()
        self._declutter()
        self._rename_summary()

        self.res.roots = [self._path(r.node_id) for r in self.doc.roots if r.node_id in self.mobj]
        if self.res.roots:
            cmds.select(self.res.roots, replace=True)

    # --------------------------------------------------------------- shapes
    def _load_shapes(self):
        sp = self.doc.shapes_path()
        if not sp:
            return
        if not os.path.isfile(sp):
            self.report("error", "Shapes file not found: %s" % sp)
            return
        sf = i3d_shapes_reader.read_shapes_file(sp)
        for e in sf.entities:
            kind = e.entity_type.name
            try:
                if kind == "SHAPE":
                    s = i3d_shapes_models.parse_shape_entity(e, sf.header.version)
                    self.shapes[s.id] = s
                    if s.unread_bytes:
                        self.report("info", "shape %r: %d trailing bytes not decoded"
                                    % (s.name, s.unread_bytes))
                elif kind in ("SPLINE", "SPLINE_L"):
                    s = i3d_shapes_models.parse_spline_entity(e, sf.header.version)
                    self.splines[s.id] = s
            except Exception as ex:  # keep going, report the broken entity
                self.report("error", "Failed to decode shapes entity (%s): %s" % (kind, ex))
        self.report("info", "Shapes file v%d: %d meshes, %d splines"
                    % (sf.header.version, len(self.shapes), len(self.splines)))

    def _rename_summary(self):
        """One line per kind of rename instead of one warning per node."""
        if self.renamed_invalid:
            dotted = sum(1 for n, _ in self.renamed_invalid if re.search(r"\.\d+$", n))
            hint = (" (%d are Blender-style '.001' suffixes)" % dotted) if dotted else ""
            self.report("warning", "%d node name(s) contain characters Maya does not allow and were "
                        "renamed (they will export with the new names)%s: %s"
                        % (len(self.renamed_invalid), hint,
                           _short_list("%s -> %s" % r for r in self.renamed_invalid)))
        if self.renamed_sibling:
            self.report("warning", "%d node(s) share their name with a sibling; Maya requires unique "
                        "sibling names, so they got a number suffix (index paths are unchanged): %s"
                        % (len(self.renamed_sibling),
                           _short_list("%s -> %s" % r for r in self.renamed_sibling)))

    def _declutter(self):
        """Put helper meshes into (hidden) display layers; export is unaffected."""
        snow = set()
        for mid, m in self.doc.materials.items():
            fid = m.attrs.get("customShaderId")
            fname = self.doc.files.get(int(fid), "") if fid else ""
            if fname.replace("\\", "/").split("/")[-1].lower() == "snowheapshader.xml":
                snow.add(mid)
        groups = visibility.classify(self.doc, self._path, snow)
        hidden = visibility.hide_helpers_enabled() if self.hide_helpers is None else self.hide_helpers
        n = visibility.apply(groups, hidden=hidden, report=self.report)
        if n:
            self.report("info", "%d helper mesh(es) sorted into i3d_* display layers%s. The GIANTS "
                        "exporter ignores display layers, so they can stay hidden when exporting."
                        % (n, " and hidden" if hidden else ""))

    def _classify_skins(self):
        for n in self.doc.walk():
            if n.tag != "Shape":
                continue
            s = self.shapes.get(n.shape_id)
            if s is None or not n.skin_bind_node_ids:
                continue
            if s.is_armature_skin:
                self.armature_bind_ids.update(n.skin_bind_node_ids)
            elif s.is_merge_group:
                self.merge_group_bind_ids.update(n.skin_bind_node_ids)

    # ---------------------------------------------------------------- nodes
    def _path(self, node_id):
        h = self.mobj.get(node_id)
        if h is None or not h.isValid():
            return None
        return om.MDagPath.getAPathTo(h.object()).fullPathName()

    def _create(self, node, parent, as_joint=False, name=None):
        name = name if name is not None else node.name
        safe = VALID_NAME.sub("_", name) or "node"
        if safe[0].isdigit():
            safe = "_" + safe
        if safe != name:
            self.renamed_invalid.append((name, safe))
        if safe in STARTUP_CAMERA_NAMES:
            # The exporter resolves nodes by short name and would hit Maya's own
            # startup camera, silently skipping this node (and shifting index paths).
            new = safe + "_i3d"
            self.report("warning", "Renamed %r -> %r: the name clashes with Maya's startup "
                        "camera and the exporter would skip it" % (name, new))
            safe = new
        fn = om.MFnDagNode()
        obj = fn.create("joint" if as_joint else "transform", safe, parent)
        if fn.name() != safe:
            self.renamed_sibling.append((safe, fn.name()))
        self._set_transform(obj, node)
        if as_joint:
            p = om.MDagPath.getAPathTo(obj).fullPathName()
            cmds.setAttr(p + ".radius", 0.25)
            cmds.setAttr(p + ".segmentScaleCompensate", False)
        return obj

    def _set_transform(self, obj, node):
        ft = om.MFnTransform(obj)
        t = node.translation
        ft.setTranslation(om.MVector(t[0], t[1], t[2]) * self.translate_scale, om.MSpace.kTransform)
        r = node.rotation
        ft.setRotation(om.MEulerRotation(math.radians(r[0]), math.radians(r[1]),
                                         math.radians(r[2]), om.MEulerRotation.kXYZ),
                       om.MSpace.kTransform)
        ft.setScale(node.scale)

    def _build_node(self, node, parent):
        if node.tag == "Note":
            self.report("warning", "Note node %r skipped (not exportable from Maya)" % node.name)
            return
        if node.tag == "TerrainTransformGroup":
            self.report("warning", "Terrain %r skipped (terrains are not supported)" % node.name)
            return

        as_joint = node.tag == "TransformGroup" and node.node_id in self.armature_bind_ids
        obj = self._create(node, parent, as_joint=as_joint)
        self.mobj[node.node_id] = om.MObjectHandle(obj)
        path = om.MDagPath.getAPathTo(obj).fullPathName()

        is_mesh = False
        if node.tag == "Shape":
            is_mesh = self._build_shape(node, obj, path)
        elif node.tag == "Light":
            self._build_light(node, obj, path)
        elif node.tag == "Camera":
            self._build_camera(node, obj, path)
        elif node.tag == "ReferenceNode":
            self._build_reference(node, path)

        if node.attrs.get("visibility", "true").lower() == "false":
            cmds.setAttr(path + ".visibility", False)

        self._apply_node_attrs(node, path, is_mesh)

        for c in node.children:
            self._build_node(c, obj)

    def _apply_node_attrs(self, node, path, is_mesh):
        if node.tag == "TransformGroup" or node.tag == "ReferenceNode":
            values, unknown = attributes.collect_values(node, False, self.report)
            # Plain groups only get attributes that differ from the defaults, just
            # like groups an artist never touched in the exporter UI.
            values = {k: v for k, v in values.items()
                      if v != attributes.ATTR_INFO[k][2]}
            if node.tag == "ReferenceNode":
                values.update(self._reference_values(node))
        elif node.tag == "Shape" and not is_mesh:
            values, unknown = attributes.collect_values(node, False, self.report)
        else:
            values, unknown = attributes.collect_values(node, is_mesh, self.report)
        attributes.apply(path, values)
        # Unmapped attributes are only reported: any extra Maya attribute would be
        # exported as a UserAttribute and change the file.
        ignorable = {k: v for k, v in unknown.items() if k in attributes.MESH_ONLY_ON_GROUP}
        other = {k: v for k, v in unknown.items() if k not in ignorable}
        if ignorable:
            self.report("info", "%s: mesh-only settings on a non-mesh node have no effect "
                        "and are not exported: %s" % (node.name, ", ".join(
                            "%s=%s" % kv for kv in sorted(ignorable.items()))))
        if other:
            self.report("warning", "%s: XML attributes with no Maya exporter equivalent: %s"
                        % (node.name, ", ".join("%s=%s" % kv for kv in sorted(other.items()))))

    # ---------------------------------------------------------------- Shape
    def _build_shape(self, node, obj, path):
        sid = node.shape_id
        if sid in self.splines:
            self._build_spline(node, obj, self.splines[sid])
            return False
        shape = self.shapes.get(sid)
        if shape is None:
            self.report("error", "%s: shapeId %s not found in shapes file" % (node.name, sid))
            return False

        if shape.is_merge_group and node.skin_bind_node_ids:
            self.deferred_merge_groups.append((node, shape))
            return True   # geometry placed later
        if (shape.generic_data is not None and not shape.has_skin
                and shape.entity_type_int == 1 and self._merge_children_slots(shape) > 1):
            self.deferred_merge_children.append((node, shape))
            return False

        existing = self.mesh_of_shape.get(sid)
        if existing is not None:
            # Same shapeId used again -> Maya instance (exports as shared shape).
            shape_path, info = existing
            # Instance through the API: 'cmds.parent -addObject' during File > Import
            # makes Maya's own UI scripts print "Error while parsing arguments".
            om.MFnDagNode(obj).addChild(shape_path.node(), om.MFnDagNode.kNextPos, True)
            inst_shape = None
            for s in cmds.listRelatives(path, shapes=True, fullPath=True) or []:
                if om.MSelectionList().add(s).getDependNode(0) == shape_path.node():
                    inst_shape = s
            if inst_shape is None:
                self.report("error", "%s: could not instance shape %s"
                            % (node.name, shape_path.fullPathName()))
                return False
        else:
            dag, info = mesh_builder.build_mesh(shape, mesh_builder.full_piece(shape), obj,
                                                node.name + "Shape", self.report)
            if dag is None:
                return False
            om.MFnDependencyNode(dag.node()).setName(VALID_NAME.sub("_", node.name) + "Shape")
            info["shape"] = shape
            self.mesh_of_shape[sid] = (dag, info)
            inst_shape = dag.fullPathName()
            if shape.has_skin and shape.is_armature_skin:
                self.deferred_skins.append((node, shape, inst_shape, info))
            if shape.options_high_bits & i3d_shapes_models.SHAPE_HIGH_BIT_CPU_MESH and \
                    "cpuMesh" not in node.attrs:
                node.attrs["cpuMesh"] = "true"

        self._mesh_shape_flags(node, inst_shape)
        self._assign_materials(node, inst_shape, info["faces_per_subset"], len(shape.subsets),
                                      shape.material_slot_names)
        if existing is None and self._is_physics(node):
            self._quad_collision(node, inst_shape, info)
        return True

    def _is_flat_shaded(self, info):
        """True if every corner normal equals its triangle's face normal."""
        shape = info.get("shape")
        if shape is None or shape.normals is None:
            return True
        P, N = shape.positions, shape.normals
        for t in shape.triangles:
            a, b, c = P[t.p1 - 1], P[t.p2 - 1], P[t.p3 - 1]
            u = (b.x - a.x, b.y - a.y, b.z - a.z)
            v = (c.x - a.x, c.y - a.y, c.z - a.z)
            f = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            L = math.sqrt(f[0] ** 2 + f[1] ** 2 + f[2] ** 2)
            if L < 1e-12:
                continue
            for g in (t.p1, t.p2, t.p3):
                n = N[g - 1]
                if (f[0] * n.x + f[1] * n.y + f[2] * n.z) / L < 0.999:
                    return False
        return True

    @staticmethod
    def _is_physics(node):
        return any(node.attrs.get(k, "false").lower() == "true"
                   for k in ("static", "dynamic", "kinematic", "compoundChild"))

    def _quad_collision(self, node, shape_path, info):
        """Merge coplanar triangle pairs of a physics mesh back into quads.

        The .shapes file only stores triangles. A box imported as 12 triangles
        has two identical face planes per side, and the GIANTS exporter's physics
        cooking then produces zero volume / NaN inertia for some boxes, which makes
        the vehicle fall through the ground in game. As quads (like a Maya cube)
        it cooks correctly. Only exactly coplanar neighbours are merged, so the
        shape is unchanged."""
        if len(info["faces_per_subset"]) > 1:
            self.report("info", "%s: physics mesh with several materials left triangulated"
                        % node.name)
            return
        before = cmds.polyEvaluate(shape_path, face=True)
        flat = self._is_flat_shaded(info)
        cmds.polyQuad(shape_path, angle=0.5, keepGroupBorder=True, keepTextureBorders=False,
                      keepHardEdges=False, worldSpace=False, constructionHistory=False)
        if flat:
            # Merging faces averages the locked normals; restore the original flat look.
            cmds.polyNormalPerVertex(shape_path, unFreezeNormal=True)
            cmds.polySoftEdge(shape_path, angle=0, constructionHistory=False)
        self.collision_quadded += 1
        self.report("info", "%s: collision mesh %d triangles -> %d faces"
                    % (node.name, before, cmds.polyEvaluate(shape_path, face=True)))

    def _mesh_shape_flags(self, node, shape_path):
        for key in ("castsShadows", "receiveShadows"):
            if node.attrs.get(key + "PerInstance", "").lower() == "true":
                continue
            cmds.setAttr("%s.%s" % (shape_path, key), node.attrs.get(key, "false").lower() == "true")

    def _assign_materials(self, node, shape_path, faces_per_subset, num_subsets, slots=None):
        """slots: per-subset FS25 material slot names from the .shapes file. The
        same i3d material used under different slot names becomes one Maya
        material per slot name, because the exporter writes the slot name from
        the material (color configurations look materials up by it)."""
        mids = node.material_ids
        if not mids:
            self.report("warning", "%s: no materialIds, using lambert1" % node.name)
        if len(mids) < num_subsets:
            self.report("warning", "%s: %d material slot(s) but %d materialIds"
                        % (node.name, num_subsets, len(mids)))
        used = sorted(faces_per_subset)
        dag = om.MSelectionList().add(shape_path).getDagPath(0)
        for s in used:
            if len(used) == 1:
                mid = mids[s] if s < len(mids) else (mids[0] if mids else None)
            else:
                mid = mids[s] if s < len(mids) else (mids[-1] if mids else None)
            slot = slots[s] if slots and s < len(slots) else ""
            sg = self.materials.get(mid, slot) if mid is not None else "initialShadingGroup"
            fn_set = om.MFnSet(om.MSelectionList().add(sg).getDependNode(0))
            if len(used) == 1:
                fn_set.addMember((dag, om.MObject.kNullObj))
            else:
                comp = om.MFnSingleIndexedComponent()
                cobj = comp.create(om.MFn.kMeshPolygonComponent)
                comp.addElements(faces_per_subset[s])
                fn_set.addMember((dag, cobj))

    # ------------------------------------------------------------ merge groups
    def _process_merge_groups(self):
        for node, shape in self.deferred_merge_groups:
            self.mg_counter += 1
            mg = self.mg_counter
            bind_ids = node.skin_bind_node_ids
            n_slots = len(bind_ids)
            pieces, cross = mesh_builder.split_by_slot(
                shape, lambda g: shape.blend_indices[g][0], n_slots)
            if cross:
                self.report("info", "%s: %d merge-group triangle(s) span slots"
                            % (node.name, cross))
            render_values, _ = attributes.collect_values(node, True, self.report)
            render_values = {k: v for k, v in render_values.items()
                             if k not in ("i3D_static", "i3D_dynamic", "i3D_kinematic",
                                          "i3D_compound", "i3D_compoundChild",
                                          "i3D_collision", "i3D_collisionFilterGroup",
                                          "i3D_collisionFilterMask", "i3D_trigger")}
            root_path = self._path(bind_ids[0])
            root_world = om.MDagPath.getAPathTo(self.mobj[bind_ids[0]].object()).inclusiveMatrix() \
                if bind_ids[0] in self.mobj else om.MMatrix()
            carrier_is_root = bind_ids[0] == node.node_id
            if not carrier_is_root:
                self.report("info", "%s: merge group root member is node %d (external)"
                            % (node.name, bind_ids[0]))

            for slot, nid in enumerate(bind_ids):
                h = self.mobj.get(nid)
                if h is None:
                    self.report("warning", "%s: merge group member nodeId %d missing" % (node.name, nid))
                    continue
                piece = pieces[slot]
                if not piece.tris:
                    continue
                member_obj = h.object()
                member_dag = om.MDagPath.getAPathTo(member_obj)
                if not shape.no_bind_pose and slot > 0:
                    # Vertices stored in the root member's space.
                    piece.matrix = root_world * member_dag.inclusiveMatrixInverse()
                xml_member = self.doc.nodes_by_id.get(nid)
                mname = (xml_member.name if xml_member else "member") + "Shape"
                dag, info = mesh_builder.build_mesh(shape, piece, member_obj, mname, self.report)
                if dag is None:
                    continue
                om.MFnDependencyNode(dag.node()).setName(VALID_NAME.sub("_", mname))
                spath = dag.fullPathName()
                self._mesh_shape_flags(node, spath)
                self._assign_materials(node, spath, info["faces_per_subset"], len(shape.subsets),
                                      shape.material_slot_names)
                mpath = member_dag.fullPathName()
                if member_obj != self.mobj[node.node_id].object():
                    # Former TransformGroup -> now a mesh member: give it mesh attributes.
                    vals, _ = attributes.collect_values(xml_member, True, self.report)
                    vals.update(render_values)
                    attributes.apply(mpath, vals)
                attributes.save_attr(mpath, "i3D_mergeGroup", mg)
                attributes.save_attr(mpath, "i3D_mergeGroupRoot", slot == 0)
            if not carrier_is_root:
                cpath = self._path(node.node_id)
                for a in ("i3D_mergeGroup", "i3D_mergeGroupRoot"):
                    if cmds.attributeQuery(a, node=cpath, exists=True):
                        cmds.deleteAttr(cpath, attribute=a)
            self.report("info", "%s: merge group %d rebuilt from %d member(s)%s"
                        % (node.name, mg, n_slots, "" if shape.no_bind_pose else " (root space)"))

    # ---------------------------------------------------------- merge children
    @staticmethod
    def _merge_children_slots(shape):
        return len({int(round(g * 32767.0)) for g in shape.generic_data})

    def _process_merge_children(self):
        for node, shape in self.deferred_merge_children:
            slots = sorted({int(round(g * 32767.0)) for g in shape.generic_data})
            index = {g: i for i, g in enumerate(slots)}
            pieces, cross = mesh_builder.split_by_slot(
                shape, lambda v: index.get(int(round(shape.generic_data[v] * 32767.0)), 0),
                len(slots))
            parent_obj = self.mobj[node.node_id].object()
            ppath = self._path(node.node_id)
            for i, piece in enumerate(pieces):
                if not piece.tris:
                    continue
                child_name = "%s_part%02d" % (VALID_NAME.sub("_", node.name), i)
                fn = om.MFnDagNode()
                cobj = fn.create("transform", child_name, parent_obj)
                dag, info = mesh_builder.build_mesh(shape, piece, cobj, child_name + "Shape",
                                                    self.report)
                if dag is None:
                    continue
                spath = dag.fullPathName()
                self._mesh_shape_flags(node, spath)
                self._assign_materials(node, spath, info["faces_per_subset"], len(shape.subsets),
                                      shape.material_slot_names)
                vals, _ = attributes.collect_values(node, True, self.report)
                attributes.apply(om.MDagPath.getAPathTo(cobj).fullPathName(), vals)
            attributes.save_attr(ppath, "i3D_mergeChildren", True)
            self.report("info", "%s: merge-children shape split into %d child mesh(es)"
                        % (node.name, len(slots)))

    # ----------------------------------------------------------------- skins
    def _process_skins(self):
        self._skin_clusters = []
        self._build_skins()
        self._share_bind_pose()

    def _share_bind_pose(self):
        """Maya creates one bindPose per skinCluster, but the GIANTS exporter only
        reads one and warns 'Joint without bind pose found' for joints in the
        others. Put every influence into a single shared bindPose."""
        if len(self._skin_clusters) < 2:
            return
        joints = []
        old_poses = set()
        for sc in self._skin_clusters:
            old_poses.update(cmds.listConnections(sc + ".bindPose", s=True, d=False) or [])
            for j in cmds.skinCluster(sc, q=True, influence=True) or []:
                if j not in joints:
                    joints.append(j)
        if old_poses:
            cmds.delete(list(old_poses))
        bp = cmds.dagPose(joints, save=True, bindPose=True, name="bindPose_i3d")
        for sc in self._skin_clusters:
            cmds.connectAttr(bp + ".message", sc + ".bindPose", force=True)

    def _build_skins(self):
        for node, shape, shape_path, info in self.deferred_skins:
            bind_ids = node.skin_bind_node_ids
            influences = []
            slot_to_inf = {}
            for slot, nid in enumerate(bind_ids):
                p = self._path(nid)
                if p is None:
                    self.report("warning", "%s: skin bind node %d missing" % (node.name, nid))
                    continue
                if p not in influences:
                    influences.append(p)
                slot_to_inf[slot] = influences.index(p)
            if not influences:
                continue
            non_joints = [p for p in influences if cmds.nodeType(p) != "joint"]
            if non_joints:
                self.report("warning", "%s: skin influences that are not joints: %s"
                            % (node.name, ", ".join(non_joints)))
            joints = [p for p in influences if cmds.nodeType(p) == "joint"]
            sc = cmds.skinCluster(joints, shape_path, toSelectedBones=True, bindMethod=0,
                                  maximumInfluences=4, obeyMaxInfluences=False,
                                  normalizeWeights=1,
                                  # The GIANTS validator detects skinning by the node
                                  # name containing 'skinCluster'.
                                  name="skinCluster_" + VALID_NAME.sub("_", node.name))[0]
            # Dual Quaternion is what the GIANTS validator asks for (viewport only;
            # exported weights are unaffected).
            cmds.setAttr(sc + ".skinningMethod", 1)
            self._skin_clusters.append(sc)
            for p in non_joints:
                cmds.skinCluster(sc, edit=True, addInfluence=p, weight=0.0)
            # Influence order inside the skinCluster
            inf_paths = [om.MDagPath.getAPathTo(om.MSelectionList().add(i).getDependNode(0))
                         for i in cmds.skinCluster(sc, q=True, influence=True)]
            inf_index_of = {}
            for k, ip in enumerate(inf_paths):
                inf_index_of[ip.fullPathName()] = k
            slot_to_cluster = {s: inf_index_of[influences[i]] for s, i in slot_to_inf.items()}

            sel = om.MSelectionList()
            sel.add(sc)
            fn_skin = oma.MFnSkinCluster(sel.getDependNode(0))
            mesh_path = om.MSelectionList().add(shape_path).getDagPath(0)
            n_inf = len(inf_paths)
            vsrc = info["vertex_source"]
            weights = om.MDoubleArray(len(vsrc) * n_inf, 0.0)
            for mv, g in enumerate(vsrc):
                for w, bi in zip(shape.blend_weights[g], shape.blend_indices[g]):
                    if w <= 0.0:
                        continue
                    ci = slot_to_cluster.get(bi)
                    if ci is None:
                        continue
                    weights[mv * n_inf + ci] += w
            comp = om.MFnSingleIndexedComponent()
            comp_obj = comp.create(om.MFn.kMeshVertComponent)
            comp.setCompleteData(len(vsrc))
            fn_skin.setWeights(mesh_path, comp_obj, om.MIntArray(range(n_inf)), weights, False)
            self.report("info", "%s: skinned to %d joint(s)" % (node.name, n_inf))

    # --------------------------------------------------------- light / camera
    def _build_light(self, node, obj, path):
        a = node.attrs
        ltype = a.get("type", "point")
        maya_type = {"spot": "spotLight", "point": "pointLight",
                     "directional": "directionalLight"}.get(ltype)
        if maya_type is None:
            self.report("warning", "%s: light type %r unsupported, using pointLight" % (node.name, ltype))
            maya_type = "pointLight"
        shape = cmds.createNode(maya_type, parent=path, name=VALID_NAME.sub("_", node.name) + "Shape")
        shape = path + "|" + shape.split("|")[-1]
        if "color" in a:
            c = [float(x) for x in a["color"].split()][:3]
            cmds.setAttr(shape + ".color", c[0], c[1], c[2], type="double3")
        if "range" in a:
            cmds.setAttr(shape + ".intensity", float(a["range"]))
        cmds.setAttr(shape + ".emitDiffuse", a.get("emitDiffuse", "true").lower() == "true")
        cmds.setAttr(shape + ".emitSpecular", a.get("emitSpecular", "true").lower() == "true")
        if maya_type == "spotLight":
            if "coneAngle" in a:
                cmds.setAttr(shape + ".coneAngle", float(a["coneAngle"]))
            if "dropOff" in a:
                cmds.setAttr(shape + ".dropoff", float(a["dropOff"]))
        if a.get("castShadowMap", "false").lower() == "true":
            cmds.setAttr(shape + ".useDepthMapShadows", True)
            if "depthMapBias" in a:
                cmds.setAttr(shape + ".dmapBias", float(a["depthMapBias"]))
            if "depthMapResolution" in a:
                cmds.setAttr(shape + ".dmapResolution", int(float(a["depthMapResolution"])))
        if "decayRate" in a:
            try:
                cmds.setAttr(shape + ".decayRate", int(float(a["decayRate"])))
            except RuntimeError:
                pass

    def _build_camera(self, node, obj, path):
        a = node.attrs
        shape = cmds.createNode("camera", parent=path, name=VALID_NAME.sub("_", node.name) + "Shape")
        shape = path + "|" + shape.split("|")[-1]
        if "fov" in a:
            fov = math.radians(float(a["fov"]))
            # The exporter derives fov from focal length and horizontal aperture.
            hfa_mm = cmds.getAttr(shape + ".horizontalFilmAperture") * 25.4
            cmds.setAttr(shape + ".focalLength", hfa_mm / (2.0 * math.tan(fov / 2.0)))
        if a.get("visibility", "true").lower() == "false":
            cmds.setAttr(shape + ".visibility", False)
        if "nearClip" in a:
            cmds.setAttr(shape + ".nearClipPlane", float(a["nearClip"]))
        if "farClip" in a:
            cmds.setAttr(shape + ".farClipPlane", float(a["farClip"]))
        if a.get("orthographic", "false").lower() == "true":
            cmds.setAttr(shape + ".orthographic", True)
            if "orthographicHeight" in a:
                cmds.setAttr(shape + ".orthographicWidth", float(a["orthographicHeight"]))

    # -------------------------------------------------------------- reference
    def _reference_values(self, node):
        vals = {}
        rid = node.attrs.get("referenceId")
        if rid is not None:
            fname = self.doc.files.get(int(rid))
            if fname:
                vals["i3D_referenceFilename"] = fname
        if "referenceChildPath" in node.attrs:
            vals["i3D_referenceChildPath"] = node.attrs["referenceChildPath"]
        if "referenceRuntimeLoaded" in node.attrs:
            vals["i3D_referenceRuntimeLoaded"] = node.attrs["referenceRuntimeLoaded"].lower() == "true"
        return vals

    def _build_reference(self, node, path):
        pass  # attributes added in _apply_node_attrs

    # ---------------------------------------------------------------- spline
    def _build_spline(self, node, obj, spline):
        scale = self.translate_scale / om.MDistance(1.0, om.MDistance.uiUnit()).asUnits(
            om.MDistance.internalUnit())
        pts = [(p.x * scale, p.y * scale, p.z * scale) for p in spline.points]
        if len(pts) < 2:
            self.report("warning", "%s: spline with <2 points skipped" % node.name)
            return
        # The GIANTS exporter writes a curve's CVs as the spline points, so the
        # points become CVs (repeated points are valid CVs). Cubic unless linear
        # or too few points for degree 3.
        if spline.kind == "SPLINE_L":
            degree = 1
        else:
            degree = min(3, len(pts) - 1)
        tmp = cmds.curve(p=pts, d=degree)
        if spline.form_closed:
            tmp = cmds.closeCurve(tmp, ch=False, ps=0, rpo=True)[0]
        shp = cmds.listRelatives(tmp, shapes=True, fullPath=True)[0]
        path = om.MDagPath.getAPathTo(obj).fullPathName()
        cmds.parent(shp, path, relative=True, shape=True)
        cmds.delete(tmp)
        self.report("info", "%s: spline imported as NURBS curve (%d points)" % (node.name, len(pts)))

    # -------------------------------------------------------- user attributes
    def _apply_user_attributes(self):
        type_map = {"boolean": ("bool", None), "integer": ("long", None),
                    "float": ("float", None), "string": (None, "string"),
                    "scriptCallback": (None, "string")}
        for nid, attrs in self.doc.user_attributes.items():
            path = self._path(nid)
            if path is None:
                self.report("warning", "User attributes for missing nodeId %d skipped" % nid)
                continue
            for name, typ, value in attrs:
                at, dt = type_map.get(typ, (None, "string"))
                if typ not in type_map:
                    self.report("warning", "%s: user attribute %s has unknown type %s"
                                % (path, name, typ))
                if typ == "scriptCallback":
                    self.report("warning", "%s: scriptCallback user attribute %r imported as "
                                "string" % (path, name))
                exists = cmds.attributeQuery(name, node=path, exists=True)
                try:
                    if not exists:
                        if at:
                            cmds.addAttr(path, longName=name, attributeType=at)
                        else:
                            cmds.addAttr(path, longName=name, dataType=dt)
                    plug = path + "." + name
                    if typ == "boolean":
                        cmds.setAttr(plug, value.lower() == "true")
                    elif typ == "integer":
                        cmds.setAttr(plug, int(value))
                    elif typ == "float":
                        cmds.setAttr(plug, float(value))
                    else:
                        cmds.setAttr(plug, value, type="string")
                except RuntimeError as e:
                    self.report("warning", "%s: user attribute %s failed: %s" % (path, name, e))


def _short_list(items, limit=12):
    items = list(items)
    s = ", ".join(items[:limit])
    if len(items) > limit:
        s += ", ... (+%d more)" % (len(items) - limit)
    return s


def _ranges(ids):
    ids = sorted(ids)
    out = []
    start = prev = ids[0]
    for i in ids[1:]:
        if i == prev + 1:
            prev = i
            continue
        out.append("%d:%d" % (start, prev) if start != prev else str(start))
        start = prev = i
    out.append("%d:%d" % (start, prev) if start != prev else str(start))
    return out
