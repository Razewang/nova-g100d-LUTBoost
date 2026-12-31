"""Freeze a portable Windows folder and test the frozen Qt application."""
from pathlib import Path
import importlib.metadata
import os
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BUILD = HERE / ".build"
NAME = "NOVA LUT Studio"
APP = HERE / "out" / NAME


def build():
    subprocess.run([sys.executable, "-B", "-m", "PyInstaller", "--noconfirm",
                    "--windowed", "--onedir", "--noupx", "--name", NAME,
                    "--workpath", str(BUILD/"work"), "--specpath", str(BUILD),
                    "--distpath", str(APP.parent), "--icon", str(HERE/"nova.ico"),
                    "--add-data", str(HERE/"photo_stats.npz") + os.pathsep + ".",
                    "--exclude-module", "PyQt6", "--exclude-module", "tkinter",
                    "--exclude-module", "matplotlib", "--exclude-module", "scipy",
                    "--exclude-module", "PIL", "--exclude-module", "pandas",
                    str(HERE/"studio.py")], cwd=HERE, check=True)
    notices = APP/"licenses"
    shutil.copytree(HERE/"licenses", notices, dirs_exist_ok=True)
    for name in ("Gate-LICENSE.txt","Gate-NOTICES.md"):
        shutil.copyfile(HERE/name, notices/name)
    for pkg in ("numpy", "pyinstaller"):
        dist = importlib.metadata.distribution(pkg)
        for f in dist.files:
            if ".dist-info/licenses/" in str(f):
                dest = notices / pkg / str(f).split(".dist-info/licenses/")[1]
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(dist.locate_file(f), dest)
    shutil.copyfile(Path(sys.base_prefix)/"LICENSE.txt", notices/"Python.txt")
    subprocess.run([str(APP/(NAME+".exe")), "--self-test"],
                   cwd=APP, check=True, timeout=90, creationflags=subprocess.CREATE_NO_WINDOW)
    print("PASS frozen desktop import, Chinese metadata, dual fit and export")


if __name__ == "__main__":
    build()
