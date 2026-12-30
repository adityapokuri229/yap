"""A stand-in for yap that really updates itself; tests/update_for_real.py builds and runs it."""

import os
import sys

import test_version  # written by update_for_real.py: which version this is

FOLDER = os.path.join(os.path.expanduser("~"), "yap-update-test")


def note(text):
    with open(os.path.join(FOLDER, "notes.txt"), "a") as f:
        f.write(text + "\n")


if "--self-test" in sys.argv:
    sys.exit(0)

import updater  # noqa: E402
import whisper_core as core  # noqa: E402

core.__version__, core.log = test_version.VERSION, note
note(f"started {test_version.VERSION}")
if test_version.VERSION == "1.0.0":
    def from_folder(url, timeout=30):
        with open(os.path.join(FOLDER, os.path.basename(url)), "rb") as f:
            return f.read()

    updater._get = from_folder
    if sys.platform == "linux":  # try the Windows way here too
        starts = updater._check_starts
        updater._check_starts = lambda cmd: (os.chmod(cmd[0], 0o755), starts(cmd))
        sys.platform = "win32"
    updater.run_once(lambda: False)
    note("still 1.0.0")
