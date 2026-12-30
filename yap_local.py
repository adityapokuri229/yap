#!/usr/bin/env python3
"""Speech to text without internet (Linux): Parakeet TDT 0.6B v2 through transcribe.cpp.

It only knows English, on purpose: the versions that know more languages guess which one they hear, ignore being told,
and turned short English sentences into Russian.

Optional and off by default: yap downloads it (about 500 MB, checked against the SHA-256 sums below) when the user
switches on "Work without internet". The model runs in a child process that only starts when Groq can't be reached (or
there is no key) and exits after a few idle minutes, so it normally uses no memory and a crash in it can't take yap down.

    yap_local.py --serve      the child process
    yap_local.py --download   fetch the files, writing progress to download.json
"""

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import whisper_core as core  # noqa: E402

DIR = os.path.expanduser("~/.local/share/yap-voice")
LIB = os.path.join(DIR, "lib")
MODEL = os.path.join(DIR, "parakeet-tdt-0.6b-v2-Q4_K_M.gguf")
OLD_MODEL = os.path.join(DIR, "parakeet-ultra-Q4_K_M.gguf")  # before 0.3.0 was released
PROGRESS = os.path.join(DIR, "download.json")
IDLE_EXIT_S = 180

_NATIVE = "https://github.com/handy-computer/transcribe.cpp/releases/download/v0.6.0/transcribe-native-0.6.0-linux-"
LIBS = {
    "x86_64": (_NATIVE + "x86_64-cpu-vulkan.tar.gz", 22614272,
               "6c5825c73f98f7413c66450fabb31e9c3213434f9491356aa78e09ea8964da6d"),
    "aarch64": (_NATIVE + "aarch64-cpu-vulkan.tar.gz", 18271700,
                "22f68478b923c78cb3a9bd2e7a014dc3f978397db81cffc379d47c53299184f4"),
}
WHEEL = ("https://files.pythonhosted.org/packages/a0/92/2350316ca99dde116d9e596161ad06df46899e982db027a5da379b22cb34/"
         "transcribe_cpp-0.6.0-py3-none-any.whl", 0,
         "332a5bd73a62b6d63d6b2f06e4b52d9b3c2322de3674ba34609e75947cfae6b1")
GGUF = ("https://huggingface.co/handy-computer/parakeet-tdt-0.6b-v2-gguf/resolve/"
        "58239cf6d0ecb0af921e7936c1e5e0a8dba91dbb/parakeet-tdt-0.6b-v2-Q4_K_M.gguf", 475491840,
        "4853f9653f641d376e6f7de65d73c7a34a73677704a606727bf51acc83f999f3")


def supported() -> bool:
    return sys.platform.startswith("linux") and platform.machine() in LIBS


def installed() -> bool:
    return os.path.exists(MODEL) and os.path.exists(os.path.join(LIB, "libtranscribe.so"))


# ---------------------------------------------------------------- the child process


