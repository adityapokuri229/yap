# Security

## What leaves your computer

| When | What | Where |
|---|---|---|
| You dictate, with Groq on (the default) | Your voice and your style hint | Groq (`api.groq.com`), with your own key |
| **Tidy up** has something to fix | The text of that dictation, and any of your Names that sound like something in it | Groq |
| **Groq** is switched off, or there is no key (Linux) | Nothing you say | Nowhere: the voice model on your computer does the work |
| Every hour | A question for the latest version | GitHub |
| You switch on **Work without internet** | A one-time download of the voice model | GitHub, PyPI and Hugging Face |

- There is no yap server, no account, no telemetry and no analytics. What Groq does with your data is in Groq's privacy policy.
- Dictations longer than 1.5 seconds are sent while you talk. If you cancel one with `Esc`, a part of it may already have been
  sent.
- What you say is never written to the system log.

## What is stored on your computer

In `~/.config/yap` (Windows: `%USERPROFILE%\.config\yap`):

- `config.json`: your settings and your Groq key, as plain text.
- `history.jsonl`: your last dictations. Switch it off or delete it on the History page.

On Linux and macOS only your user can read these files. Don't share them or put them in a repository. If your key leaks, delete it
at [console.groq.com/keys](https://console.groq.com/keys) and make a new one.

## What yap may do on your computer

- **Keyboard.** yap sees key presses, because it has to notice the shortcut, and it types the text. It doesn't store or send
  what you type.
- **Linux.** Watching the keyboard needs membership of the `input` group. That lets every program you run read input devices, not
  only yap. Know this before you install it on a shared or high-security computer.
- **macOS.** It needs Microphone, Accessibility and Input Monitoring.
- **Return to where you started** (off by default, GNOME only) installs an extension that can see the title of the focused
  window, switch windows and insert text. It only answers the program that owns yap's name on your session bus. It also turns
  on GNOME's accessibility setting, which lets programs you run read and fill text fields. Switching it off undoes both.

## Updates

Updates are always on, so that everyone gets security fixes. A new version is downloaded from this repository's releases over
HTTPS and installed only if its SHA-256 matches the release's `checksums.txt` and it passes a start-up test on your computer. The
voice model is checked against SHA-256 sums in the source code.

The Windows and macOS downloads are not signed with a paid certificate. That's why both systems show a warning the first time.
You can compare a download with `checksums.txt` yourself, or run yap from source.

Only the latest version gets fixes.

## Reporting a vulnerability

Please don't open a public issue. Use GitHub's **Report a vulnerability** button under the **Security** tab of this repository.
You'll get a reply within a week.
