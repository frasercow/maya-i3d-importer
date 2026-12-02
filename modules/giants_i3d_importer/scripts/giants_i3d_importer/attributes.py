"""i3d XML node attributes <-> GIANTS Maya exporter custom attributes (i3D_*).

The table mirrors SETTINGS_ATTRIBUTES in the GIANTS Maya exporter 10.0.1
(I3DExporter.py), and attributes are created exactly the way the exporter UI
creates them (I3DSaveAttributeBool/Int/Float/String/Hex/Enum), so a scene built by
this importer looks to the exporter like one an artist set up by hand.
"""
import maya.cmds as cmds

BOOL, INT, FLOAT, STRING, ENUM, HEX = "bool", "int", "float", "string", "enum", "hex"

MESH, ANY = "mesh", "any"

SHADOW_OPTIONS = ["UseGeometry", "Yes", "No"]
VCR_OPTIONS = ['Auto', '0.5', '1', '2', '4', '8', '16', '32', '64', '128', '256']

# name -> (type, default, nodeTypeFilter, xmlName)
# xmlName None = not written to XML directly (derived / special handling).
ATTRS = [
    ("i3D_static", BOOL, True, MESH, "static"),
    ("i3D_dynamic", BOOL, False, MESH, "dynamic"),
    ("i3D_kinematic", BOOL, False, MESH, "kinematic"),
    ("i3D_compound", BOOL, False, MESH, "compound"),
    ("i3D_compoundChild", BOOL, False, MESH, "compoundChild"),
    ("i3D_collision", BOOL, True, MESH, "collision"),
    ("i3D_collisionFilterGroup", HEX, "0xff", MESH, "collisionFilterGroup"),
    ("i3D_collisionFilterMask", HEX, "0xfffffbff", MESH, "collisionFilterMask"),
    ("i3D_solverIterationCount", INT, 4, MESH, "solverIterationCount"),
    ("i3D_restitution", FLOAT, 0.0, MESH, "restitution"),
    ("i3D_staticFriction", FLOAT, 0.5, MESH, "staticFriction"),
    ("i3D_dynamicFriction", FLOAT, 0.5, MESH, "dynamicFriction"),
    ("i3D_linearDamping", FLOAT, 0.0, MESH, "linearDamping"),
    ("i3D_angularDamping", FLOAT, 0.01, MESH, "angularDamping"),
    ("i3D_density", FLOAT, 1.0, MESH, "density"),
    ("i3D_ccd", BOOL, False, ANY, "ccd"),
    ("i3D_trigger", BOOL, False, MESH, "trigger"),
    ("i3D_splitType", INT, 0, ANY, "splitType"),
    ("i3D_splitMinU", FLOAT, 0.0, ANY, None),
    ("i3D_splitMinV", FLOAT, 0.0, ANY, None),
    ("i3D_splitMaxU", FLOAT, 1.0, ANY, None),
    ("i3D_splitMaxV", FLOAT, 1.0, ANY, None),
    ("i3D_splitUvWorldScale", FLOAT, 1.0, ANY, None),
    ("i3D_excludeFromSSRIntersection", BOOL, False, ANY, "excludeFromSSRIntersection"),
    ("i3D_joint", BOOL, False, ANY, "joint"),
    ("i3D_projection", BOOL, False, ANY, "projection"),
    ("i3D_projDistance", FLOAT, 0.01, ANY, "projDistance"),
    ("i3D_projAngle", FLOAT, 0.01, ANY, "projAngle"),
    ("i3D_xAxisDrive", BOOL, False, ANY, "xAxisDrive"),
    ("i3D_yAxisDrive", BOOL, False, ANY, "yAxisDrive"),
    ("i3D_zAxisDrive", BOOL, False, ANY, "zAxisDrive"),
    ("i3D_drivePos", BOOL, False, ANY, "drivePos"),
    ("i3D_driveForceLimit", FLOAT, 100000.0, ANY, "driveForceLimit"),
    ("i3D_driveSpring", FLOAT, 1.0, ANY, "driveSpring"),
    ("i3D_driveDamping", FLOAT, 0.01, ANY, "driveDamping"),
    ("i3D_breakableJoint", BOOL, False, ANY, "breakableJoint"),
    ("i3D_jointBreakForce", FLOAT, 0.0, ANY, "jointBreakForce"),
    ("i3D_jointBreakTorque", FLOAT, 0.0, ANY, "jointBreakTorque"),
    ("i3D_oc", BOOL, False, ANY, "occluder"),
    ("i3D_nonRenderable", BOOL, False, ANY, "nonRenderable"),
    ("i3D_distanceBlending", BOOL, True, ANY, "distanceBlending"),
    ("i3D_clipDistance", FLOAT, 0.0, ANY, "clipDistance"),
    ("i3D_objectMask", HEX, "0xff", ANY, "objectMask"),
    ("i3D_navMeshMask", HEX, "0xff", ANY, "buildNavMeshMask"),
    ("i3D_doubleSided", BOOL, False, ANY, "doubleSided"),
    ("i3D_materialHolder", BOOL, False, ANY, "materialHolder"),
    ("i3D_castsShadows", ENUM, 0, ANY, None),
    ("i3D_receiveShadows", ENUM, 0, ANY, None),
    ("i3D_renderedInViewports", BOOL, True, ANY, "renderedInViewports"),
    ("i3D_decalLayer", INT, 0, ANY, "decalLayer"),
    ("i3D_mergeGroup", INT, 0, ANY, None),
    ("i3D_mergeGroupRoot", BOOL, False, ANY, None),
    ("i3D_boundingVolume", STRING, "", ANY, "boundingVolume"),
    ("i3D_softShadowsLightSize", FLOAT, 0.05, ANY, "softShadowsLightSize"),
    ("i3D_softShadowsLightDistance", FLOAT, 15.0, ANY, "softShadowsLightDistance"),
    ("i3D_softShadowsDepthBiasFactor", FLOAT, 5.0, ANY, "softShadowsDepthBiasFactor"),
    ("i3D_softShadowsMaxPenumbraSize", FLOAT, 0.5, ANY, "softShadowsMaxPenumbraSize"),
    ("i3D_iesProfileFile", STRING, "", ANY, "iesProfileFile"),
    ("i3D_isLightScattering", BOOL, False, ANY, "scattering"),
    ("i3D_lightScatteringIntensity", FLOAT, 1.0, ANY, "scatteringIntensity"),
    ("i3D_lightScatteringConeAngle", FLOAT, 40.0, ANY, "scatteringConeAngle"),
    ("i3D_lockedGroup", BOOL, False, ANY, "lockedgroup"),
    ("i3D_terrainDecal", BOOL, False, ANY, "terrainDecal"),
    ("i3D_cpuMesh", BOOL, False, ANY, "cpuMesh"),
    ("i3D_mergeChildren", BOOL, False, ANY, None),
    ("i3D_mergeChildrenFreezeTrans", BOOL, False, ANY, None),
    ("i3D_mergeChildrenFreezeRot", BOOL, False, ANY, None),
    ("i3D_mergeChildrenFreezeScale", BOOL, False, ANY, None),
    ("i3D_lod", BOOL, False, ANY, None),
    ("i3D_lod1", FLOAT, 0.0, ANY, None),
    ("i3D_lod2", FLOAT, 0.0, ANY, None),
    ("i3D_lod3", FLOAT, 0.0, ANY, None),
    ("i3D_lodBlending", BOOL, True, ANY, "lodBlending"),
    ("i3D_scaled", BOOL, False, ANY, "scaled"),
    ("i3D_objectDataFilePath", STRING, "", ANY, None),
    ("i3D_objectDataExportPosition", BOOL, True, ANY, None),
    ("i3D_objectDataExportOrientation", BOOL, True, ANY, None),
    ("i3D_objectDataExportScale", BOOL, False, ANY, None),
    ("i3D_objectDataHideFirstAndLastObject", BOOL, False, ANY, None),
    ("i3D_objectDataHierarchicalSetup", BOOL, False, ANY, None),
    ("i3D_minuteOfDayStart", INT, 0, ANY, "minuteOfDayStart"),
    ("i3D_minuteOfDayEnd", INT, 0, ANY, "minuteOfDayEnd"),
    ("i3D_dayOfYearStart", INT, 0, ANY, "dayOfYearStart"),
    ("i3D_dayOfYearEnd", INT, 0, ANY, "dayOfYearEnd"),
    ("i3D_weatherRequiredMask", HEX, "0x0", ANY, "weatherRequiredMask"),
    ("i3D_weatherPreventMask", HEX, "0x0", ANY, "weatherPreventMask"),
    ("i3D_viewerSpacialityRequiredMask", HEX, "0x0", ANY, "viewerSpacialityRequiredMask"),
    ("i3D_viewerSpacialityPreventMask", HEX, "0x0", ANY, "viewerSpacialityPreventMask"),
    ("i3D_renderInvisible", BOOL, False, ANY, "renderInvisible"),
    ("i3D_visibleShaderParameter", FLOAT, 1.0, ANY, "visibleShaderParameter"),
    ("i3D_forceVisibilityCondition", BOOL, False, ANY, "forceVisibilityCondition"),
]