def serve():
    """Read {"n": bytes, "vocab": [...]} + PCM from stdin, answer {"text": ...} on stdout."""
    os.environ["TRANSCRIBE_LIBRARY"] = os.path.join(LIB, "libtranscribe.so")
    sys.path.insert(0, LIB)
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # anything the library prints must not mix with our answers
    import numpy as np
    import transcribe_cpp

    model = transcribe_cpp.Model(MODEL, backend="cpu")
    session = model.session(n_threads=max(2, min(8, (os.cpu_count() or 4) // 2)))
    session.run(np.zeros(core.SAMPLE_RATE, np.float32))  # the first run is slower: get it over with
    print(json.dumps({"ready": True}), file=out, flush=True)
    while line := sys.stdin.buffer.readline():
        req = json.loads(line)
        pcm = sys.stdin.buffer.read(req["n"])
        audio = np.frombuffer(core.boost_quiet(pcm), dtype=np.int16).astype(np.float32) / 32768
        try:
            text = session.run(audio, vocabulary=req["vocab"] or None).text.strip()
            answer = {"text": text}
        except Exception as e:  # noqa: BLE001 (report it; the parent uses the other engine)
            answer = {"error": f"{type(e).__name__}: {e}"}
        print(json.dumps(answer), file=out, flush=True)


class Engine:
    """Parent side: starts the child when needed, stops it when idle."""

    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.last_used = 0.0
        self.idle_exit_s = IDLE_EXIT_S

    def warm(self):
        """Load the model in the background, while the user is still talking."""
        threading.Thread(target=self._ensure_quietly, daemon=True).start()

    def _ensure_quietly(self):
        try:
            with self.lock:
                self._ensure()
        except core.TranscriptionError as e:
            core.log(str(e))

    def _ensure(self):
        self.last_used = time.monotonic()
        if self.proc and self.proc.poll() is None:
            return
        t0 = time.monotonic()
        self.proc = subprocess.Popen([sys.executable, os.path.realpath(__file__), "--serve"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if not self.proc.stdout.readline():
            self.proc = None
            raise core.TranscriptionError("The offline voice model failed to start")
        core.log(f"voice model loaded in {time.monotonic() - t0:.1f}s")
        threading.Thread(target=self._stop_when_idle, args=(self.proc,), daemon=True).start()

    def _stop_when_idle(self, proc):
        while proc.poll() is None:
            time.sleep(10)
            with self.lock:
                if time.monotonic() - self.last_used > self.idle_exit_s:
                    self._stop()
                    return

    def stop(self):
        with self.lock:
            self._stop()

    def _stop(self):
        if self.proc:
            self.proc.kill()
            self.proc.wait()
            self.proc = None

    def run(self, pcm: bytes, vocab=()) -> str:
        with self.lock:
            self._ensure()
            try:
                header = json.dumps({"n": len(pcm), "vocab": list(vocab)}).encode() + b"\n"
                self.proc.stdin.write(header + pcm)
                self.proc.stdin.flush()
                answer = json.loads(self.proc.stdout.readline() or b"{}")
            except (OSError, ValueError) as e:
                self._stop()
                raise core.TranscriptionError(f"The offline voice model stopped: {e}") from e
            self.last_used = time.monotonic()
        if "text" not in answer:
            raise core.TranscriptionError(answer.get("error", "The offline voice model stopped"))
        return answer["text"]


ENGINE = Engine()


# ---------------------------------------------------------------- transcribing while you talk

PAUSE_FRAMES = 40  # 0.8 s of quiet ends a phrase
MERGE_FRAMES = 300  # phrases that fit in 6 s together are heard as one: a pause to think isn't a full stop
MIN_PHRASE_FRAMES = 25  # a phrase has at least 0.5 s of speech
MAX_PHRASE_FRAMES = 1000  # 20 s without a pause: split at the quietest moment
EDGE_FRAMES = 6


class Phrases:
    """Transcribes finished phrases during the recording, so little is left to do when the keys are released."""

    def __init__(self, vocab=(), engine=None):
        self.engine, self.vocab = engine or ENGINE, vocab
        self.cond = threading.Condition()
        self.levels = []  # of the whole recording
        self.open, self.open_levels = [], []  # the phrase being spoken
        self.speech = self.quiet = 0
        self.threshold = core.SILENCE_RMS
        self.ready = []  # finished phrases waiting for the engine
        self.texts = []
        self.last_phrase = b""  # audio of texts[-1]
        self.done = False
        self.error = None
        self.thread = threading.Thread(target=self._work, daemon=True)
        self.thread.start()

    def feed(self, frame: bytes, level: float):
        with self.cond:
            if self.done:
                return
            self.levels.append(level)
            if len(self.levels) % 10 == 1:
                self.threshold = core.speech_threshold(self.levels[-500:])
            self.open.append(frame)
            self.open_levels.append(level)
            if level > self.threshold:
                self.speech += 1
                self.quiet = 0
            else:
                self.quiet += 1
            if self.speech >= MIN_PHRASE_FRAMES and self.quiet >= PAUSE_FRAMES:
                self._cut(len(self.open) - PAUSE_FRAMES + EDGE_FRAMES)
            elif len(self.open) >= MAX_PHRASE_FRAMES:
                recent = self.open_levels[-200:]
                sums = [sum(recent[i:i + 8]) for i in range(len(recent) - 8)]
                self._cut(len(self.open) - 200 + sums.index(min(sums)) + 4)

    def _cut(self, at: int):
        self.ready.append(b"".join(self.open[:at]))
        self.open, self.open_levels = self.open[at:], self.open_levels[at:]
        self.speech = sum(x > self.threshold for x in self.open_levels)
        self.cond.notify()

    def _work(self):
        while True:
            with self.cond:
                while not (self.ready or self.done):
                    self.cond.wait()
                if not self.ready:
                    return
                pcm = self.ready.pop(0)
                merge = self.texts and len(self.last_phrase + pcm) <= MERGE_FRAMES * core.FRAME_BYTES
                if merge:
                    pcm = self.last_phrase + pcm
            try:
                text = self.engine.run(pcm, self.vocab)
            except Exception as e:  # noqa: BLE001 (finish() reports it)
                with self.cond:
                    self.error, self.done = e, True
                    self.ready.clear()
                return
            self.texts[len(self.texts) - bool(merge):] = [text]
            self.last_phrase = pcm

    def finish(self) -> str:
        """The recording is over: transcribe what's left and return the whole text."""
        with self.cond:
            if self.speech > 3 and not self.done:
                self.ready.append(b"".join(self.open))
            self.done = True
            self.cond.notify()
        self.thread.join()
        if self.error:
            raise self.error
        return " ".join(t for t in self.texts if t)

    def cancel(self):
        with self.cond:
            self.done = True
            self.ready.clear()
            self.cond.notify()


# ---------------------------------------------------------------- download


def progress() -> dict:
    """{"state": "none" | "downloading" | "ready" | "error", "percent": 0-100, "error": str}"""
    if installed():
        return {"state": "ready", "percent": 100}
    try:
        with open(PROGRESS, encoding="utf-8") as f:
            p = json.load(f)
    except (OSError, ValueError):
        return {"state": "none", "percent": 0}
    if p["state"] == "downloading" and not os.path.exists(f"/proc/{p.get('pid')}"):
        return {"state": "none", "percent": p["percent"]}  # interrupted: it continues where it stopped
    return p


def _report(state, percent=0, error="", pid=None):
    tmp = PROGRESS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"state": state, "percent": percent, "error": error, "pid": pid or os.getpid()}, f)
    os.replace(tmp, PROGRESS)


def _fetch(item, path, on_bytes):
    """Download to `path`, continuing a partial file; raises if the SHA-256 doesn't match."""
    url, _size, sha = item
    part = path + ".part"
    have = os.path.getsize(part) if os.path.exists(part) else 0
    req = urllib.request.Request(url, headers={"User-Agent": f"yap/{core.__version__}"})
    if have:
        req.add_header("Range", f"bytes={have}-")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (fixed https URLs)
            resumed = have and r.status == 206
            on_bytes(have if resumed else 0)
            with open(part, "ab" if resumed else "wb") as f:
                while chunk := r.read(1 << 18):
                    f.write(chunk)
                    on_bytes(len(chunk))
    except urllib.error.HTTPError as e:
        if e.code != 416:  # 416: the partial file is already complete
            raise
    digest = hashlib.sha256()
    with open(part, "rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    if digest.hexdigest() != sha:
        os.remove(part)
        raise RuntimeError("The download was damaged. Try again.")
    os.replace(part, path)


def download():
    os.makedirs(DIR, exist_ok=True)
    try:
        native = LIBS[platform.machine()]
        total, got, shown = native[1] + GGUF[1], [0], [-1]

        def on_bytes(n):
            got[0] += n
            pct = min(99, got[0] * 100 // total)
            if pct != shown[0]:
                shown[0] = pct
                _report("downloading", pct)

        on_bytes(0)
        tgz, whl, new = (os.path.join(DIR, n) for n in ("native.tgz", "wrapper.whl", "lib.new"))
        _fetch(native, tgz, on_bytes)
        _fetch(WHEEL, whl, lambda n: None)
        shutil.rmtree(new, ignore_errors=True)
        os.makedirs(new)
        with tarfile.open(tgz) as tar:
            for m in tar.getmembers():
                name = os.path.basename(m.name)
                # The GPU backend is slower than the CPU on laptops and takes 44 MB: leave it out.
                if m.isfile() and name.startswith("lib") and ".so" in name and "vulkan" not in name:
                    with tar.extractfile(m) as src, open(os.path.join(new, name), "wb") as dst:
                        shutil.copyfileobj(src, dst)
        with zipfile.ZipFile(whl) as z:
            for name in z.namelist():
                if name.startswith("transcribe_cpp/") and ".." not in name:
                    z.extract(name, new)
        os.remove(tgz)
        os.remove(whl)
        if not os.path.exists(MODEL):
            _fetch(GGUF, MODEL, on_bytes)
        shutil.rmtree(LIB, ignore_errors=True)
        os.replace(new, LIB)
        if os.path.exists(OLD_MODEL):
            os.remove(OLD_MODEL)
        os.remove(PROGRESS)
    except Exception as e:  # noqa: BLE001 (shown in Settings)
        _report("error", error=str(e) or type(e).__name__)
        sys.exit(1)


def start_download():
    if supported() and progress()["state"] not in ("downloading", "ready"):
        os.makedirs(DIR, exist_ok=True)
        percent = progress()["percent"]
        p = subprocess.Popen([sys.executable, os.path.realpath(__file__), "--download"], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _report("downloading", percent, pid=p.pid)


def stop_download():
    p = progress()
    if p["state"] == "downloading":
        try:
            os.kill(p["pid"], 15)
        except OSError:
            pass


def remove():
    shutil.rmtree(DIR, ignore_errors=True)


if __name__ == "__main__":
    if "--serve" in sys.argv:
        serve()
    elif "--download" in sys.argv:
        download()
