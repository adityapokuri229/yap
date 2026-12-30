<div align="center">

# yap

**Hold `Ctrl+Shift`, talk, let go. Clean text appears where you started talking.**

Free, open-source, Wispr Flow-style dictation for Linux, Windows and macOS.<br>
No subscription, no account, no Electron.

<img src="assets/demo.svg" alt="yap demo: a rambling spoken sentence turns into a clean numbered list" width="760">

[Install](#install) · [How it works](#how-it-works) · [The window](#the-window) · [Privacy](#privacy) · [FAQ](#faq)

</div>

## Why yap

- **The text goes where you started.** Switch tabs or windows while you talk: yap still fills the field you began in,
  without touching what you're looking at. (Linux with GNOME, off until you switch it on.)
- **It types what you meant.** "Meet at 7, sorry 8" becomes "Meet at 8 PM". Spoken lists become numbered lists,
  um and uh disappear, and names are spelled your way.
- **Fast.** On Linux your voice is on its way while you're still talking, so the text usually lands about half a second
  after you let go.
- **Works without internet (Linux).** Switch it on, and a voice model on your own computer takes over whenever Groq
  can't be reached.
- **Talks like you.** Slang and mixed languages (Gen Z, Hinglish in Roman script) stay as you said them.
- **Small and free.** No Electron and no account with us. Groq's free plan gives you about 200 dictations a day.

## Install

You need a free Groq API key: sign in at [console.groq.com/keys](https://console.groq.com/keys) →
**Create API Key**. yap asks for it the first time it opens.

**Linux** (made for GNOME on Wayland; X11 and other desktops work too)
```bash
curl -fsSL https://raw.githubusercontent.com/adityapokuri229/yap/main/install.sh | bash
```
Or download `yap-linux.tar.gz` from [Releases](https://github.com/adityapokuri229/yap/releases/latest):
```bash
tar xzf yap-linux.tar.gz && ./yap-linux/install.sh
```
Either way it installs what's needed (asks for your sudo password), adds yap to your app menu, starts it on login
and opens the window. Log out and back in once if it tells you to.

**Windows / macOS:** download from [Releases](https://github.com/adityapokuri229/yap/releases/latest), run it,
paste your key, done.

- Windows: `yap-windows.exe`. If SmartScreen warns, **More info → Run anyway** (the app isn't code-signed yet).
- macOS: `yap-macos.zip`, unzip, right-click the app → **Open** the first time (it isn't notarized yet). Allow **Microphone**,
  **Accessibility** and **Input Monitoring** in System Settings → Privacy & Security.

**Let an AI agent do it:** tell Claude Code, Cursor or Codex *"set up yap for me"* in this repo. It follows
[AGENTS.md](AGENTS.md) and asks you the right questions.

From source, manual steps, autostart on Windows/macOS and offline mode: [docs/INSTALL.md](docs/INSTALL.md).

## How it works

1. Hold **`Ctrl+Shift`** (shortcuts like `Ctrl+Shift+T` still work). A small pill shows that it's
   listening. `Esc` cancels.
2. Talk. Let go. Your speech is turned into text and tidied up.
3. The text is typed where your cursor is.

Two extras are **off until you switch them on** (Linux):

- **Work without internet** (510 MB download): takes over when Groq can't be reached or its free limit is used up. It uses
  memory only while it works (about 800 MB).
- **Return to where you started** (GNOME): switch tabs or windows while you talk, and yap fills the field you began in.
  Some apps don't allow that in the background (Chrome is one): then the pill says **Click to insert** and waits. It adds
  a small GNOME extension, which loads the next time you log in. Switching it off removes it again.

On Windows and macOS yap types into whatever is focused.

| You say | yap types |
|---|---|
| Let's have the meeting at 7pm, sorry, 8pm. | Let's have the meeting at 8 PM. |
| Um, so uh I was thinking we could, uh, go tomorrow. | So I was thinking we could go tomorrow. |
| I need to buy bananas, apples. | I need to buy:<br>1) Bananas<br>2) Apples |
| Send it to john at gmail dot com by five thirty pm tomorrow. | Send it to john@gmail.com by 5:30 PM tomorrow. |
| Hey Sam new paragraph thanks for the update new line see you Monday. | Hey Sam<br><br>Thanks for the update.<br><br>See you Monday. |
| Ah, kal ka plan cancel ho gaya, um, but I'll come. | Kal ka plan cancel ho gaya, but I'll come. |

## The window

Search **yap** in your app menu (Start menu, Launchpad, GNOME Activities). Changes are saved right away.

<p align="center">
  <img src="assets/window.png" alt="yap's main page and history" width="760">
</p>

- Try it out in the field at the top.
- **Tidy up**, **Casual speech**, **Copy to clipboard** and the two extras are plain switches.
- **Names** are words yap should spell your way ("grok" → "Groq").
- **History** keeps what you've said, searchable, one click to copy, only on your computer.

Everything is saved in `~/.config/yap/config.json` (Windows: `%USERPROFILE%\.config\yap\config.json`).
Every key, with defaults: [AGENTS.md → Step 3](AGENTS.md#step-3-write-the-config).

## Privacy

- **With a Groq key:** your voice goes to [Groq](https://groq.com/privacy-policy/) to be turned into text, and the text
  goes there again to be tidied up. Nothing else leaves your machine. No analytics, no telemetry. On Linux it's sent
  while you talk, so part of a dictation you cancel may already have been sent.
- **Without a key (Linux):** switch on **Work without internet**, and nothing you say leaves your computer.
- Your history is a file only you can read. Switch it off or clear it whenever you like. yap never logs what you said.
- Your API key is stored only in your local config file (readable only by you).
- Once a day yap asks GitHub whether there's a new release and installs it (checksum-verified). Nothing about you
  is sent.

## FAQ

**Is it really free?** Yes. Since December 2026 [Groq's free plan](https://console.groq.com/docs/rate-limits) allows 100
requests a day for each of its models. yap uses two for your voice, so that's about 200 dictations a day (at most 2 hours
of talking each), and Tidy up can fix 100 of them. After that, **Work without internet** takes over if it's on;
otherwise wait, or upgrade at Groq.

**Does it work on Wayland?** Yes, that's what the Linux app is made for. yap types into the focused
field with `ydotool`; the optional GNOME extension can also return text to the window you started in.

**Hindi, Hinglish, other languages?** Groq Whisper is multilingual. Switch on **Casual speech** to keep slang
and Hinglish the way you say it. The offline model knows English and 24 other European languages, but not Hindi.

**How is this different from Wispr Flow / OpenWhispr / Handy?** It remembers where you started talking, it's small
(no Electron), it leaves your clipboard alone, and it's free.

## Contributing

Bugs and ideas welcome: [open an issue](https://github.com/adityapokuri229/yap/issues). See
[CONTRIBUTING.md](CONTRIBUTING.md). The code is small on purpose:

| File | What |
|---|---|
| `whisper_core.py` | Shared: config, silence check, Groq, clean-up, dictionary, history, hotkey timing |
| `yap` | Linux app: ties the parts below together |
| `yap_audio.py`, `yap_local.py` | Microphone; the model on your computer |
| `yap_insert.py`, `yap_shell.py`, `extension/` | Putting text into the right field; the GNOME extension |
| `yap_pill.py`, `yap_window.py`, `ui/window.css` | The pill and the window |
| `yap.py` | Windows/macOS app |
| `yap_settings.py`, `ui/settings.html` | What the switches do; the Windows/macOS window (system web view) |
| `updater.py` | Daily auto-update from GitHub releases, checksum-verified |

The offline voice is [Parakeet Ultra](https://huggingface.co/moondream/parakeet-ultra) (CC BY 4.0), run by
[transcribe.cpp](https://github.com/handy-computer/transcribe.cpp) (MIT).

## License

[MIT](LICENSE)
