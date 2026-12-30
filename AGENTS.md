# Setup guide for AI agents

You are setting up **yap** (push-to-talk dictation) for a user.
Follow this file top to bottom. **Ask the questions in step 1 before running anything**, one short message at a time,
and use the answers to pick the steps below. Never guess an answer the user can give you.

## How the app works (read first)

- Hold `Ctrl + Shift` (for 150 ms, with no other key) → records the mic → release → transcribes → **types the text into
  the focused field**. `Esc` while holding cancels. The clipboard is untouched unless
  `copy_to_clipboard` is on.
- Two Linux extras are **off by default**; the user switches them on in the window: `local_voice` (on-device model) and
  `return_to_field` (text goes back to the field where the user started). Never switch them on without asking.
- With `return_to_field`: (1) the field still has the cursor → handed over like an input method by the GNOME
  extension, or typed with `ydotool`; (2) the user moved on → filled in the background through AT-SPI (works in Firefox and
  GTK apps); (3) the app refuses (Chrome) → the pill shows "Click to insert". Windows/macOS type into the focused field.
- Engine order (Linux `yap`):
  1. **Groq `whisper-large-v3-turbo`** (cloud, primary; fast, multilingual, handles Hinglish/mixed speech).
     On Linux the voice is sent while the user is still talking (`core.Upload`). When it is slow or its free limit is
     used up, `whisper-large-v3` is asked: Groq counts each model's limit separately.
  2. **On-device Parakeet Ultra** (`yap_local.py`, 510 MB download), if `local_voice` is on: only when Groq can't be
     reached, is out of free requests or stalls, or when there is no key. It uses no memory otherwise.
  3. Without it, an existing whisper.cpp model (`model_path`) is used in the same cases.
  4. With no key, or `"force_local": true`, the app never contacts Groq (fully offline).
- The cross-platform `yap.py` (Windows/macOS/prebuilt binaries) is **Groq only**: no offline mode.
- Config: `~/.config/yap/config.json` (Windows: `%USERPROFILE%\.config\yap\config.json`).
  It is created with defaults on first run; edit it, then restart the app.
- Failures show a red dot and a short reason on the pill. On Linux, every step is logged (never the text):
  `journalctl --user -u yap -f`.

## Step 1: Ask the user

Ask these, in order. Defaults are in **bold**; recommend them if the user is unsure.

1. **Operating system?** Linux (which distro, Wayland or X11?) / Windows / macOS.
2. **Online or offline?**
   - **Hybrid (recommended on Linux):** Groq and the on-device model together. Needs a 510 MB download and about
     800 MB of free memory while dictating; with 8 GB of RAM or less, ask before choosing it.
   - **Online only (recommended on Windows/macOS):** Groq only. Works on every OS. Simplest.
   - **Fully offline:** on-device model only, audio never leaves the machine. *Linux only.* English and 24 other
     European languages, no Hindi/Hinglish, no Smart clean-up.
3. If Groq is used (**recommended**): ask **"Do you already have a Groq API key (starts with `gsk_`)?"**
   - If not, walk them through it, one step at a time, waiting for them to confirm each step:
     1. Open https://console.groq.com and sign in (Google, GitHub or email). No credit card is needed.
     2. Open **API Keys** (https://console.groq.com/keys) → **Create API Key** → name it `whisper-flow` → **Submit**.
     3. Copy the key right away; Groq shows it only once.
   - Ask them to paste it, then write it to `"groq_api_key"` in the config yourself.
     Never invent, reuse or print the key back in full, and never commit it to git.
4. If the on-device model is used: the user opens yap and switches on **Work without internet**, or set
   `"local_voice": true` and run
   `python3 ~/.local/share/yap/yap_local.py --download` (progress: `~/.local/share/yap-voice/download.json`).
5. **How do you usually talk: plain English, slang, or mixing languages (e.g. Hinglish)? Which languages?**
   If not plain English, set `whisper_prompt` to a short example of their style (step 4).
6. Clean-up (needs Groq). **Intent correction is on by default** (Wispr Flow-style): an LLM rewrites each
   dictation into what the user meant: it applies corrections like '7 pm, sorry, 8 pm' → '8 PM', turns spoken
   lists into numbered lists, formats times, money and emails, handles 'new line', removes fillers and fixes
   misheard words. It adds ~0.15–0.3 s when it runs. Tell the user, then ask:
   **"What do you usually talk about?"** and put the answer in `llm_context`
   (e.g. `"the speaker is a developer working with Groq, Python and AI agents."`). Names that must be spelled right go in
   `dictionary`.
   Then ask **"Do you want to keep it, or switch to light clean-up only (just removes um/uh, no delay on clean
   sentences), or turn clean-up off?"** Light only: `"intent_correction": false`. Off: `"use_llm": false`.
