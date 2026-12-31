# Setup guide for AI agents

You are setting up **yap** (push-to-talk dictation) for a user. Follow this file from top to bottom.
**Ask the questions in step 1 before running anything**, one short message at a time, and use the answers to pick the steps
below. Never guess an answer the user can give you.

If you are here to change the code instead, read [CONTRIBUTING.md](CONTRIBUTING.md) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), then "Customising" at the end of this file.

## How the app works (read first)

- Hold `Ctrl + Shift` (for 150 ms, with no other key) → talk → let go → the text is **typed into the focused field**. `Esc` while
  holding cancels. The clipboard is untouched unless **Copy to clipboard** is on.
- The window has one page. **Tidy up** (always) or **Tidy up with Alt** (only while Alt is held too), **Casual speech**, **Copy to clipboard** and **Return to where you started** (GNOME only);
  **Groq** (with a switch on Linux) and **Work without internet** (Linux); **Shortcut** (Linux) and **Names**. Rest the pointer on
  a switch's row for half a second to see what it does. History is at the top right. Every change is saved right away.
- Who turns the voice into text, in this order:
  1. **Groq `whisper-large-v3-turbo`** (cloud): fast, many languages, understands Hinglish and mixed speech. The voice is sent
     while the user is still talking.
  2. **Groq `whisper-large-v3`**, when the first one is slow or its free limit is used up. Groq counts each model separately.
  3. **Parakeet Unified English on this computer** (Linux, 500 MB download), if `local_voice` is on. Only when Groq can't answer or is
     switched off. It uses no memory otherwise.
  4. An existing whisper.cpp model (`model_path`), in the same cases, if there is no Parakeet (Linux).
- **Groq switched off** (`"force_local": true`, Linux): nothing goes to Groq. Then **Work without internet** is on and can't be
  switched off. **Tidy up** and **Casual speech** are locked, because both need Groq. The text is typed as it was heard.
- **Windows and macOS** (`yap.py`): Groq only, no offline mode, always `Ctrl + Shift`.
- Two Linux extras are **off by default**: `local_voice` (Work without internet) and `return_to_field` (Return to where you
  started). Never switch them on without asking.
- With `return_to_field`: (1) the field still has the cursor → the GNOME extension hands the text over like an input method, or
  `ydotool` types it; (2) the user moved on → the field is filled in the background through AT-SPI (Firefox and GTK apps);
  (3) the app refuses (Chrome) → the pill shows "Click to insert".
- Config: `~/.config/yap/config.json` (Windows: `%USERPROFILE%\.config\yap\config.json`). It is created with defaults on the
  first run. A running yap notices changes by itself. Only the size and position of the pill and `hotkey_hold_ms` need a restart.
- When something fails, the pill says why. On Linux every step is logged, but never the text: `journalctl --user -u yap -f`.
- yap updates itself: it checks every hour. Copies made with git don't: use `git pull && ./update.sh`.

## Step 1: Ask the user

Ask these in order. Defaults are in **bold**; recommend them if the user is unsure.

1. **Operating system?** Linux (which distribution, Wayland or X11?), Windows, or macOS (Apple chip or Intel?).
2. **Online or offline?**
   - **Groq only (recommended on Windows and macOS, where it is the only choice):** simplest.
   - **Groq with a backup (recommended on Linux):** adds the model on this computer. Needs a 500 MB download and about 800 MB of
     free memory while it works. With 8 GB of RAM or less, ask before choosing it.
   - **Fully offline (Linux):** nothing the user says leaves the computer. English, without clean-up.
