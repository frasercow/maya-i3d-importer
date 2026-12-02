"""Maya plug-in: adds "GIANTS I3D" to File > Import (file type filter *.i3d)
and a "GIANTS I3D" menu with Import / Settings.

Uses the classic API (OpenMayaMPx) because API 2.0 has no MPxFileTranslator.
"""
import os
import sys

import maya.OpenMaya as om1
import maya.OpenMayaMPx as ompx
import maya.cmds as cmds

TRANSLATOR_NAME = "GIANTS I3D"
MENU_NAME = "giantsI3DImporterMenu"


def _add_scripts_path(plugin_dir):
    # The .mod file already puts scripts/ on the path; this covers loading the
    # plug-in directly from the Plug-in Manager without the module installed.
    scripts = os.path.normpath(os.path.join(plugin_dir, "..", "scripts"))
    if os.path.isdir(scripts) and scripts not in sys.path:
        sys.path.append(scripts)


def _interactive():
    return om1.MGlobal.mayaState() == om1.MGlobal.kInteractive


class GiantsI3DTranslator(ompx.MPxFileTranslator):
    def haveReadMethod(self):
        return True

    def haveWriteMethod(self):
        return False

    def defaultExtension(self):
        return "i3d"

    def filter(self):
        return "*.i3d"

    def canBeOpened(self):
        return False

    def identifyFile(self, file_obj, buffer, size):
        if file_obj.resolvedFullName().lower().endswith(".i3d"):
            return ompx.MPxFileTranslator.kIsMyFileType
        return ompx.MPxFileTranslator.kNotMyFileType

    def reader(self, file_obj, options, mode):
        import traceback
        try:
            import giants_i3d_importer
            res = giants_i3d_importer.import_i3d(file_obj.resolvedFullName())
        except Exception:
            om1.MGlobal.displayError("[GIANTS I3D] import failed:\n" + traceback.format_exc())
            raise
        _show_summary(res)


def _creator():
    return ompx.asMPxPtr(GiantsI3DTranslator())


SUMMARY_WINDOW = "giantsI3DImportSummary"


def _show_summary(res):
    """Non-modal, fixed-size, scrollable report window.

    A modal confirmDialog grows with its text: with ~200 warnings it became taller
    than the screen, its OK button was unreachable and Maya appeared frozen.
    This window never blocks Maya and always fits on screen."""
    w = [t for l, t in res.messages if l == "warning"]
    e = [t for l, t in res.messages if l == "error"]
    if not (w or e) or not _interactive():
        return
    lines = (["ERROR: " + t for t in e] + ["Warning: " + t for t in w]
             + ["", "--- info ---"] + [t for l, t in res.messages if l == "info"])
    if cmds.window(SUMMARY_WINDOW, exists=True):
        cmds.deleteUI(SUMMARY_WINDOW)
    win = cmds.window(SUMMARY_WINDOW, title="GIANTS I3D import", widthHeight=(760, 420),
                      sizeable=True)
    form = cmds.formLayout()
    head = cmds.text(label="Imported in %.1fs with %d error(s) and %d warning(s). "
                           "Import is complete; this window can stay open." % (res.seconds, len(e), len(w)),
                     align="left")
    field = cmds.scrollField(text="\n".join(lines), editable=False, wordWrap=False)
    close = cmds.button(label="Close", command=lambda *_: cmds.deleteUI(SUMMARY_WINDOW))
    cmds.formLayout(form, edit=True,
                    attachForm=[(head, "top", 8), (head, "left", 8), (head, "right", 8),
                                (field, "left", 8), (field, "right", 8),
                                (close, "left", 8), (close, "right", 8), (close, "bottom", 8)],
                    attachControl=[(field, "top", 6, head), (field, "bottom", 6, close)])
    cmds.showWindow(win)
    cmds.window(win, edit=True, widthHeight=(760, 420))  # ignore any saved oversized prefs


def _import_dialog(*_):
    files = cmds.fileDialog2(fileFilter="GIANTS i3d (*.i3d)", fileMode=1, caption="Import GIANTS i3d")
    if files:
        import giants_i3d_importer
        _show_summary(giants_i3d_importer.import_i3d(files[0]))


def _settings_dialog(*_):
    from giants_i3d_importer import settings
    res = cmds.promptDialog(title="GIANTS I3D importer",
                            message="Farming Simulator 25 install folder:",
                            text=settings.get_game_path(), button=["OK", "Browse...", "Cancel"],
                            defaultButton="OK", cancelButton="Cancel")
    if res == "OK":
        settings.set_game_path(cmds.promptDialog(q=True, text=True))
    elif res == "Browse...":
        d = cmds.fileDialog2(fileMode=3, caption="Farming Simulator 25 folder")
        if d:
            settings.set_game_path(d[0])


def _build_menu():
    if not _interactive():
        return
    if cmds.menu(MENU_NAME, exists=True):
        cmds.deleteUI(MENU_NAME)
    from giants_i3d_importer import visibility
    cmds.menu(MENU_NAME, label="GIANTS I3D", parent="MayaWindow", tearOff=True)
    cmds.menuItem(label="Import i3d...", command=_import_dialog)
    cmds.menuItem(divider=True, dividerLabel="Helper objects")
    cmds.menuItem(label="Hide helpers on import (collisions, triggers, snow, LOD1+)",
                  checkBox=visibility.hide_helpers_enabled(),
                  command=lambda on: visibility.set_hide_helpers(on),
                  annotation="Puts helper meshes into hidden i3d_* display layers. "
                             "The GIANTS exporter ignores display layers, so export is unaffected.")
    cmds.menuItem(label="Show all helpers", command=lambda *_: _layers(True))
    cmds.menuItem(label="Hide all helpers", command=lambda *_: _layers(False))
    cmds.menuItem(label="Remove helper layers", command=lambda *_: _remove_layers(),
                  annotation="Deletes the i3d_* display layers; their objects become normal visible objects.")
    cmds.menuItem(divider=True)
    cmds.menuItem(label="Importer settings...", command=_settings_dialog)


def _layers(visible):
    from giants_i3d_importer import visibility
    n = visibility.set_all_visible(visible)
    om1.MGlobal.displayInfo("[GIANTS I3D] %s %d helper layer(s)" % ("Showing" if visible else "Hiding", n))


def _remove_layers():
    from giants_i3d_importer import visibility
    n = visibility.remove_layers()
    om1.MGlobal.displayInfo("[GIANTS I3D] Removed %d helper layer(s)" % n)


def initializePlugin(mobj):
    plugin = ompx.MFnPlugin(mobj, "giants_i3d_importer", "0.1.0", "Any")
    _add_scripts_path(plugin.loadPath())
    plugin.registerFileTranslator(TRANSLATOR_NAME, None, _creator)
    if _interactive():
        cmds.evalDeferred(_build_menu)


def uninitializePlugin(mobj):
    plugin = ompx.MFnPlugin(mobj)
    plugin.deregisterFileTranslator(TRANSLATOR_NAME)
    if _interactive() and cmds.menu(MENU_NAME, exists=True):
        cmds.deleteUI(MENU_NAME)