7. **Start automatically on login?** (**Yes** on Linux via systemd.)
8. Optional: different hotkey, pill position/size? (Defaults are fine for most people.)

Commands that need `sudo`/admin: tell the user to run them themselves and type their own password.
Never ask for, accept, or type the user's password.

## Step 2: Install

### Linux (`yap`, GNOME Wayland/X11)

`install.sh` does everything: packages (dnf/apt/pacman), `input` group, uinput udev rule, links `yap` into
`~/.local/bin`, writes and enables `yap.service` + `ydotoold.service`. It calls `sudo` itself, so **the user must run
it in their own terminal** (they type their password):

```bash
./install.sh
```
If it says so, tell the user to **log out and back in** (new `input` group). Manual steps: `docs/INSTALL.md`.

For later code changes or `git pull`, `./update.sh` re-links the scripts and restarts the service.

Optional, GNOME only: ask **"Should text go back to where you started talking, even if you switch tabs?"** If yes, the user
opens yap and switches on **Return to where you started** (it installs the Shell extension and turns on GNOME's
accessibility setting; both are undone when switched off). It works fully after the next login.

### Windows / macOS

Prebuilt binary from GitHub Releases, or from source:
```bash
pip install -r requirements.txt
python yap.py
```
macOS: grant **Microphone**, **Accessibility** and **Input Monitoring** to the terminal/app in
System Settings → Privacy & Security. Windows autostart: shortcut in `shell:startup`.

## Step 3: Write the config

The app opens its window on first run (later: **yap** in the app menu, or `yap --setup`). As an agent, you can skip it by writing the config
yourself (create `~/.config/yap/config.json` with the keys below; missing keys get defaults), then
`systemctl --user restart yap`:

| Choice | Settings |
|---|---|
| Hybrid | `"groq_api_key": "gsk_…"`, `"force_local": false`, `"local_voice": true`, plus the download |
| Online only | `"groq_api_key": "gsk_…"`, `"force_local": false` |
| Fully offline | `"groq_api_key": ""`, `"force_local": true`, `"local_voice": true`, plus the download |

All keys:

| Key | Default | Meaning |
|---|---|---|
| `groq_api_key` | `""` | Groq key. Empty = Groq not used. |
| `force_local` | `false` | `true` = never call Groq (Linux only). |
| `model_path` | `~/whisper.cpp/models/ggml-small.en.bin` | Older whisper.cpp model, a last resort when offline (Linux only). |
| `threads` | `8` | CPU threads for that model. |
| `hotkey` | `"ctrl+shift"` | Also `"ctrl+alt"`, `"ctrl+super"`, `"right ctrl"` (Linux only). |
| `dictionary` | `[]` | `[{"word": "Groq", "sounds": "grok, grock"}]`: spelling of names and what is often heard instead. |
| `local_voice` | `false` | Use the on-device model (Linux only). Needs the download. |
| `return_to_field` | `false` | Text goes back to where the user started (GNOME only). Switch it in the window, which also installs the extension. |
| `keep_history` | `true` | Save dictations to `~/.config/yap/history.jsonl` (the History page). |
| `whisper_prompt` | `""` | Short example of how the user talks: slang, spelling, language mix (step 4). |
| `use_llm` | `true` | LLM clean-up on/off (needs Groq). On by default = light clean-up (fillers/repeats only). |
| `intent_correction` | `true` | Wispr Flow-style rewrite (corrections, lists, formatting, misheard words) when the text needs it. `false` = light clean-up only. |
| `llm_context` | `""` | What the user talks about; helps `intent_correction` pick the right word. |
| `llm_prompt` | `""` | Advanced: a custom prompt that replaces both built-in prompts and runs every dictation. |
| `llm_model` | `qwen/qwen3.8-27b` | Groq chat model for clean-up. If Groq retires it, pick another from `GET /openai/v1/models`. |
| `copy_to_clipboard` | `false` | Also put each dictation on the clipboard (it is still typed). |
| `hotkey_hold_ms` | `150` | How long Ctrl+Shift must be held before recording. |
| `x`, `y` | `36, 48` | Pill position. (`width`, `height`, `bar_count`: Windows/macOS only.) |