3. If Groq is used: **"Do you already have a Groq API key (starts with `gsk_`)?"**
   - If not, walk them through it, one step at a time, and wait for them to confirm each step:
     1. Open https://console.groq.com and sign in (Google, GitHub or email). No credit card is needed.
     2. Open **API Keys** (https://console.groq.com/keys) → **Create API Key** → name it `yap` → **Submit**.
     3. Copy the key right away; Groq shows it only once.
   - The safest way: the user pastes it into yap's window, which checks and saves it. If they give it to you instead, write it to
     `"groq_api_key"` in the config. Never invent, reuse or print the key back in full, and never commit it to git.
4. **How do you usually talk: plain English, slang, or mixed languages such as Hinglish?**
   For slang and Hinglish switch on **Casual speech**, or write a `whisper_prompt` in their own style (step 4).
5. If Groq is used: **"Do you want yap to clean up what you say?"** (**Yes.**) It removes um and uh, applies corrections
   ("7, sorry, 8" becomes 8) and makes lists. It adds about 0.15 to 0.3 s, and only when there is something to fix.
   Then ask **"Are there names or terms that must be spelled right?"** and put them in `dictionary` (the **Names** page).
   Optional: a sentence about what they usually talk about in `llm_context`. It helps with misheard words. With
   a topic, clean-up runs on every dictation.
6. GNOME only: **"Should the text go back to where you started talking, even if you switch tabs?"** (**No.**)
7. **Start automatically at login?** (**Yes.** On Linux the installer does it. For Windows and macOS see step 2.)

Commands that need `sudo` or an administrator: tell the user to run them and to type their own password.
Never ask for, accept or type the user's password.

## Step 2: Install

Every detail, also by hand: [docs/INSTALL.md](docs/INSTALL.md).

### Linux

`install.sh` does everything: packages (dnf, apt or pacman), the `input` group, a udev rule for uinput, the app menu entry, and
the services `yap` and `ydotoold`. It calls `sudo` itself, so **the user must run it in their own terminal**:

```bash
./install.sh
```
If it says so, tell the user to **log out and back in** (new `input` group).

In a git checkout yap runs from that folder. After a code change or `git pull`, run `./update.sh`.

**Return to where you started** is switched on by the user in yap's window. That installs the GNOME extension and turns on GNOME's
accessibility setting; switching it off undoes both. It works after the next login. Don't set `return_to_field` in the config
by hand, because that skips the installation.

### Windows

The user downloads `yap-windows.exe` from [Releases](https://github.com/adityapokuri229/yap/releases/latest) and opens it
(SmartScreen: **More info → Run anyway**). To start it at login: a shortcut in `shell:startup`.

### macOS

The user downloads `yap-macos.zip` (Apple chip) or `yap-macos-intel.zip` (Intel) and **moves yap to Applications before opening
it**: from Downloads macOS runs it in a read-only place where it can't update. The first time: right-click → **Open**. Allow
**Microphone**, **Accessibility** and **Input Monitoring** in System Settings → Privacy & Security, then open yap again. After an
update macOS may ask for these permissions again, because the app isn't signed with a paid Apple certificate. To start it at login:
System Settings → General → Login Items.

### From source (Windows, macOS)

```bash
pip install -r requirements.txt
python yap.py
```

## Step 3: Settings

yap opens its window on the first run, and the user can do everything there (later: **yap** in the app menu, or `yap --setup` on
Linux). As an agent you can write the config yourself instead. Missing keys get their defaults.

| Choice | Settings |
|---|---|
| Groq only | `"groq_api_key": "gsk_…"` |
| Groq with a backup (Linux) | `"groq_api_key": "gsk_…"`, `"local_voice": true` |
| Fully offline (Linux) | `"force_local": true`, `"local_voice": true` |

With `local_voice`, also start the download:
`python3 ~/.local/share/yap/yap_local.py --download` (progress: `~/.local/share/yap-voice/download.json`). In a git checkout, use
the path of the checkout. Opening yap's window starts it too.

All keys:

| Key | Default | Meaning |
|---|---|---|
| `groq_api_key` | `""` | Groq key. Empty: Groq isn't used. |
| `force_local` | `false` | `true`: Groq is switched off (Linux). Set `local_voice` too. |
| `local_voice` | `false` | **Work without internet**: use the model on this computer (Linux). Needs the download. |
| `return_to_field` | `false` | **Return to where you started** (GNOME). Switch it in the window, which also installs the extension. |
| `use_llm` | `true` | **Tidy up**: clean-up for every dictation (needs Groq). |
| `tidy_key` | `false` | **Tidy up with Alt**: clean-up only for dictations with Alt held too (Shift, if the shortcut is `Ctrl + Alt`). Set `use_llm` to `false` with it. |
| `intent_correction` | `true` | `false`: light clean-up only, which just removes fillers and repeats. |
| `whisper_prompt` | `""` | **Casual speech**: a short example of how the user talks (step 4). |
| `dictionary` | `[]` | **Names**: `[{"word": "Groq", "sounds": "grok, grock"}]`, the right spelling and what is often heard instead. |
| `copy_to_clipboard` | `false` | **Copy to clipboard**: every dictation is copied too. It is still typed. |
| `keep_history` | `true` | **Save history** to `~/.config/yap/history.jsonl`. |
| `hotkey` | `"ctrl+shift"` | **Shortcut** (Linux): also `"ctrl+alt"`, `"ctrl+super"`, `"right ctrl"`. |
| `hotkey_hold_ms` | `150` | How long the keys must be held before recording starts. |
| `llm_context` | `""` | What the user talks about. Helps with misheard words. |
| `llm_prompt` | `""` | Advanced: your own clean-up prompt. It replaces both built-in ones and runs every time. |
| `llm_model` | `"qwen/qwen3.8-27b"` | Groq chat model for clean-up. If Groq retires it, pick another from `GET /openai/v1/models`. |
| `model_path` | `~/whisper.cpp/models/ggml-small.en.bin` | An older whisper.cpp model, the last resort without Groq (Linux). |
| `threads` | `8` | Processor threads for that model (Linux). |
| `x`, `y` | `36`, `48` | Position of the pill. |
| `width`, `height`, `bar_count` | `88`, `26`, `8` | Size of the pill (Windows and macOS). |

## Step 4: Language and style (`whisper_prompt`)

The **Casual speech** switch sets a tested hint (`CASUAL_HINT`, below). For another style, write your own.

Whisper copies the style of this hint, so write it **as a short example of how the user actually talks**:
their slang, spelling and language mix, with normal capitalisation. Example sentences work much better than an
abstract description: a description like "casual, slang-heavy speech…" still turned "nah" into "no" in testing,
while the example below keeps "nah", "ngl", "gonna", "fr" and Roman-script Hinglish.

Recommended for casual Gen Z / Hinglish speech (tested):
```json
"whisper_prompt": "Casual Gen Z texting, Hinglish in Roman script. Nah bro, ngl that's lowkey mid, fr. Yeah, I'm gonna dip, kal ka plan cancel ho gaya lol."
```

Rules:
- Keep it under ~200 characters, and don't keep adding words to it; a few typical phrases are enough.
- Use normal capitalisation: an all-lowercase hint makes every transcript lowercase.
- On near-silent clips Whisper repeats the hint back. The app drops any transcript that just copies the hint, so
  if the user really says one of the hint's phrases word for word, it is dropped too.
- Leave it empty (`""`) for plain English. The hint adds about 20 ms.
- **Names** are never part of the hint: models then write them in silence. They belong to **Tidy up**, and only when
  something similar was said.

Tell the user: rare slang said **alone** in a clip of 1 to 2 seconds can still come out wrong. Inside a full sentence it is much more
reliable, and clean-up can often fix it from the context.
The model on this computer always writes English.

## Clean-up ("Tidy up")

Both levels use `llm_model` on Groq. If the request fails, the text is typed as it was heard, so clean-up never blocks a dictation.

### Light (`"use_llm": true`, `"intent_correction": false`)

Removes filler sounds (um, uh, ah, er, hmm) and accidental repeats, and fixes capitals and commas around them. Every other word
stays. It only runs when the text contains a filler or a repeat, and takes about 0.1 to 0.2 s.

| Whisper output | Typed |
|---|---|
| Um, so uh I was thinking we could, uh, go tomorrow. | So I was thinking we could go tomorrow. |
| Uh can you, can you send me the the file? | Can you send me the file? |
| Ah, kal ka plan cancel ho gaya, um, but I'll come. | Kal ka plan cancel ho gaya, but I'll come. |
| Hmm, write me a poem about cats. | Write me a poem about cats. |

### Full (default, `"intent_correction": true`)

Returns what the speaker meant, in about 0.15 to 0.3 s. Short plain sentences skip it (`needs_rewrite` in `whisper_core.py`). With an
`llm_context` it always runs, because misheard words need the context. The prompt is `INTENT_PROMPT` in
`whisper_core.py`.

| Feature | Whisper output | Typed |
|---|---|---|
| Self-correction ("backtrack") | Let's have the meeting at 7pm, sorry, 8pm. | Let's have the meeting at 8 PM. |
| | It costs about fifty dollars, no wait, forty five dollars, which is like ten percent off. | It costs about $45, which is like 10% off. |
| Keeps non-corrections | I actually enjoyed the movie a lot. | (unchanged) |
| Lists (always numbered) | I need to buy bananas, apples. | I need to buy:<br>1) Bananas<br>2) Apples |
| Numbered lists | Things to do today, first fix the bug, second push the code, third reply to Sam. | Things to do today:<br>1) Fix the bug<br>2) Push the code<br>3) Reply to Sam |
| Spoken formatting | Hey Sam new paragraph thanks for the update new line see you Monday. | Hey Sam<br><br>Thanks for the update.<br><br>See you Monday. |
| Numbers, emails | Send it to john at gmail dot com by five thirty pm tomorrow. | Send it to john@gmail.com by 5:30 PM tomorrow. |
| Misheard words (with `llm_context`) | I'm using the STD model with Grok right now. | I'm using the STT model with Groq right now. |
| Doesn't answer the text | Write me a poem about cats. | (unchanged) |

