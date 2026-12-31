"""Auto-update: every few hours, install the latest GitHub release and restart.

Each release ships checksums.txt (SHA-256 of every file); a download is used only if it matches, and only if the new
version starts on this computer (`--self-test`). Always on for installed copies; skipped for git checkouts (developers
update with git).
"""

import hashlib
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
import zipfile

import whisper_core as core

REPO = "adityapokuri229/yap"
FIRST_CHECK_S = 90
EVERY_S = 3600
RETRY_S = 15 * 60  # GitHub couldn't be reached
FROZEN = getattr(sys, "frozen", False)


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": f"yap/{core.__version__}",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout, context=core.secure()) as r:  # noqa: S310 (fixed https URLs)
        return r.read()


def _ver(tag):
    try:
        return tuple(int(x) for x in tag.lstrip("v").split("."))
    except ValueError:
        return (0,)


def _asset_name():
    if sys.platform == "win32":
        return "yap-windows.exe" if FROZEN else None
    if sys.platform == "darwin":
        intel = platform.machine() == "x86_64"
        return ("yap-macos-intel.zip" if intel else "yap-macos.zip") if FROZEN else None
    return "yap-linux.tar.gz"


def _linux_dir():
    return os.path.dirname(os.path.realpath(sys.argv[0]))


def _mac_app():
    return os.path.abspath(os.path.join(os.path.dirname(sys.executable), "..", ".."))  # yap.app


def supported():
    if not _asset_name():
        return False
    if sys.platform == "darwin" and "AppTranslocation" in _mac_app().split(os.sep):
        core.log("no updates: move yap to the Applications folder and open it from there")
        return False
    if sys.platform.startswith("linux") and os.path.isdir(os.path.join(_linux_dir(), ".git")):
        return False  # a developer checkout: update with git pull
    return True


def _download_verified(release, name):
    assets = {a["name"]: a["browser_download_url"] for a in release.get("assets", [])}
    if name not in assets or "checksums.txt" not in assets:
        raise RuntimeError(f"release has no {name} or checksums.txt")
    sums = dict(line.split()[::-1] for line in _get(assets["checksums.txt"]).decode().splitlines() if line.strip())
    data = _get(assets[name], timeout=300)
    if hashlib.sha256(data).hexdigest() != sums.get(name):
        raise RuntimeError(f"checksum mismatch for {name}")
    return data


def _check_starts(cmd):
    """Never swap a working yap for one that can't start here."""
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    r = subprocess.run([*cmd, "--self-test"], env=env, timeout=120, capture_output=True)
    if r.returncode:
        raise RuntimeError(f"the new version doesn't start here: {r.stderr.decode(errors='replace').strip()[-300:]}")


def _swap(new, current):
    """Put `new` where `current` is. The old one is kept until that worked."""
    old = current + ".old"
    if os.path.isdir(old):
        shutil.rmtree(old)
    elif os.path.exists(old):
        os.remove(old)
    os.replace(current, old)  # Windows allows renaming a running .exe, but not overwriting it
    try:
        shutil.move(new, current)
    except OSError:
        if os.path.isdir(current):
            shutil.rmtree(current)
        os.replace(old, current)
        raise
    return old


def _install_linux(data):
    dest = _linux_dir()
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            try:
                tar.extractall(tmp, filter="data")  # refuses paths outside tmp
            except TypeError:  # Python without extraction filters
                if any(m.name.startswith(("/", "..")) or ".." in m.name.split("/") for m in tar.getmembers()):
                    raise RuntimeError("unsafe path in update archive")
                tar.extractall(tmp)
        src = os.path.join(tmp, "yap-linux")
        _check_starts([sys.executable, os.path.join(src, "yap")])
        for name in os.listdir(src):
            s, d = os.path.join(src, name), os.path.join(dest, name)
            if os.path.isdir(s):
                shutil.copytree(s, d, dirs_exist_ok=True)
            else:
                shutil.copy2(s, d + ".new")
                os.replace(d + ".new", d)  # atomic per file
    return [sys.executable, os.path.realpath(sys.argv[0])] + sys.argv[1:]


def _install_windows(data):
    exe = sys.executable
    new = os.path.splitext(exe)[0] + "-new.exe"
    with open(new, "wb") as f:
        f.write(data)
    try:
        _check_starts([new])
        _swap(new, exe)
    finally:
        if os.path.exists(new):
            os.remove(new)
    return [exe]


def _install_macos(data):
    app = _mac_app()
    with tempfile.TemporaryDirectory() as tmp:
        zpath = os.path.join(tmp, "yap.zip")
        with open(zpath, "wb") as f:
            f.write(data)
        subprocess.run(["ditto", "-x", "-k", zpath, tmp], check=True)  # keeps permissions and signature
        new = os.path.join(tmp, "yap.app")
        _check_starts([os.path.join(new, "Contents", "MacOS", "yap")])
        shutil.rmtree(_swap(new, app), ignore_errors=True)
    return ["open", "-n", app]


def newer_release():
    """The latest release if it's newer than this copy, else None."""
    if not supported():
        return None
    release = json.loads(_get(f"https://api.github.com/repos/{REPO}/releases/latest"))
    return release if _ver(release.get("tag_name", "")) > _ver(core.__version__) else None


def install(release, is_busy=lambda: False):
    """Returns the command that starts the new version."""
    core.log(f"update: downloading {release['tag_name']}")
    data = _download_verified(release, _asset_name())
    while is_busy():  # never restart in the middle of a dictation
        time.sleep(1)
    return {"win32": _install_windows, "darwin": _install_macos}.get(sys.platform, _install_linux)(data)


def run_once(is_busy) -> int:
    """Check, and update if there is something new. Returns the seconds until the next check."""
    try:
        release = newer_release()
    except (OSError, ValueError) as e:
        core.log(f"update check failed: {e}")
        return RETRY_S
    if release:
        try:
            cmd = install(release, is_busy)
        except Exception as e:  # noqa: BLE001 (keep this version; try again later)
            core.log(f"update failed: {e}")
            return EVERY_S
        core.log(f"update: installed {release['tag_name']}, restarting")
        restart(cmd)
    return EVERY_S


def restart(cmd):
    core.release_instance()
    if sys.platform.startswith("linux"):
        os.execv(cmd[0], cmd)  # same process (keeps the systemd service)
    # Without the variable, the new .exe would take itself for a part of this one and use its files.
    subprocess.Popen(cmd, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    os._exit(0)


def start(is_busy):
    """Background thread: check shortly after launch, then every few hours."""
    if sys.platform == "win32":
        try:
            os.remove(sys.executable + ".old")
        except OSError:
            pass

    def loop():
        time.sleep(FIRST_CHECK_S)
        due = 0
        while True:
            # Look at the clock every minute: one long sleep would stand still while the laptop does.
            if time.time() >= due or due - time.time() > EVERY_S:
                due = time.time() + run_once(is_busy)
            time.sleep(60)

    threading.Thread(target=loop, daemon=True).start()
