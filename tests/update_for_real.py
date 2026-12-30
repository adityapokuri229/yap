"""Builds two versions of a small app the way yap is built, and lets the first update itself to the second.

Needs PyInstaller. The release workflow runs it on Windows and macOS: python tests/update_for_real.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import updater  # noqa: E402

FOLDER = os.path.join(os.path.expanduser("~"), "yap-update-test")  # also in update_app.py
MAC = sys.platform == "darwin"
updater.FROZEN = True
ASSET = updater._asset_name() if sys.platform != "linux" else "yap-windows.exe"


def build(version):
    work = tempfile.mkdtemp()
    with open(os.path.join(work, "test_version.py"), "w") as f:
        f.write(f'VERSION = "{version}"\n')
    subprocess.run([sys.executable, "-m", "PyInstaller", "--windowed" if MAC else "--onefile", "--noconfirm", "--log-level", "ERROR",
                    "--name", "yap", "--paths", work, "--paths", os.path.join(HERE, ".."), "--distpath", work,
                    "--workpath", os.path.join(work, "w"), "--specpath", work, os.path.join(HERE, "update_app.py")], check=True)
    app = os.path.join(work, "yap.app" if MAC else "yap.exe" if sys.platform == "win32" else "yap")
    if MAC:
        subprocess.run(["codesign", "--force", "--deep", "-s", "-", app], check=True)
    return app


def main():
    shutil.rmtree(FOLDER, ignore_errors=True)
    os.makedirs(FOLDER)
    with ThreadPoolExecutor() as both:
        old, new = both.map(build, ("1.0.0", "2.0.0"))
    asset = os.path.join(FOLDER, ASSET)
    if MAC:
        subprocess.run(["ditto", "-c", "-k", "--keepParent", new, asset], check=True)
    else:
        shutil.copy(new, asset)
    with open(asset, "rb") as f, open(os.path.join(FOLDER, "checksums.txt"), "w") as out:
        out.write(f"{hashlib.sha256(f.read()).hexdigest()}  {ASSET}\n")
    with open(os.path.join(FOLDER, "latest"), "w") as f:
        json.dump({"tag_name": "v2.0.0", "assets": [
            {"name": n, "browser_download_url": f"https://example.com/{n}"} for n in (ASSET, "checksums.txt")]}, f)

    subprocess.Popen([os.path.join(old, "Contents", "MacOS", "yap") if MAC else old])
    notes, until = "", time.monotonic() + 60
    while "started 2.0.0" not in notes and "still" not in notes and time.monotonic() < until:
        time.sleep(1)
        path = os.path.join(FOLDER, "notes.txt")
        notes = open(path).read() if os.path.exists(path) else ""
    print(notes)
    time.sleep(3)
    shutil.rmtree(FOLDER, ignore_errors=True)
    sys.exit(0 if "started 2.0.0" in notes else 1)


if __name__ == "__main__":
    main()
