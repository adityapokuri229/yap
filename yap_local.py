#!/usr/bin/env python3
"""Speech to text without internet (Linux): Parakeet Unified English 0.6B through transcribe.cpp.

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
import re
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
import yap_voice  # noqa: E402

np = core.np  # loads on first use

DIR = os.path.expanduser("~/.local/share/yap-voice")
LIB = os.path.join(DIR, "lib")
MODEL = os.path.join(DIR, "parakeet-unified-en-0.6b-Q4_K_M.gguf")
OLD_MODEL = os.path.join(DIR, "parakeet-tdt-0.6b-v2-Q4_K_M.gguf")  # up to 0.3.4; works until the new one is here
ENDING = 0.5  # seconds of silence after the voice, so the model hears that the sentence is over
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
GGUF = ("https://huggingface.co/handy-computer/parakeet-unified-en-0.6b-gguf/resolve/"
        "7e948f21b7bdbac698d3318db9d350f1096f3b6c/parakeet-unified-en-0.6b-Q4_K_M.gguf", 477274496,
        "a8bf3de2b393bd14ead5a858c3748d5e3b07a20fdeabdd3b498fba4f463fa929")


def supported() -> bool:
    return sys.platform.startswith("linux") and platform.machine() in LIBS


def model() -> str:
    """The model to use: the newest one that is here, or ""."""
    has_lib = os.path.exists(os.path.join(LIB, "libtranscribe.so"))
    return next((m for m in (MODEL, OLD_MODEL) if has_lib and os.path.exists(m)), "")


def installed() -> bool:
    return bool(model())


# ---------------------------------------------------------------- the child process


def serve():
    """Read {"n": bytes, "vocab": [...]} + PCM from stdin, answer {"text": ...} on stdout."""
    os.environ["TRANSCRIBE_LIBRARY"] = os.path.join(LIB, "libtranscribe.so")
    sys.path.insert(0, LIB)
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # anything the library prints must not mix with our answers
    import transcribe_cpp

    path = model()
    ending = np.zeros(int(core.SAMPLE_RATE * ENDING) if path == MODEL else 0, np.float32)
    session = transcribe_cpp.Model(path, backend="cpu").session(n_threads=max(2, min(8, (os.cpu_count() or 4) // 2)))
    session.run(np.zeros(core.SAMPLE_RATE, np.float32))  # the first run is slower: get it over with
    print(json.dumps({"ready": True}), file=out, flush=True)
    while line := sys.stdin.buffer.readline():
        req = json.loads(line)
        pcm = sys.stdin.buffer.read(req["n"])
        audio = np.frombuffer(core.boost_quiet(pcm), dtype=np.int16).astype(np.float32) / 32768
        try:
            text = session.run(np.concatenate([audio, ending]), vocabulary=req["vocab"] or None).text.strip()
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

PAUSE_S = 0.8  # this much quiet ends a phrase
MERGE_S = 6.0  # phrases that fit in this together are heard as one: a pause to think isn't a full stop
MIN_PHRASE_S = 0.5  # a phrase has at least this much speech
MAX_PHRASE_S = 20.0  # without a pause: split at the quietest moment
SPLIT_S = 4.0  # ...of the last few seconds
EDGE_S = 0.12  # kept around a phrase

# Every phrase is heard on its own, so the model starts it with a capital and may end it with a full stop, even in the
# middle of a sentence. These rules, from Hex (github.com/anomalyco/hex, MIT), only touch the place where two phrases meet.
_CANT_END = set("a about although an and any are as at be because been being between but by can could did do does for from "
                "had has have her his however if in into is its let make may might must my nor of on onto or our shall should "
                "since than the their though through to toward towards try unless until use want was were whether which while "
                "will with without would your".split())
_STARTS = set("actually again alright also and anyway but finally he hey hi how i if it just let's maybe next no now oh ok okay "
              "or so somehow suddenly then there these they this those thus we well what when where why yeah yes you".split())
_NAMES = set("amazon android apple april arabic august chinese december english february french friday german github google "
             "hindi india iphone january japanese july june korean linux london march may microsoft monday november october "
             "python saturday september spanish sunday thursday tuesday wednesday".split())


def join(texts) -> str:
    """Put the phrases back together as one text."""
    whole = ""
    for text in filter(None, texts):
        if not whole:
            whole = text
            continue
        last, first = re.findall(r"[^\W\d_]+", whole)[-1:], re.match(r"[A-Z][\w']*", text)
        word = first[0] if first else ""
        if last and re.search(r"\w\.$", whole) and last[0].lower() in _CANT_END and word.lower() not in _STARTS:
            whole = whole[:-1]
        a_name = word.lower() in _NAMES or word.split("'")[0] == "I" or sum(c.isupper() for c in word) > 1
        if word and not a_name and not re.search(r"[.?!:;\u2026][\"')\]]*$", whole):
            text = text[0].lower() + text[1:]
        whole += " " + text
    if len(whole.split()) > 2 and whole[-1].isalnum():
        whole += "."  # the model leaves it out in one of seven sentences
    return whole


_FRAME_S, _CHANCE_S = 0.02, yap_voice.FRAME / yap_voice.RATE


class Phrases:
    """Transcribes finished phrases during the recording, so little is left to do when the keys are released."""

    def __init__(self, vocab=(), engine=None):
        self.engine, self.vocab = engine or ENGINE, vocab
        self.cond = threading.Condition()
        self.boost, self.detector = core.Booster(), yap_voice.Detector()
        self.open, self.levels, self.chances = [], [], []  # the phrase being spoken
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
            self.open.append(frame)
            self.levels.append(level)
            heard = self.detector.feed(np.frombuffer(self.boost(frame), dtype=np.int16).astype(np.float32) / 32768)
            if not heard:
                return
            self.chances += heard
            recent = self.chances[-round(PAUSE_S / _CHANCE_S):]
            if self._speech_s() >= MIN_PHRASE_S and max(recent) < yap_voice.STILL_SPEECH:
                self._cut(len(self.open) - round((PAUSE_S - EDGE_S) / _FRAME_S))
            elif len(self.open) >= MAX_PHRASE_S / _FRAME_S:
                n = round(SPLIT_S / _FRAME_S)
                sums = [sum(self.levels[i:i + 8]) for i in range(len(self.levels) - n, len(self.levels) - 8)]
                self._cut(len(self.open) - n + sums.index(min(sums)) + 4)

    def _speech_s(self) -> float:
        return sum(c >= yap_voice.SPEECH for c in self.chances) * _CHANCE_S

    def _cut(self, at: int):
        self.ready.append(b"".join(self.open[:at]))
        self.open, self.levels = self.open[at:], self.levels[at:]
        self.chances = self.chances[round(at * _FRAME_S / _CHANCE_S):]
        self.cond.notify()

    def _work(self):
        while True:
            with self.cond:
                while not (self.ready or self.done):
                    self.cond.wait()
                if not self.ready:
                    return
                pcm = self.ready.pop(0)
                merge = self.texts and len(self.last_phrase + pcm) <= MERGE_S * core.BYTES_PER_SEC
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
            if not self.done and max(self.chances, default=0) >= yap_voice.STILL_SPEECH:  # also a soft last word
                self.ready.append(b"".join(self.open))
            self.done = True
            self.cond.notify()
        self.thread.join()
        if self.error:
            raise self.error
        return join(self.texts)

    def cancel(self):
        with self.cond:
            self.done = True
            self.ready.clear()
            self.cond.notify()


# ---------------------------------------------------------------- download


def progress() -> dict:
    """{"state": "none" | "downloading" | "ready" | "error", "percent": 0-100, "error": str}"""
    p = _download_progress()
    return {"state": "ready", "percent": 100} if model() == MODEL or installed() and p["state"] != "downloading" else p


def _download_progress() -> dict:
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
    """Does nothing if the newest model is here. An older one keeps working in the meantime."""
    if supported() and model() != MODEL and progress()["state"] != "downloading":
        os.makedirs(DIR, exist_ok=True)
        percent = _download_progress()["percent"]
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