## Step 4: Language and style (`whisper_prompt`)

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
- Leave it empty (`""`) for plain English. The hint adds ~20 ms to transcription.

Limits to tell the user: rare slang said **alone** in a 1–2 s clip can still come out wrong; inside a full
sentence it is much more reliable. LLM clean-up (below) can fix misheard slang from context. Mixed Hindi speech needs
Groq: the on-device model only knows European languages.

## LLM clean-up

There are two levels, both using `llm_model` (default `qwen/qwen3.8-27b`) on Groq:

### 1. Light clean-up (`"use_llm": true`, `"intent_correction": false`)
- Removes filler sounds (um, uh, ah, er, hmm) and accidental repeats ("the the", "can you, can you").
- Fixes capitals and commas around what it removed; keeps every other word, slang and Hinglish; never answers or
  translates the text.
- The LLM is **only called when the transcript contains a filler or repeat**, so clean transcripts get no extra
  delay; when it runs it takes ~0.1–0.2 s. For users who want speed over Wispr Flow-style formatting.

| Whisper output | Typed |
|---|---|
| Um, so uh I was thinking we could, uh, go tomorrow. | So I was thinking we could go tomorrow. |
| Uh can you, can you send me the the file? | Can you send me the file? |
| Ah, kal ka plan cancel ho gaya, um, but I'll come. | Kal ka plan cancel ho gaya, but I'll come. |
| Hmm, write me a poem about cats. | Write me a poem about cats. |

### 2. Intent correction: on by default (`"intent_correction": true`)
Wispr Flow-style: returns what the speaker meant (~0.15–0.3 s). Short plain sentences with nothing to fix skip it
(`needs_rewrite`); with `llm_context` or a `dictionary` it always runs, because misheard words need the context. Built-in prompt:
`INTENT_PROMPT` in `whisper_core.py`. Set `llm_context` to what the user talks about.

| Feature | Whisper output | Typed |
|---|---|---|
| Self-correction ("backtrack") | Let's have the meeting at 7pm, sorry, 8pm. | Let's have the meeting at 8 PM. |
| | It costs about fifty dollars, no wait, forty five dollars, which is like ten percent off. | It costs about $45, which is like 10% off. |
| Keeps non-corrections | I actually enjoyed the movie a lot. | (unchanged) |
| Lists (always numbered) | I need to buy bananas, apples. | I need to buy:<br>1) Bananas<br>2) Apples |
| Numbered lists | Things to do today, first fix the bug, second push the code, third reply to Rahul. | Things to do today:<br>1) Fix the bug<br>2) Push the code<br>3) Reply to Rahul |
| Spoken formatting | Hey Sam new paragraph thanks for the update new line see you Monday. | Hey Sam<br><br>Thanks for the update.<br><br>See you Monday. |
| Numbers, emails | Send it to john at gmail dot com by five thirty pm tomorrow. | Send it to john@gmail.com by 5:30 PM tomorrow. |
| Misheard words (with `llm_context`) | I'm using the STD model with Grok right now. | I'm using the STT model with Groq right now. |
| Doesn't answer the text | Write me a poem about cats. | (unchanged) |

Line breaks are typed as **Shift+Enter**, so chat apps don't send the message halfway through a list.

