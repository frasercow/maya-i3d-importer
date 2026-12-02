"""GIANTS I3D importer for Autodesk Maya (Farming Simulator 25).

    import giants_i3d_importer
    giants_i3d_importer.import_i3d(r"C:/path/to/vehicle.i3d")
"""
__version__ = "0.1.0"


def import_i3d(path, game_path=None, hide_helpers=None):
    from . import importer
    return importer.import_i3d(path, game_path=game_path, hide_helpers=hide_helpers)