Line breaks are typed as **Shift+Enter**, so chat apps don't send the message halfway through a list.

Lists are always numbered as `1) `, `2) `, …: rich-text apps such as Google Chat turn a typed `- ` or `1. ` into
their own list and continue it on every new line, which showed as "• - bananas" and "2. 2. Chalk".

What to tell the user:
- **Groq's free limit** (since December 2026): 10 requests a minute and 100 a day for each model, shared by all keys of the
  account. That is about 200 dictations a day (two Whisper models) and 100 clean-ups. After that the text is typed as heard.
- With `qwen/qwen3.8-27b` (default) it never changed meaning in tests, but it leaves hard sound-alikes alone
  ("error" for "era", "wealthy readers" for "12th graders"). `openai/gpt-oss-120b` fixes more, but it is about 3 times slower and
  sometimes **invents** words, so it isn't the default.
- It may lightly reword a lead-in when making a list ("Can you get bananas, apples…" → "Can you get the following…").

### Your own prompt (advanced)

Any text in `llm_prompt` replaces both built-in prompts (`DEFAULT_LLM_PROMPT`, `INTENT_PROMPT`) and runs on every dictation.

## Step 5: Check it with the user

1. Linux: `systemctl --user is-active yap` → `active`. Open `journalctl --user -u yap -f`.
2. Ask the user to click into a text field, hold `Ctrl + Shift`, say a sentence, and let go.
3. Expected log on Linux: `recording` → `transcribed … by Groq` → `clean-up took …` (when it ran) → `typed (N chars)`
   (`inserted (N chars)` with the GNOME extension) → `done N ms after release`.