ATTR_INFO = {a[0]: a for a in ATTRS}
XML_TO_ATTR = {a[4]: a[0] for a in ATTRS if a[4]}
# Legacy / alternate spellings seen in the wild.
XML_TO_ATTR.update({
    "navMeshMask": "i3D_navMeshMask",
    "isLightScattering": "i3D_isLightScattering",
    "lightScatteringIntensity": "i3D_lightScatteringIntensity",
    "lightScatteringConeAngle": "i3D_lightScatteringConeAngle",
    "lockedGroup": "i3D_lockedGroup",
    "visibleShaderParam": "i3D_visibleShaderParameter",
})

# XML attributes consumed elsewhere (geometry, materials, lights, cameras, ...).
HANDLED_ELSEWHERE = {
    "shapeId", "materialIds", "skinBindNodeIds", "visibility", "castsShadows",
    "receiveShadows", "castsShadowsPerInstance", "receiveShadowsPerInstance",
    "lodDistance", "splitUvs", "referenceId", "referenceChildPath",
    "referenceRuntimeLoaded",
    # Light
    "type", "color", "emitDiffuse", "emitSpecular", "range", "coneAngle", "dropOff",
    "castShadowMap", "depthMapBias", "depthMapSlopeScaleBias", "depthMapSlopeClamp",
    "depthMapResolution", "shadowFarDistance", "shadowExtrusionDistance",
    "shadowPerspective", "numShadowMapSplits", "shadowMapSplitDistance0",
    "shadowMapSplitDistance1", "shadowMapSplitDistance2", "shadowMapSplitDistance3",
    "decayRate", "lightShaftsDensity",
    # Camera
    "fov", "nearClip", "farClip", "orthographic", "orthographicHeight",
    # Merge-children vertex compression
    "vertexCompressionRange",
}

