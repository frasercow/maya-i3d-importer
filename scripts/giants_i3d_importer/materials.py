"""Create Maya materials from i3d <Material> elements.

Game shaders (customShaderId -> $data/shaders/xxx.xml) become GLSLShader nodes
running the matching .ogsfx, set up the same way the GIANTS exporter's own tools
do (vehicleShaderTools.__createGLSLVehicleMaterial / I3DUtils.createAndConnectTexture):

  * .shader            absolute path of the .ogsfx
  * .technique         'opaque' or 'alphaBlending'
  * diffuseMap / normalMap / specularMap   <- Texture / Normalmap / Glossmap
  * customTexture_<n>  <- <Custommap name="n">       (+ customParameter_enable_<n>)
  * customParameter_<n><- <CustomParameter name="n"> (+ customParameter_enable_<n>)
  * customShaderVariation / shadingRate enum by name

This gives the real in-game look in the viewport and exports back identically.
Materials without a custom shader become lambert/phong with plain colour/textures.
If a shader's .ogsfx cannot be found, a phong carrying the exporter's string
attributes (customShader, customParameter_*, customTexture_*) is created instead,
which the exporter also understands.
"""
import os
import maya.cmds as cmds

from . import settings

# String attributes the exporter reads from a material node as-is.
PASSTHROUGH_MATERIAL_ATTRS = (
    "slotName", "referenceMaterial", "reflectionMapShapesObjectMask",
    "reflectionMapLightsObjectMask", "refractionMapWithSSRData",
    "ssrUsePixelColorOnFailedIntersection",
)

MAP_TO_GLSL = {"Texture": "diffuseMap", "Normalmap": "normalMap", "Glossmap": "specularMap"}


