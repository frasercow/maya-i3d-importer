"""User settings (stored as Maya optionVars) and path helpers."""
import os
import re

OPT_GAME_PATH = "giantsI3DImporter_gamePath"

# Where the GIANTS Maya exporter keeps its game path (I3DExporter.py):
#   scene node I3DExportSettings.i3D_exportGamePath,
#   project setting / optionVar GIANTS_GAME_DIR.
GIANTS_SETTINGS_NODE = "I3DExportSettings"
GIANTS_SETTINGS_ATTR = "i3D_exportGamePath"
GIANTS_GAME_DIR_VAR = "GIANTS_GAME_DIR"

GAME_FOLDER_NAMES = ("Farming Simulator 25", "Farming Simulator 2025", "FarmingSimulator2025")


def is_game_path(path):
    """True if 'path' looks like an FS25 install (has data/shaders)."""
    return bool(path) and os.path.isdir(os.path.join(path, "data", "shaders"))


def _maya_candidates():
    """(path, source) candidates from Maya: our own setting, then the GIANTS exporter."""
    out = []
    try:
        import maya.cmds as cmds
    except ImportError:
        return out
    if cmds.optionVar(exists=OPT_GAME_PATH):
        out.append((cmds.optionVar(q=OPT_GAME_PATH), "importer setting"))
    try:
        if cmds.objExists(GIANTS_SETTINGS_NODE) and cmds.attributeQuery(
                GIANTS_SETTINGS_ATTR, node=GIANTS_SETTINGS_NODE, exists=True):
            out.append((cmds.getAttr(GIANTS_SETTINGS_NODE + "." + GIANTS_SETTINGS_ATTR),
                        "GIANTS exporter (scene)"))
    except RuntimeError:
        pass
    try:
        out.append((cmds.workspace(variableEntry=GIANTS_GAME_DIR_VAR), "GIANTS exporter (project)"))
    except RuntimeError:
        pass
    if cmds.optionVar(exists=GIANTS_GAME_DIR_VAR):
        out.append((cmds.optionVar(q=GIANTS_GAME_DIR_VAR), "GIANTS exporter (preferences)"))
    return out


def _steam_libraries():
    """All Steam library folders (from the registry + libraryfolders.vdf)."""
    roots = []
    try:
        import winreg
        for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    for name in ("SteamPath", "InstallPath"):
                        try:
                            roots.append(winreg.QueryValueEx(k, name)[0])
                        except OSError:
                            pass
            except OSError:
                pass
    except ImportError:
        pass
    roots.append(r"C:\Program Files (x86)\Steam")
    libs = []
    seen = set()

    def add(p):
        p = os.path.normpath(p)
        if os.path.normcase(p) not in seen:
            seen.add(os.path.normcase(p))
            libs.append(p)

    for root in roots:
        add(root)
        vdf = os.path.join(root, "steamapps", "libraryfolders.vdf")
        if os.path.isfile(vdf):
            try:
                text = open(vdf, encoding="utf-8", errors="ignore").read()
                for p in re.findall(r'"path"\s+"([^"]+)"', text):
                    add(p.replace("\\\\", "\\"))
            except OSError:
                pass
    return libs


def _auto_candidates():
    out = []
    for lib in _steam_libraries():
        out.append((os.path.join(lib, "steamapps", "common", "Farming Simulator 25"), "Steam library"))
    for base in (os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 os.environ.get("ProgramFiles", r"C:\Program Files")):
        for name in GAME_FOLDER_NAMES:
            out.append((os.path.join(base, name), "default install folder"))
    env = os.environ.get("FS25_GAME_PATH")
    if env:
        out.insert(0, (env, "FS25_GAME_PATH"))
    return out


def find_game_path():
    """Return (path, source). path is None if no FS25 install was found."""
    for path, source in _maya_candidates() + _auto_candidates():
        if is_game_path(path):
            return os.path.normpath(path), source
    return None, None


def get_game_path():
    path, _ = find_game_path()
    return path or ""


def set_game_path(path):
    import maya.cmds as cmds
    cmds.optionVar(sv=(OPT_GAME_PATH, path))


def resolve_path(filename, i3d_dir, game_path=None):
    """Turn an i3d File path ($data/..., relative, absolute) into an absolute path.

    Mod-local files are resolved relative to the .i3d exactly as written; only
    '$data/...' needs the game folder. Returns (path, exists). When the exact file
    is missing, the .dds / .png twin is tried, because GIANTS files often reference
    .png while only the .dds ships.
    """
    if game_path is None:
        game_path = get_game_path()
    if filename.startswith("$"):
        if not game_path:
            return filename, False
        p = os.path.join(game_path, filename[1:])
    elif os.path.isabs(filename):
        p = filename
    else:
        p = os.path.join(i3d_dir, filename)
    p = os.path.normpath(p)
    if os.path.isfile(p):
        return p.replace("\\", "/"), True
    base, ext = os.path.splitext(p)
    for alt in (".dds", ".png", ".tga", ".jpg"):
        if alt != ext.lower() and os.path.isfile(base + alt):
            return (base + alt).replace("\\", "/"), True
    return p.replace("\\", "/"), False