# Collision attributes are only meaningful when the XML node is a physics shape.
PHYSICS_FLAGS = ("i3D_static", "i3D_dynamic", "i3D_kinematic")


def _remove(node, attr):
    if cmds.attributeQuery(attr, node=node, exists=True):
        cmds.deleteAttr(node, attribute=attr)


def save_attr(node, attr, value):
    """Create/overwrite an i3D_* attribute exactly like the GIANTS exporter UI."""
    typ = ATTR_INFO[attr][1] if attr in ATTR_INFO else STRING
    default = ATTR_INFO[attr][2] if attr in ATTR_INFO else None
    full = node + "." + attr
    _remove(node, attr)
    kw = dict(shortName=attr, niceName=attr, longName=attr)
    if typ == BOOL:
        cmds.addAttr(node, at="bool", defaultValue=bool(default), **kw)
        cmds.setAttr(full, bool(value))
    elif typ == INT:
        cmds.addAttr(node, at="long", **kw)
        cmds.setAttr(full, int(value))
    elif typ == FLOAT:
        cmds.addAttr(node, at="float", **kw)
        cmds.setAttr(full, float(value))
    elif typ == ENUM:
        opts = VCR_OPTIONS if attr == "i3D_vertexCompressionRange" else SHADOW_OPTIONS
        cmds.addAttr(node, at="enum", en=":".join(opts), **kw)
        cmds.setAttr(full, int(value))
    elif typ == HEX:
        cmds.addAttr(node, dt="string", **kw)
        v = str(value).strip().lower()
        if not v.startswith("0x"):
            try:
                v = hex(int(v, 0))
            except ValueError:
                v = "0x" + v
        cmds.setAttr(full, v, type="string")
    else:
        cmds.addAttr(node, dt="string", **kw)
        cmds.setAttr(full, str(value), type="string")