class MaterialFactory(object):
    def __init__(self, doc, report, namespace_prefix=""):
        self.doc = doc
        self.report = report
        path, source = settings.find_game_path()
        self.game_path = path or ""
        if path:
            report("info", "Farming Simulator 25 folder: %s (from %s)" % (path, source))
        elif any(f.startswith("$") for f in doc.files.values()):
            report("warning", "Farming Simulator 25 install folder not found, so game "
                   "shaders and $data textures cannot be loaded. Set it under "
                   "GIANTS I3D > Importer settings (or in the GIANTS exporter).")
        self.cache = {}         # materialId -> shadingEngine
        self.by_content = {}    # content key -> shadingEngine
        self._slot = ""         # slot name of the material currently being built
        self.slots_used = {}    # materialId -> set of slot names it was created for
        self.merged = 0
        self.renamed = []       # (xml name, maya name)
        self.file_nodes = {}    # abs path -> file node
        self._glsl_loaded = False

    # ------------------------------------------------------------------ files
    def resolve(self, file_id):
        fname = self.doc.files.get(file_id)
        if fname is None:
            return None, False
        return settings.resolve_path(fname, self.doc.dir, self.game_path)

    def file_node(self, path):
        key = os.path.normcase(os.path.normpath(path))
        node = self.file_nodes.get(key)
        if node and cmds.objExists(node):
            return node
        base = os.path.splitext(os.path.basename(path))[0] or "texture"
        node = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=_safe(base))
        place = cmds.shadingNode("place2dTexture", asUtility=True)
        for a in ("coverage", "translateFrame", "rotateFrame", "mirrorU", "mirrorV", "stagger",
                  "wrapU", "wrapV", "repeatUV", "offset", "rotateUV", "noiseUV",
                  "vertexUvOne", "vertexUvTwo", "vertexUvThree", "vertexCameraOne"):
            cmds.connectAttr(place + "." + a, node + "." + a, force=True)
        cmds.connectAttr(place + ".outUV", node + ".uv", force=True)
        cmds.connectAttr(place + ".outUvFilterSize", node + ".uvFilterSize", force=True)
        cmds.setAttr(node + ".fileTextureName", path, type="string")
        self.file_nodes[key] = node
        return node

    def _texture(self, mat_name, file_id, what):
        path, exists = self.resolve(file_id)
        if path is None:
            self.report("warning", "%s: %s references unknown fileId %s" % (mat_name, what, file_id))
            return None
        if not exists:
            self.report("warning", "%s: texture not found on disk: %s" % (mat_name, path))
        return self.file_node(path)

    # -------------------------------------------------------------- materials
    def get(self, material_id, slot=""):
        """Shading group for an i3d material under a given FS25 slot name.

        One Maya material per (material, slot name): the exporter writes the
        slot name from the material's 'slotName' attribute."""
        slot = slot or ""
        sg = self.cache.get((material_id, slot))
        if sg is not None:
            return sg
        mat = self.doc.materials.get(material_id)
        if mat is None:
            self.report("warning", "materialId %s not defined, using lambert1" % material_id)
            sg = "initialShadingGroup"
        else:
            # Materials that are identical in every respect (name and slot included)
            # are created once and shared. Same name + different content stays separate.
            key = self._content_key(mat, slot)
            sg = self.by_content.get(key)
            if sg is None:
                self._slot = slot
                try:
                    sg = self._build(mat)
                except Exception as e:  # one bad material must not abort the import
                    import traceback
                    self.report("error", "material %r could not be created (%s); using lambert1.\n%s"
                                % (mat.name, e, traceback.format_exc()))
                    sg = "initialShadingGroup"
                self.by_content[key] = sg
            else:
                self.merged += 1
            if slot:
                self.slots_used.setdefault(material_id, set()).add(slot)
        self.cache[(material_id, slot)] = sg
        return sg

    def _content_key(self, mat, slot):
        f = lambda fid: self.doc.files.get(int(fid)) if fid is not None else None
        return (mat.name, slot, tuple(sorted(mat.attrs.items())),
                tuple(sorted((t, f(d.get("fileId")),
                              tuple(sorted((k, v) for k, v in d.items() if k != "fileId")))
                             for t, d in mat.maps.items())),
                tuple(sorted((c.get("name"), f(c.get("fileId"))) for c in mat.custom_maps)),
                tuple(sorted(mat.custom_parameters)),
                tuple(sorted(mat.other_children)))

    def summary(self):
        """Report merges/renames once instead of one warning per material."""
        if self.merged:
            self.report("info", "%d identical duplicate material(s) merged" % self.merged)
        multi = {m: s for m, s in self.slots_used.items() if len(s) > 1}
        if multi:
            self.report("info", "%d material(s) are used under several slot names and were created "
                        "once per slot name so each keeps its slot: %s" % (len(multi), ", ".join(
                            "%s (%s)" % (self.doc.materials[m].name, "/".join(sorted(s)))
                            for m, s in multi.items())))
        if self.renamed:
            self.report("warning", "%d material(s) share a name with a different material and "
                        "were renamed by Maya (textures/parameters are kept): %s"
                        % (len(self.renamed), ", ".join("%s -> %s" % r for r in self.renamed)))

    def _build(self, mat):
        shader_file = None
        if "customShaderId" in mat.attrs:
            fid = int(mat.attrs["customShaderId"])
            shader_file = self.doc.files.get(fid)
            if shader_file is None:
                self.report("warning", "%s: customShaderId %d not in <Files>" % (mat.name, fid))

        if shader_file:
            xml_path, _ = settings.resolve_path(shader_file, self.doc.dir, self.game_path)
            ogsfx = os.path.splitext(xml_path)[0] + ".ogsfx"
            if os.path.isfile(ogsfx) and self._ensure_glsl():
                node = self._build_glsl(mat, ogsfx)
                if node is not None:
                    return self._shading_group(node, mat.name)
            # GIANTS only ships viewport (.ogsfx) versions of vehicleShader/baseShader;
            # other game shaders are set up as phong + customShader, like the exporter UI.
            self.report("info", "%s: %s has no viewport shader, using phong + customShader"
                        % (mat.name, os.path.basename(shader_file)))
            return self._shading_group(self._build_phong(mat, shader_file), mat.name)

        if mat.name == "lambert1" and not mat.maps:
            if "diffuseColor" in mat.attrs:
                _set_color(cmds, "lambert1.color", mat.attrs["diffuseColor"])
            # Maya 2027 scenes default to openPBR on initialShadingGroup, which the
            # GIANTS exporter cannot export. Restore the classic lambert1 hookup.
            cur = cmds.listConnections("initialShadingGroup.surfaceShader", s=True, d=False) or []
            if cur != ["lambert1"]:
                cmds.connectAttr("lambert1.outColor", "initialShadingGroup.surfaceShader", force=True)
                self.report("info", "initialShadingGroup now uses lambert1 (was %s)" % ", ".join(cur))
            return "initialShadingGroup"
        return self._shading_group(self._build_phong(mat, None), mat.name)

    def _ensure_glsl(self):
        if not self._glsl_loaded:
            try:
                if not cmds.pluginInfo("glslShader", q=True, loaded=True):
                    cmds.loadPlugin("glslShader", quiet=True)
                self._glsl_loaded = True
            except RuntimeError:
                self.report("warning", "glslShader plug-in could not be loaded")
        return self._glsl_loaded

    def _shading_group(self, node, name):
        sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=_safe(name) + "SG")
        cmds.connectAttr(node + ".outColor", sg + ".surfaceShader", force=True)
        return sg

    # ------------------------------------------------------------------ GLSL
    def _build_glsl(self, mat, ogsfx):
        node = cmds.shadingNode("GLSLShader", asShader=True, name=_safe(mat.name))
        if node != _safe(mat.name):
            self.renamed.append((mat.name, node))
        cmds.setAttr(node + ".shader", ogsfx.replace("\\", "/"), type="string")
        if not cmds.attributeQuery("customShaderVariation", node=node, exists=True):
            # Shader did not compile (no viewport / batch mode). Without the
            # generated attributes the exporter cannot read parameters.
            self.report("warning", "%s: GLSL shader did not compile (batch mode?), "
                        "falling back to phong" % mat.name)
            cmds.delete(node)
            return None

        alpha = mat.attrs.get("alphaBlending", "false").lower() == "true"
        try:
            cmds.setAttr(node + ".technique", "alphaBlending" if alpha else "opaque", type="string")
        except RuntimeError:
            pass

        variation = mat.attrs.get("customShaderVariation")
        if variation:
            self._set_enum(node, "customShaderVariation", variation, mat.name)
        if "shadingRate" in mat.attrs:
            self._set_enum(node, "shadingRate", mat.attrs["shadingRate"], mat.name)

        for tag, attr in MAP_TO_GLSL.items():
            m = mat.maps.get(tag)
            if m and "fileId" in m:
                tex = self._texture(mat.name, int(m["fileId"]), tag)
                if tex:
                    self._connect(tex, node, attr)
        for tag in mat.maps:
            if tag not in MAP_TO_GLSL:
                self.report("warning", "%s: <%s> is not supported by GLSL materials, ignored"
                            % (mat.name, tag))

        for cm in mat.custom_maps:
            name = cm.get("name")
            attr = "customTexture_" + name
            if not cmds.attributeQuery(attr, node=node, exists=True):
                self.report("warning", "%s: shader has no texture parameter '%s'" % (mat.name, name))
                continue
            tex = self._texture(mat.name, int(cm["fileId"]), "Custommap " + name)
            if tex:
                self._connect(tex, node, attr)
                self._enable(node, name)

        for pname, value in mat.custom_parameters:
            attr = "customParameter_" + pname
            if not cmds.attributeQuery(attr, node=node, exists=True):
                self.report("warning", "%s: shader has no parameter '%s'" % (mat.name, pname))
                continue
            self._set_param(node, attr, value, mat.name)
            self._enable(node, pname)

        self._passthrough(node, mat)
        return node

    def _connect(self, tex, node, attr):
        cmds.setAttr(node + "." + attr, lock=False)
        cmds.connectAttr(tex + ".outColor", node + "." + attr, force=True)

    def _enable(self, node, pname):
        en = "customParameter_enable_" + pname
        if cmds.attributeQuery(en, node=node, exists=True):
            cmds.setAttr(node + "." + en, True)

    def _set_enum(self, node, attr, value, mat_name):
        if not cmds.attributeQuery(attr, node=node, exists=True):
            return
        names = cmds.attributeQuery(attr, node=node, listEnum=True)[0].split(":")
        if value in names:
            cmds.setAttr(node + "." + attr, names.index(value))
        else:
            self.report("warning", "%s: %s '%s' not offered by the shader (%s)"
                        % (mat_name, attr, value, ", ".join(names)))

    def _set_param(self, node, attr, value, mat_name):
        vals = [float(x) for x in value.split()]
        typ = ""
        if cmds.attributeQuery(attr + "_Type", node=node, exists=True):
            typ = cmds.getAttr(node + "." + attr + "_Type") or ""
        try:
            if typ.startswith("float4"):
                for c, v in zip("XYZW", vals + [0.0] * 4):
                    cmds.setAttr("%s.%s%s" % (node, attr, c), v)
            elif typ.startswith("float2"):
                for c, v in zip("XY", vals + [0.0] * 2):
                    cmds.setAttr("%s.%s%s" % (node, attr, c), v)
            elif typ.startswith(("float3", "color3")):
                v = (vals + [0.0] * 3)[:3]
                cmds.setAttr(node + "." + attr, v[0], v[1], v[2], type="double3")
            elif typ.startswith("color4"):
                v = (vals + [0.0] * 4)[:4]
                cmds.setAttr(node + "." + attr, v[0], v[1], v[2], type="double3")
                if cmds.attributeQuery(attr + "A", node=node, exists=True):
                    cmds.setAttr(node + "." + attr + "A", v[3])
            else:
                cmds.setAttr(node + "." + attr, vals[0])
        except RuntimeError as e:
            self.report("warning", "%s: could not set %s=%s (%s): %s" % (mat_name, attr, value, typ, e))

    # ----------------------------------------------------------------- phong
    def _build_phong(self, mat, shader_file):
        # The exporter always writes specularColor for phong, so only use phong when
        # the material actually has specular information.
        use_phong = "specularColor" in mat.attrs or "Glossmap" in mat.maps
        node = cmds.shadingNode("phong" if use_phong else "lambert", asShader=True,
                                name=_safe(mat.name))
        if node != _safe(mat.name):
            self.renamed.append((mat.name, node))
        if "diffuseColor" in mat.attrs:
            _set_color(cmds, node + ".color", mat.attrs["diffuseColor"])
        if "specularColor" in mat.attrs:
            _set_color(cmds, node + ".specularColor", mat.attrs["specularColor"])
        if "emissiveColor" in mat.attrs:
            _set_color(cmds, node + ".incandescence", mat.attrs["emissiveColor"])
        if mat.attrs.get("alphaBlending", "").lower() == "true":
            # The exporter reads phong/lambert alpha blending from the built-in
            # (float) translucence attribute.
            cmds.setAttr(node + ".translucence", 1.0)

        t = mat.maps.get("Texture")
        if t and "fileId" in t:
            tex = self._texture(mat.name, int(t["fileId"]), "Texture")
            if tex:
                cmds.connectAttr(tex + ".outColor", node + ".color", force=True)
        n = mat.maps.get("Normalmap")
        if n and "fileId" in n:
            tex = self._texture(mat.name, int(n["fileId"]), "Normalmap")
            if tex:
                bump = cmds.shadingNode("bump2d", asUtility=True)
                cmds.setAttr(bump + ".bumpInterp", 1)
                if "bumpDepth" in n:
                    cmds.setAttr(bump + ".bumpDepth", float(n["bumpDepth"]))
                cmds.connectAttr(tex + ".outAlpha", bump + ".bumpValue", force=True)
                cmds.connectAttr(bump + ".outNormal", node + ".normalCamera", force=True)
        g = mat.maps.get("Glossmap")
        if g and "fileId" in g:
            tex = self._texture(mat.name, int(g["fileId"]), "Glossmap")
            if tex:
                cmds.connectAttr(tex + ".outColor", node + ".specularColor", force=True)
        e = mat.maps.get("Emissivemap")
        if e and "fileId" in e:
            tex = self._texture(mat.name, int(e["fileId"]), "Emissivemap")
            if tex:
                cmds.connectAttr(tex + ".outColor", node + ".incandescence", force=True)

        self._reflection_refraction(mat, node)

        if shader_file:
            _add_str(node, "customShader", self._relative_shader(shader_file))
            if mat.attrs.get("customShaderVariation"):
                _add_str(node, "customShaderVariation", mat.attrs["customShaderVariation"])
            for pname, value in mat.custom_parameters:
                _add_str(node, "customParameter_" + pname, value)
            for cm in mat.custom_maps:
                fname = self.doc.files.get(int(cm.get("fileId", -1)), "")
                _add_str(node, "customTexture_" + cm.get("name", ""), fname)
            if "shadingRate" in mat.attrs:
                _add_str(node, "shadingRate", mat.attrs["shadingRate"])
        self._passthrough(node, mat)
        return node

    def _reflection_refraction(self, mat, node):
        """<Reflectionmap>/<Refractionmap> as the exporter .mll reads them:
        planar reflection = refractiveIndex != 1 (+ reflectionMapBumpScale attr),
        planar refraction = refractions on (+ refractionMapBumpScale attr)."""
        r = mat.maps.get("Reflectionmap")
        if r is not None:
            if r.get("type", "planar") != "planar" or "fileId" in r:
                self.report("warning", "%s: <Reflectionmap type=%r> is not supported, ignored"
                            % (mat.name, r.get("type")))
            else:
                cmds.setAttr(node + ".refractiveIndex", float(r.get("refractiveIndex", "1")))
                if "bumpScale" in r:
                    _add_str(node, "reflectionMapBumpScale", r["bumpScale"])
                if "resolution" in r:
                    _add_str(node, "i3D_reflectionMap_resolution", r["resolution"])
        f = mat.maps.get("Refractionmap")
        if f is not None:
            cmds.setAttr(node + ".refractions", True)
            if "bumpScale" in f:
                _add_str(node, "refractionMapBumpScale", f["bumpScale"])
            if f.get("coeff", "1") not in ("1", "1.0"):
                self.report("warning", "%s: <Refractionmap coeff=%s> cannot be set from Maya"
                            % (mat.name, f.get("coeff")))

    def _relative_shader(self, shader_file):
        if shader_file.startswith("$"):
            return shader_file
        path, _ = settings.resolve_path(shader_file, self.doc.dir, self.game_path)
        return path

    def _passthrough(self, node, mat):
        for a in PASSTHROUGH_MATERIAL_ATTRS:
            if a in mat.attrs:
                _add_str(node, a, mat.attrs[a])
        slot = self._slot
        if slot and "slotName" not in mat.attrs:
            # FS25 material slot name from the .shapes file (color configurations
            # look materials up by it); the exporter writes it from 'slotName'.
            _add_str(node, "slotName", slot)
        for tag, data in mat.maps.items():
            if data.get("wrap") is not None and tag in ("Texture", "Reflectionmap"):
                _add_str(node, "i3D_%s_wrap" % ("texture" if tag == "Texture" else "reflectionMap"),
                         data["wrap"])
        known = {"customShaderId", "customShaderVariation", "alphaBlending", "shadingRate",
                 "diffuseColor", "specularColor", "emissiveColor"} | set(PASSTHROUGH_MATERIAL_ATTRS)
        for k, v in mat.attrs.items():
            if k not in known:
                self.report("warning", "%s: material attribute %s=%s has no Maya exporter "
                            "equivalent" % (mat.name, k, v))


def _add_str(node, attr, value):
    if not cmds.attributeQuery(attr, node=node, exists=True):
        cmds.addAttr(node, shortName=attr, niceName=attr, longName=attr, dt="string")
    cmds.setAttr(node + "." + attr, str(value), type="string")


def _set_color(cmds_mod, plug, s):
    v = [float(x) for x in s.split()] + [0.0, 0.0, 0.0]
    cmds_mod.setAttr(plug, v[0], v[1], v[2], type="double3")


def _safe(name):
    out = "".join(c if (c.isalnum() or c == "_") else "_" for c in name)
    if not out or out[0].isdigit():
        out = "_" + out
    return out
