"""Run with the project's dev, llm and desktop extras installed."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def run(*args):
    subprocess.run(args, check=True)


def linux(source, work):
    root = work / "deb"
    shutil.copytree(source, root / "opt" / "adv-detection", symlinks=True)
    launch = root / "usr/share/applications/adv-detection.desktop"
    launch.parent.mkdir(parents=True)
    launch.write_text("""[Desktop Entry]
Type=Application
Name=Adv Detection
Exec=/opt/adv-detection/adv-detection
Terminal=false
Categories=Utility;
""")
    (root / "DEBIAN").mkdir()
    (root / "DEBIAN/control").write_text("""Package: adv-detection
Version: 3.0.0
Architecture: amd64
Maintainer: Adv Detection <maintainers@localhost>
Depends: libc6 (>= 2.39), libx11-6, libxext6, libxrender1, libxft2, libfontconfig1, libgomp1, xdg-utils
Description: Offline Sigma evaluation and analyst workspace
""")
    run("dpkg-deb", "--root-owner-group", "--build", root, "dist/adv-detection-amd64.deb")


def sign(path):
    if thumbprint := os.environ.get("ADV_WINDOWS_CERT"):
        run("signtool", "sign", "/sha1", thumbprint, "/fd", "SHA256", path)
        run("signtool", "verify", "/pa", path)


def build():
    if sys.platform not in ("linux", "win32"):
        raise SystemExit("use desktop/build.sh on macOS")
    Path("dist").mkdir(exist_ok=True)
    Path("build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir="build") as tmp:
        work = Path(tmp).resolve()
        assets = work / "assets"
        run(sys.executable, "desktop/assets.py", assets)
        run(
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--onedir",
            "--name",
            "adv-detection",
            "--specpath",
            work,
            "--workpath",
            work / "work",
            "--distpath",
            "build/native",
            "--paths",
            Path.cwd(),
            "--add-data",
            f"{Path('frontend/dist').resolve()}:frontend/dist",
            "--add-data",
            f"{assets}:.",
            "--collect-all",
            "llama_cpp",
            "--copy-metadata",
            "pysigma",
            "--copy-metadata",
            "pysigma-backend-sqlite",
            "--hidden-import",
            "python_multipart",
            "--hidden-import",
            "multipart",
            "--exclude-module",
            "pytest",
            *(["--hide-console", "hide-early"] if sys.platform == "win32" else []),
            "desktop/portable.py",
        )
        source = Path("build/native/adv-detection")
        run(
            source / ("adv-detection.exe" if sys.platform == "win32" else "adv-detection"),
            "--check",
        )
        if sys.platform == "linux":
            linux(source, work)
        else:
            sign(source / "adv-detection.exe")
            run(
                shutil.which("iscc") or r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
                "desktop/windows.iss",
            )
            sign("dist/Adv-Detection-x64.exe")


if __name__ == "__main__":
    build()
