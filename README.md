# GIANTS I3D importer for Maya 2027 (FS25)

Imports a Farming Simulator 25 `.i3d` + `.i3d.shapes` into Autodesk Maya so it can
be edited and re-exported with the official GIANTS Maya exporter (10.0.1) without
losing data: hierarchy, collisions and physics settings, materials with the real game
shaders, skinned meshes, merge groups, splines, lights, cameras and user attributes.

Made by **FraserCow Modding** –
[YouTube](https://www.youtube.com/@FraserCow) ·
[Facebook](https://www.facebook.com/frasercowmodding/) ·
[itch.io](https://frasercowmodding.itch.io/) ·
[Patreon](https://www.patreon.com/cw/FraserCowModding)

This Maya importer was developed by FraserCow Modding with
[Claude Code](https://claude.com/claude-code). Its `.i3d.shapes` decoder comes from
Nadine Brinkmann's
[Blender i3d Importer](https://github.com/nadine-brinkmann/blender-i3d-importer),
which also served as the reference for handling merge groups, merge children and i3d
attributes. Nadine's decoder is a Python port of Donkie's
[I3DShapesTool](https://github.com/Donkie/I3DShapesTool). See [Credits](#credits).

![A Farming Simulator 25 implement imported into Maya with its game materials, and the GIANTS I3D menu](docs/screenshot.webp)

## Requirements
* Autodesk Maya 2027 (Windows)
* Farming Simulator 25 installed (for the game shaders and shared textures)
* The [GIANTS Maya exporter](https://gdn.giants-software.com/) 10.0.x for re-exporting

## Install
1. Download the latest **`giants_i3d_importer_maya2027_vX.Y.Z.zip`** from the
   [**Releases** page](https://github.com/frasercow/maya-i3d-importer/releases/latest)
   and unzip it.
2. Drag the **`modules`** folder from it into **`Documents\maya\`**. If you already
   have a `modules` folder there, let Windows merge them. You should end up with
   `Documents\maya\modules\giants_i3d_importer.mod` next to a
   `Documents\maya\modules\giants_i3d_importer\` folder.
3. Start Maya → **Windows → Settings/Preferences → Plug-in Manager** → find
   `giantsI3DImport.py` and tick **Loaded** and **Auto load** (one time only; Maya
   remembers it).
4. The Farming Simulator 25 folder (needed for game shaders and `$data/...`
   textures) is found automatically: from the GIANTS exporter's game path setting,
   then from your Steam libraries. To override it use
   **GIANTS I3D → Importer settings…**. Textures inside the mod are always loaded
   relative to the `.i3d`, exactly as the file references them.
5. Import with **File → Import…** (file type **GIANTS I3D**) or **GIANTS I3D → Import i3d…**.

Set Maya's working units to metres before importing.

## Helper objects (decluttered view)
By default the import puts helper meshes into hidden display layers so the
model is easy to work on:

| Layer | Contents |
|---|---|
| `i3d_collisions` | nonRenderable collision / trigger meshes |
| `i3d_helpers` | other nonRenderable meshes (fill volumes, emitters, …) |
| `i3d_snow` | snow-heap meshes |
| `i3d_lod_hidden` | LOD levels 1+ (LOD0 stays visible) |

Toggle them in Maya's Layer Editor or with **GIANTS I3D → Show / Hide all
helpers**. The GIANTS exporter ignores display layers, so **no "prepare for export"
step is needed**: export with them hidden. Only the mesh shapes are layered, never
transforms, so hiding a collision root never hides the vehicle underneath. Nodes that
are invisible in the i3d itself (`visibility="false"`) stay hidden through Maya's real
visibility. Turn the behaviour off with **GIANTS I3D → Hide helpers on import**.

## What is imported
| i3d | Maya |
|---|---|
| TransformGroup / Shape / Light / Camera hierarchy, order, transforms, visibility | transforms, meshes, spot/point/directional lights, cameras |
| node attributes (physics, collision group/mask, clip distance, LOD, masks, …) | `i3D_*` attributes, created exactly like the exporter UI does |
| geometry: normals (locked), up to 4 UV sets, vertex colours, material subsets | welded, editable mesh; re-exports to the same vertex streams |
| collision meshes | rebuilt as quads so the exporter cooks valid physics |
| shared `shapeId` | Maya instances |
| skinned meshes (`skinBindNodeIds`, 4 weights) | joints + skinCluster with exact weights, one shared bind pose |
| merge groups (single weights) | per-member meshes with `i3D_mergeGroup` / `i3D_mergeGroupRoot` |
| merge children (generic data) | group with `i3D_mergeChildren` + one child mesh per part |
| splines | NURBS curves whose CVs are the spline points |
| game-shader materials | `GLSLShader` running the game `.ogsfx`, with textures, Custommaps, CustomParameters, variation, shading rate, alpha blending |
| FS25 material slot names (color configurations) | `slotName` on the material |
| other materials | lambert / phong (+ `customShader` attributes for other game shaders) |
| UserAttributes | dynamic attributes of the same type |

Verified by full round trip (import → GIANTS export → semantic diff, plus in-game
testing) on FS25 vehicles, implements and placeables, including merge groups, skinned
hoses, vertex colours, 3 UV sets, splines and many collision setups.

## Known differences after a round trip
* Zero-area (degenerate) triangles are dropped. Maya cannot represent them.
* Materials identical in every respect are merged into one. Materials that share a
  name but differ stay separate and get Maya's `name1` suffix; faces keep their
  correct material.
* A material used under several slot names (e.g. a paint used for both `ROOF` and
  `WALL`) becomes one Maya material per slot name, so color configurations keep
  working; the exported file then lists that material once per slot.
* Names Maya cannot store (Blender-style `Cube.001`, spaces, …) become `Cube_001`;
  sibling nodes with the same name get a number suffix (index paths are unchanged).
  All renames are summarised in the import report.
* Nodes called `persp`/`top`/`front`/`side` are renamed `<name>_i3d`, because the
  exporter would otherwise confuse them with Maya's startup cameras and drop them.
* The exporter writes tangents only for materials with a `<Normalmap>`.
* Texture paths are written with the extension of the file found on disk (`.dds`
  instead of `.png`). The game treats both the same.
* Camera `visibility="false"` and `orthographicHeight` are not written by the exporter.
* Light settings only GIANTS Editor writes (`depthMapSlopeClamp`,
  `depthMapSlopeScaleBias`, `shadowFarDistance`, `shadowExtrusionDistance`) are dropped.
* Physics settings GIANTS Editor sometimes leaves on plain groups (e.g.
  `collision="false"` on a TransformGroup) have no effect and are not exported.
* Merge groups made by other tools come back with the Maya exporter's standard
  merge-group flag (`0xC0000000`).
* Game shaders other than vehicleShader/baseShader (tireMud, glow, mirror, building,
  …) have no viewport version from GIANTS; they import as phong + `customShader`
  attributes, the same setup the exporter UI uses, and export unchanged.
* GLSL materials only build with a viewport (not in `mayapy` batch mode).
* When a mod contains instanced meshes (several nodes sharing one mesh), Maya's own
  interface scripts may print `Error: Error while parsing arguments.` once per instance
  right after File → Import. It comes from Maya, not the importer, and does not affect
  the imported scene or the export.

Unmapped XML attributes are listed in the import report but not added to the scene,
because any extra attribute would be exported as a UserAttribute.

## Tests (`tests/`)
Developer tools; they need two environment variables:
`GIANTS_EXPORTER_DIR` (folder with `I3DExporter2027-x64.mll`) and `FS25_GAME_PATH`.

* `roundtrip.ps1 -Src mod.i3d -OutDir out` – imports in GUI Maya, exports with the
  GIANTS exporter and writes a semantic diff (`diff.txt`).
* `compare_i3d.py a.i3d b.i3d` – the semantic diff on its own (geometry, materials,
  slot names, splines, collision volumes and cooked physics data).
* `check_physics.py file.i3d` – flags collision shapes with broken cooked physics.

Test output goes to `tests/out/`, which is git-ignored: never commit mods or game
assets.

## Credits
* **FraserCow Modding** – Maya importer, developed with
  [Claude Code](https://claude.com/claude-code) (Anthropic's AI coding assistant),
  which wrote most of the code and its round-trip test tools.
  [YouTube](https://www.youtube.com/@FraserCow) ·
  [Facebook](https://www.facebook.com/frasercowmodding/) ·
  [itch.io](https://frasercowmodding.itch.io/) ·
  [Patreon](https://www.patreon.com/cw/FraserCowModding)
* **Nadine Brinkmann** – [Blender i3d Importer](https://github.com/nadine-brinkmann/blender-i3d-importer)
  (GPL-3.0):
  * the complete `.i3d.shapes` decoder used by this importer
    (`i3d_shapes_reader.py`, `i3d_shapes_models.py`, `_cipher_keys.py`), including
    Nadine's own fixes for FS22 padding, FS25 material slot names, tree shapes and
    merge-group vertex spaces;
  * the Blender i3d Importer was the reference for splitting merge groups and merge children,
    reading skin bindings, and mapping GIANTS Editor attribute names to the exporter's.
* **Daniel Hultgren (Donkie)** – [I3DShapesTool](https://github.com/Donkie/I3DShapesTool)
  (MIT): the original C# `.i3d.shapes` decoder that Nadine's Python decoder is ported from.

Farming Simulator, GIANTS Editor and the GIANTS Maya exporter are products of GIANTS
Software GmbH. This project is not affiliated with or endorsed by GIANTS Software and
contains none of their code or game assets.

## License
GNU General Public License v3.0 – see [LICENSE](LICENSE) and [NOTICE](NOTICE).