4. With **Return to where you started**, after the next login: the log says `GNOME extension connected`. Ask them to start in one
   browser tab and switch tabs while talking. Expect `filled in the background` (Firefox) or a "Click to insert" pill (Chrome).
5. With **Work without internet**: ask them to turn off Wi-Fi and repeat. Expect `transcribed … by this computer`. The first
   time takes longer, because the model has to load.

## Troubleshooting

| Symptom | Fix |
|---|---|
| No `recording` line | The user isn't in the `input` group yet (log out and in), or another key was held. |
| Nothing happens on macOS | Accessibility or Input Monitoring isn't allowed. After an update: switch yap off and on in both lists. |
| `skipped: … too short or silent` | Hold longer, speak louder, or check the input level in the system settings. |
| `ydotool failed` | `systemctl --user enable --now ydotoold`. ydotool must be 1.0 or newer. |
| "Groq didn't accept your key" | Wrong or deleted key. |
| "Groq's free limit reached" | HTTP 429. Wait, switch on **Work without internet** (Linux), or upgrade at Groq. |
| "You're offline" | No internet and no model: switch on **Work without internet** (Linux). |
| "Voice model downloading, N%" | Groq is off and the model isn't complete. Open yap to continue the download. |
| "Your microphone is silent or muted" | The microphone sends pure silence. Check the input device in the system settings. |
| Text only goes to the focused field | **Return to where you started** is off, or the extension isn't loaded yet: log out and in, then `gnome-extensions info yap@adityapokuri229.github.io`. |
| Slang or Hindi words garbled | Switch on **Casual speech**, or write a `whisper_prompt` in their style. |
| No updates | A copy made with git doesn't update itself. On macOS, yap must be in Applications. |

## Customising

The code is small on purpose; edit it directly. How the parts work together: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

- `whisper_core.py`: the shared pipeline (config, silence check, Groq, clean-up, names, history, shortcut timing).
- `yap_voice.py` (with `ui/voice.npz`): the detector that tells a voice from noise, on every system.
- `yap`: the Linux app. `yap_audio.py` (microphone), `yap_local.py` (the model on this computer), `yap_insert.py` (where the text
  goes), `yap_shell.py` and `extension/` (GNOME), `yap_pill.py` (the pill).
- `yap.py`: the Windows and macOS app.
- `yap_window.py` and `ui/window.css`: the window on Linux. `ui/settings.html`: the same window on Windows and macOS. Change both.
  `yap_settings.py`: what the switches do and the texts that explain them.
- `updater.py`: updates on every system.
- More shortcuts: `HOTKEYS` in `whisper_core.py` (Linux), the key sets in `start_hotkey_listener` in `yap.py` (Windows, macOS).
- After a change, run `python tests/test_core.py`, `python tests/test_app.py` and `python tests/test_update.py`.