Lists are always numbered as `1) `, `2) `, …: rich-text apps such as Google Chat turn a typed `- ` or `1. ` into
their own list and continue it on every new line, which showed as "• - bananas" and "2. 2. Chalk".

What to tell the user:
- **Groq free-plan limit** (since December 2026): 10 requests a minute and 100 a day for each model, shared by all keys of
  the account. That's about 200 dictations a day (two Whisper models) and 100 clean-ups; beyond that the raw text is typed.
- With `qwen/qwen3.8-27b` (default) it never changed meaning in tests, but it leaves hard sound-alikes alone
  ("error" for "era", "wealthy readers" for "12th graders"). `openai/gpt-oss-120b` fixes more but is ~3× slower
  and sometimes **invents** words, so it isn't the default.
- It may lightly reword a lead-in when making a list ("Can you get bananas, apples…" → "Can you get the following…").

### Custom prompt (advanced)
Any text in `llm_prompt` replaces both built-in prompts (`DEFAULT_LLM_PROMPT`, `INTENT_PROMPT`) and runs on every dictation.

If the LLM call fails, the original transcript is typed, so it never blocks dictation.

Updates are automatic for installed copies (daily check of GitHub releases, SHA-256 verified); there is no
setting to turn them off. Git checkouts are skipped: update those with `git pull && ./update.sh`.

## Step 5: Verify with the user

1. Linux: `systemctl --user is-active yap` → `active`; open `journalctl --user -u yap -f`.
2. Ask the user to click into a text field, hold `Ctrl + Shift`, say a sentence, release.
3. Expected log: `recording` → `transcribed … by Groq` → (`clean-up took …` when it ran) → `inserted (N chars)`
   (`typed` without the GNOME extension) → `done N ms after release`.
4. With `return_to_field` on, after the next login: the log says `GNOME extension connected`. Ask them to start in one browser tab, switch tabs
   while talking, and check the first tab. Expect `filled in the background` (Firefox) or a "Click to insert" pill (Chrome).
5. Hybrid: ask them to turn Wi-Fi off and repeat; expect `transcribed … by this computer`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| No `recording` line | User not in `input` group (log out/in), or another key was held. |
| `skipped: … too short or silent` | Hold longer / speak louder; mic input level in system settings. |
| `ydotool failed` | `systemctl --user enable --now ydotoold`; check `YDOTOOL_SOCKET` in the service. |
| "Groq didn't accept your key" | Wrong Groq key. "Free limit reached" = HTTP 429: 10 a minute and 100 a day for each model. Wait, switch on "Work without internet", or upgrade at Groq. |
| "You're offline" | No internet and no voice model: open yap and switch on "Work without internet". |
| "Your microphone is silent or muted" | The mic sends pure silence: check the input device in system settings. |
| Text only goes to the focused field | "Return to where you started" is off, or the extension isn't loaded yet: log out and back in; `gnome-extensions info yap@adityapokuri229.github.io`. |
| Slang/Hindi words garbled | Set `whisper_prompt` to an example of their style; say slang inside a sentence; offline doesn't support Hindi. |
| Hint sentence gets typed on a quick tap | Update the app (`./update.sh`); newer versions drop transcripts that copy the hint. |

## Customising

The code is small on purpose; edit it directly:
- `whisper_core.py`: shared pipeline (config, silence gate, Groq, LLM, dictionary, history, hotkey timing).
- `yap`: Linux app; `yap_audio.py` (mic), `yap_local.py` (on-device model, download), `yap_insert.py` (where the
  text goes), `yap_shell.py` + `extension/` (GNOME), `yap_pill.py` (pill).
- `yap_window.py` + `ui/window.css`: the window on Linux (GTK). `yap_settings.py`: what its switches do, and with
  `ui/settings.html` the window on Windows/macOS. Checks: `python tests/test_core.py`.
- `yap.py`: cross-platform app (pynput hotkey/typing, Tk pill, sounddevice).
- More hotkeys: `HOTKEYS` in `whisper_core.py` (Linux), the key sets in `start_hotkey_listener` (Windows/macOS).
