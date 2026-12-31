# How yap works

yap is a small Python app. You hold a shortcut, talk, and let go. Your voice becomes text and the text is typed where your
cursor is. This page explains the parts, and why they are built this way.

## One dictation, start to finish

```mermaid
flowchart TD
    keys["Ctrl + Shift go down"] --> arm["Open the microphone right away"]
    arm --> held{"Still held after 150 ms,<br>and no other key?"}
    held -- no --> drop["It was a shortcut:<br>throw the sound away"]
    held -- yes --> rec["Record and show the pill"]

    rec --> warm["Open the connection to Groq"]
    warm --> stream["Send the voice<br>while you are still talking"]
    stream --> release["Keys released"]

    release --> speech{"Is anyone talking in it?"}
    speech -- no --> nothing["Nothing is typed"]
    speech -- yes --> turbo["Groq whisper-large-v3-turbo"]
    turbo -- "slow, failed or limit used up" --> large["Groq whisper-large-v3"]
    large -- "slow, failed or limit used up" --> local["Parakeet Unified English<br>on this computer (Linux, optional)"]

    turbo --> tidy["Tidy up with Qwen 3.8 27B<br>only if it is on (or Alt was held)<br>and there is something to fix"]
    large --> tidy
    local --> text
    tidy --> names["Your own spellings (Names)"]
    names --> text["Text is typed where your cursor is"]
```

## Why it is fast

Most of the wait in a dictation app is not the speech model. It is opening things and sending sound. yap does that work
while you are still talking.

| Trick | Why |
|---|---|
| **The microphone opens when the keys go down**, before yap knows whether you want to dictate. | A microphone needs a moment to wake up. Without this the first word is cut. If it was a shortcut such as `Ctrl+Shift+T`, the sound is thrown away. Bluetooth microphones are the exception: opening one changes how the headset sounds, so yap waits. |
| **The connection to Groq opens when recording starts** and is used again for the next dictation. | Name lookup and encryption take several round trips. They are done before you finish your first sentence. |
| **Your voice is sent while you talk** (`Upload` in `whisper_core.py`). It starts after 1 second, once there is speech, in pieces of 0.2 seconds. | When you let go, almost everything is already there. Shorter dictations are sent in one go, because a head start would not help them. |
| **Clean-up only runs when the text needs it.** A pattern check looks for fillers, corrections, numbers, lists and long sentences. | A short plain sentence skips a whole request. |
| **Recording ends when you have stopped speaking**, at most 0.3 seconds after you let go. | The last word stays whole without a fixed delay. (Windows and macOS always wait the 0.3 seconds.) |

Sending while talking was measured with generated speech, on one laptop and one connection. The numbers are the time from
the end of the recording to Groq's text, before clean-up:

| Length of the dictation | Sent afterwards | Sent while talking |
|---|---|---|
| 5.0 s | 628 ms | **399 ms** |
| 16.5 s | 588 ms | **288 ms** |

The text was word for word the same both ways.

## What happens when something goes wrong

A dictation should always end in text or in a clear reason on the pill.

- **The head start fails.** The whole recording is sent again in the normal way. The recording is always complete on your
  computer, so nothing is lost.
- **Groq is slow.** If there is no answer after 0.8 seconds (plus 2% of the length of the recording), the second model is asked as
  well, and 2 seconds later the model on this computer. The first answer wins, so one stuck request does not hold you up.
- **The free limit is used up.** Groq counts each model separately, 10 requests a minute and 100 a day. That is why yap has a
  second Whisper model. It remembers when a used-up model is free again and does not ask it before that.
- **No internet.** The model on your computer takes over, if you switched it on.
- **Clean-up fails.** The text is typed as it was heard.
- **Whisper makes things up.** Whisper can write words that nobody said when it hears silence or noise. A small voice detector
  (next section) keeps recordings without a voice away from it. yap also drops text that only repeats the
  style hint, and a "Thank you" for a sound too short to be one.

## Is anyone talking?

Loudness can't tell a voice from a keyboard, so yap asks [Silero VAD](https://github.com/snakers4/silero-vad), a small trained
network that gives the chance of speech for every 32 milliseconds. It runs in plain numpy (`yap_voice.py`, with 0.6 MB of weights in
`ui/voice.npz`), so there is nothing to install and it works the same on every system. A quiet recording is turned up first.

It is used in two places:

- **Before anything is transcribed.** No voice, no request. It stops looking at the first words, so a long dictation doesn't wait.
- **To find the end of a phrase**, for the voice model on this computer.

Measured against the loudness and pitch rules that yap 0.3.4 had, with public recordings:

| | Rules (0.3.4) | Detector |
|---|---|---|
| Household noises taken for speech (typing, coughs, rain, footsteps, engines…) | 210 of 256 | **34 of 256** |
| Single short words missed ("yeah", "no"), at three voice levels | 25 of 102 | **1 of 102** |
| Short phrases missed, from normal to very soft voices | 1 of 315 | **0 of 315** |

The detector's limits and the way phrases are joined follow [Hex](https://github.com/anomalyco/hex) (MIT), a
dictation app that runs on your computer.

## What runs where

