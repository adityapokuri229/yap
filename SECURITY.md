# Security

## What leaves your computer

- **With a Groq key (default):** your voice is sent to Groq (`api.groq.com`) to be turned into text, and the text is sent
  to Groq again when **Tidy up** has something to do. See Groq's privacy policy. On Linux, dictations longer than 1.5
  seconds are sent while you talk, so part of one you cancel with `Esc` may already have been sent.
- **Without a key, with "Work without internet" on (Linux):** nothing you say is sent anywhere. The voice model is downloaded once, from GitHub, PyPI and
  Hugging Face, and used only if its SHA-256 matches the one in the source code.
- yap has no telemetry or analytics. Once a day it asks GitHub for the latest release (no data about you is
  sent); a new version is installed only if its SHA-256 matches the release's `checksums.txt`. Updates are
  always on, so everyone gets security and bug fixes.

Your Groq key is stored in `~/.config/yap/config.json` and your history in `history.jsonl` next to it (permissions `600`
on Linux/macOS). Don't share or commit them. What you say is never written to the system log.

yap reads keyboard events (to detect `Ctrl+Shift`) and types text as keystrokes. On Linux this needs membership of
the `input` group, which lets any program you run read input devices; that's the same trade-off every Wayland
dictation tool makes.

"Return to where you started" (off by default) adds a GNOME extension. It can see the focused window's title, switch
windows and insert text, and it only answers the program that owns yap's name on your session bus. It also turns on GNOME's
accessibility setting, which lets programs you run read and fill text fields. Switching it off undoes both.

## Reporting a vulnerability

Please don't open a public issue. Use GitHub's **Report a vulnerability** button under the **Security** tab of this
repository. You'll get a reply within a week.
