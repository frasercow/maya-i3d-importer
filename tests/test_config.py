"""Local paths for the test tools, read from environment variables.

    GIANTS_EXPORTER_DIR  folder containing I3DExporter2027-x64.mll (GIANTS Maya exporter 10.0.x)
    FS25_GAME_PATH       Farming Simulator 25 install folder
"""
import os

EXPORTER_DIR = os.environ.get("GIANTS_EXPORTER_DIR", "")
GAME_PATH = os.environ.get("FS25_GAME_PATH",
                           r"C:\Program Files (x86)\Steam\steamapps\common\Farming Simulator 25")


def exporter_dir():
    if not EXPORTER_DIR or not os.path.isdir(EXPORTER_DIR):
        raise RuntimeError("Set GIANTS_EXPORTER_DIR to the GIANTS Maya exporter folder "
                           "(the one containing I3DExporter2027-x64.mll)")
    return EXPORTER_DIR