| File | What it does |
|---|---|
| `whisper_core.py` | Everything the systems share: settings, silence check, Groq, clean-up, names, history, shortcut timing |
| `yap_voice.py`, `ui/voice.npz` | The voice detector, on every system |
| `yap` | The Linux app: watches the keyboard (`evdev`) and runs a dictation from start to end |
| `yap_audio.py` | Linux microphone, one short `parecord` process for each dictation |
| `yap_insert.py` | Linux: puts the text into the right field |
| `yap_shell.py`, `extension/` | The optional GNOME extension, and switching it on and off |
| `yap_local.py` | The optional voice model on this computer, and its download |
| `yap_pill.py` | The pill on Linux |
| `yap_window.py`, `ui/window.css` | The window on Linux (GTK 3) |
| `yap.py` | The whole Windows and macOS app: keyboard and typing (`pynput`), microphone (`sounddevice`), pill (Tk) |
| `ui/settings.html` | The window on Windows and macOS, shown by the system's own web view (`pywebview`) |
| `yap_settings.py` | What each switch in the window does, on every system |
| `updater.py` | Updates on every system |

There are two apps because typing into any program needs different tools on each system. On Linux with Wayland a program
cannot watch the keyboard, type into others or draw above them in the usual way, so it needs its own code. Everything that
decides what your text looks like is shared.

yap does not ship a browser engine. On Linux the window is a normal GTK window inside the running app, so it opens at once.

## Where the text goes

By default yap types into the field that has your cursor. On Linux it uses `ydotool`, a virtual keyboard, because that works in
every program. Line breaks are typed as `Shift+Enter`, because a plain `Enter` would send the message in a chat app. yap waits
until you have let go of `Ctrl`, `Shift`, `Alt` and `Super`, because a held key would turn letters into shortcuts.

With **Return to where you started** switched on (GNOME only), yap remembers the window and the field you started in. Then it
picks the first way that works:

1. **The field still has the cursor.** The GNOME extension hands the text over like an input method does. This is faster than
   typing, and every language works. If the program does not support it, yap types.
2. **You moved on.** yap fills the field in the background through the accessibility interface (AT-SPI), without touching what
   you are looking at. It checks that the text really arrived.
3. **The program refuses**, as Chrome does. The pill shows **Click to insert** for up to 3 minutes. One click brings you back
   and inserts the text. The text is also in the history, if that is on.

This is off by default because it changes GNOME: it installs an extension and turns on the accessibility setting. Switching it
off undoes both.

## The voice model on this computer

**Work without internet** (Linux) uses NVIDIA's Parakeet Unified English 0.6B, a speech model that runs on the processor through
[transcribe.cpp](https://github.com/handy-computer/transcribe.cpp).

- **It runs in a process of its own.** The model needs about 800 MB of memory. The process starts when it is needed and stops
  after 3 minutes without work, so normally it uses nothing. If it crashes, yap keeps running. With Groq switched off it stays for
  30 minutes, because then it does all the work and loading it takes time.
- **It works while you talk.** When yap knows at the start that there is no internet, each finished phrase is transcribed at the
  next pause. Only the last part is left when you let go. Then the phrases are joined: "I think we should." and "Move it to
  Monday." become one sentence.
- **It was measured.** On 370 public recordings it made fewer mistakes than Parakeet TDT v2, which yap used before: 1.9% wrong
  words instead of 2.5% in read English, 4.9 to 5.8% instead of 5.2 to 6.8% with Indian accents, and 8.8% for both in meetings.
  Size and speed are the same.
- **It only knows English, on purpose.** The versions that know more languages guess which one they hear and can't be told.
  "Push the update" came out in Russian.
- **It is a backup, not a race.** Groq is more accurate and knows many languages, so the model only steps in
  when Groq cannot answer.

Older setups with `whisper-cli` and a `model_path` still work as a last resort.

## Switching Groq off

The **Groq** switch (Linux) sets `force_local`. From then on yap never contacts Groq. Somebody still has to listen, so **Work
without internet** switches itself on, downloads its model if needed, and stays on until Groq is back. Your key stays in the
settings file. **Tidy up**, **Tidy up with Alt** and **Casual speech** are locked without Groq, because the models behind them run there.

## Privacy

- Your voice goes from your computer straight to Groq, with your own key. There is no yap server.
- The log contains times and lengths, never words.
- Settings and history are plain files in `~/.config/yap` that only you can read. The history keeps the last 500 to 600
  dictations.

More in [SECURITY.md](../SECURITY.md).

## Updates

`updater.py` asks GitHub for the latest release 90 seconds after yap starts, and then every hour. It goes by the clock, so a
laptop that was asleep checks soon after it wakes up. If GitHub cannot be reached, it tries again after 15 minutes.

A new version is used only if:

1. its SHA-256 matches `checksums.txt` of the release, so a damaged download is never installed,
2. it starts on this computer: yap runs the new copy with `--self-test` first, so a broken release cannot replace a working one,
3. no dictation is running.

On Windows and macOS the old version is put back if the swap fails. Copies made with `git` are left alone, so that an update
never overwrites a developer's work.

The release workflow builds every system, starts each build, and on Windows and macOS lets a small packaged app really update
itself (`tests/update_for_real.py`). Only then is the release published.
