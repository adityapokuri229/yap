"""Checks for the auto-updater on all three systems, with stand-in releases: python tests/test_update.py"""

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import types
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import updater  # noqa: E402

restarted = []
updater.restart = restarted.append
updater.core.log = lambda text: log.append(text)
real_run, real_platform, real_exe, real_argv = subprocess.run, sys.platform, sys.executable, sys.argv[0]
log = []


def write(path, text, mode="w"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode) as f:
        f.write(text)
    return path


def read(path):
    with open(path) as f:
        return f.read()


def publish(name, data, tag="v99.0.0", checksum=None):
    """A stand-in for GitHub with one release."""
    pages = {f"https://api.github.com/repos/{updater.REPO}/releases/latest": json.dumps(
        {"tag_name": tag, "assets": [{"name": n, "browser_download_url": n} for n in (name, "checksums.txt")]}).encode(),
        name: data, "checksums.txt": f"{checksum or hashlib.sha256(data).hexdigest()}  {name}\n".encode()}
    updater._get = lambda url, timeout=30: pages[url]


def run(system, exe, starts=True):
    """One check, as if on `system`. `starts`: does the new version work there?"""
    def fake_run(cmd, **_):
        if cmd[0] == "ditto":
            with zipfile.ZipFile(cmd[3]) as z:
                z.extractall(cmd[4])
        elif not os.path.exists(cmd[0]):
            raise FileNotFoundError(cmd[0])
        return types.SimpleNamespace(returncode=0 if starts else 1, stderr=b"missing something")

    restarted.clear(), log.clear()
    updater.FROZEN = system != "linux"
    try:
        sys.platform, updater.subprocess.run = system, fake_run
        if system == "linux":
            sys.argv[0] = exe
        else:
            sys.executable = exe
        return updater.run_once(lambda: False)
    finally:
        sys.platform, sys.executable, sys.argv[0], updater.subprocess.run = real_platform, real_exe, real_argv, real_run


def test_windows():
    folder = tempfile.mkdtemp()
    exe = write(os.path.join(folder, "yap-windows.exe"), "old")
    publish("yap-windows.exe", b"new")
    run("win32", exe, starts=False)
    assert read(exe) == "old" and not restarted and os.listdir(folder) == ["yap-windows.exe"], "a broken one isn't used"
    run("win32", exe)
    assert read(exe) == "new" and restarted == [[exe]]
    publish("yap-windows.exe", b"newer")
    run("win32", exe)  # the .old file of the last update doesn't get in the way
    assert read(exe) == "newer"


def test_macos():
    for machine, name in (("arm64", "yap-macos.zip"), ("x86_64", "yap-macos-intel.zip")):
        updater.platform.machine = lambda m=machine: m
        folder = tempfile.mkdtemp()
        exe = write(os.path.join(folder, "yap.app", "Contents", "MacOS", "yap"), "old")
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr("yap.app/Contents/MacOS/yap", "new")
        publish(name, packed.getvalue())
        run("darwin", exe, starts=False)
        assert read(exe) == "old" and not restarted
        run("darwin", exe)
        assert read(exe) == "new" and restarted == [["open", "-n", os.path.join(folder, "yap.app")]], log
        assert os.listdir(folder) == ["yap.app"]
    run("darwin", "/private/var/folders/x/AppTranslocation/1/d/yap.app/Contents/MacOS/yap")
    assert not restarted and "Applications" in log[-1], "macOS runs it from a read-only place: say what to do"


def linux_release(version):
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        for name in ("yap", "whisper_core.py", "ui/window.css"):
            data = version.encode()
            info = tarfile.TarInfo(f"yap-linux/{name}")
            info.size, info.mode = len(data), 0o755
            tar.addfile(info, io.BytesIO(data))
    return packed.getvalue()


def test_linux():
    folder = os.path.realpath(tempfile.mkdtemp())
    exe = write(os.path.join(folder, "yap"), "old")
    publish("yap-linux.tar.gz", linux_release("new"))
    run("linux", exe, starts=False)
    assert read(exe) == "old" and not restarted
    run("linux", exe)
    assert read(exe) == read(os.path.join(folder, "ui", "window.css")) == "new" and restarted[0][1] == exe
    os.makedirs(os.path.join(folder, ".git"))
    restarted.clear()
    run("linux", exe)
    assert not restarted, "a developer's copy is left alone"


def test_only_good_and_newer_releases():
    folder = tempfile.mkdtemp()
    exe = write(os.path.join(folder, "yap-windows.exe"), "old")
    publish("yap-windows.exe", b"new", tag=f"v{updater.core.__version__}")
    assert run("win32", exe) == updater.EVERY_S and read(exe) == "old" and not log
    publish("yap-windows.exe", b"new", checksum="0" * 64)
    assert run("win32", exe) == updater.EVERY_S and read(exe) == "old" and "checksum" in log[-1]
    updater._get = lambda *_a, **_k: (_ for _ in ()).throw(OSError("offline"))
    assert run("win32", exe) == updater.RETRY_S, "without internet it tries again soon"


def test_a_failed_swap_keeps_the_old_version():
    folder = tempfile.mkdtemp()
    old = write(os.path.join(folder, "yap"), "old")
    try:
        updater._swap(os.path.join(folder, "missing"), old)
        raise AssertionError("no error")
    except OSError:
        assert read(old) == "old"


if __name__ == "__main__":
    failed = 0
    for name, test in [(n, t) for n, t in globals().items() if n.startswith("test_")]:
        try:
            test()
            print("ok  ", name)
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("FAIL", name, repr(e))
    sys.exit(bool(failed))