def convert(attr, raw):
    typ = ATTR_INFO[attr][1]
    if typ == BOOL:
        return str(raw).strip().lower() in ("true", "1", "yes")
    if typ == INT:
        return int(str(raw).strip(), 0)
    if typ == FLOAT:
        return float(raw)
    return raw


def collect_values(xml_node, is_mesh, report):
    """Return {i3D_attr: value} for an XML node, ready for save_attr.

    Includes defaults for every attribute applicable to the node type (like the
    exporter UI's 'Apply' does) so the exporter never falls back to a default that
    differs from what the XML says (e.g. i3D_static defaults to True, but a visual
    mesh without collision must be non-static).
    """
    attrs = xml_node.attrs
    values = {}
    for name, typ, default, filt, _xml in ATTRS:
        if filt == MESH and not is_mesh:
            continue
        values[name] = default

    if is_mesh:
        # Rigid body type: absent in XML means "no rigid body". collision is only
        # written by the exporter when false, so absent means true.
        values["i3D_static"] = False

    unknown = {}
    for key, raw in attrs.items():
        if key in HANDLED_ELSEWHERE:
            continue
        attr = XML_TO_ATTR.get(key)
        if attr is None:
            unknown[key] = raw
            continue
        if ATTR_INFO[attr][3] == MESH and not is_mesh:
            unknown[key] = raw
            continue
        try:
            values[attr] = convert(attr, raw)
        except (ValueError, TypeError):
            report("warning", "%s: cannot convert %s=%r" % (xml_node.name, key, raw))
            unknown[key] = raw

    if "lodDistance" in attrs:
        parts = attrs["lodDistance"].split()
        values["i3D_lod"] = True
        for i, p in enumerate(parts[1:4], start=1):
            try:
                values["i3D_lod%d" % i] = float(p)
            except ValueError:
                pass

    if "splitUvs" in attrs:
        keys = ("i3D_splitMinU", "i3D_splitMinV", "i3D_splitMaxU", "i3D_splitMaxV",
                "i3D_splitUvWorldScale")
        for k, p in zip(keys, attrs["splitUvs"].split()):
            try:
                values[k] = float(p)
            except ValueError:
                pass

    for key, per_inst in (("castsShadows", "castsShadowsPerInstance"),
                          ("receiveShadows", "receiveShadowsPerInstance")):
        if attrs.get(per_inst, "").lower() == "true":
            on = attrs.get(key, "false").lower() == "true"
            values["i3D_" + key] = SHADOW_OPTIONS.index("Yes" if on else "No")

    if "vertexCompressionRange" in attrs:
        try:
            values["i3D_vertexCompressionRange"] = VCR_OPTIONS.index(
                _fmt_vcr(attrs["vertexCompressionRange"]))
        except ValueError:
            unknown["vertexCompressionRange"] = attrs["vertexCompressionRange"]

    return values, unknown


def _fmt_vcr(v):
    f = float(v)
    return str(int(f)) if f.is_integer() else str(f)


def apply(node, values):
    for attr, value in values.items():
        save_attr(node, attr, value)


# Mesh-only settings that GIANTS Editor sometimes leaves on groups; the Maya
# exporter never writes them for non-mesh nodes and they have no effect there.
MESH_ONLY_ON_GROUP = {a[4] for a in ATTRS if a[3] == MESH and a[4]}
