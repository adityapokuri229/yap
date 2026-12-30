# Contributing

Thanks for helping. yap stays **small, light and simple**: plain Python, few dependencies, no frameworks. Every new switch has to
earn its place. For anything big, open an issue first.

How the parts fit together: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Set it up

**Linux**
```bash
git clone https://github.com/adityapokuri229/yap.git && cd yap
./install.sh
```
`install.sh` runs yap from this folder. After each change, `./update.sh` restarts it, and
`journalctl --user -u yap -f` shows what it does.

**Windows and macOS**
```bash
git clone https://github.com/adityapokuri229/yap.git && cd yap
pip install -r requirements.txt
python yap.py
```

## Tests

They need no microphone, screen or Groq key, and they never send anything to Groq.

| Command | Checks |
|---|---|
| `python tests/test_core.py` | Groq requests, limits, silence, clean-up rules, shortcut, history, settings |
| `python tests/test_app.py` | The Windows and macOS app, with a stand-in microphone and keyboard |
| `python tests/test_update.py` | Updates on all three systems, with stand-in releases |
| `python tests/update_for_real.py` | A packaged app that really updates itself (needs `pip install pyinstaller`) |

The first three run in a few seconds. Run them before you open a pull request.

## Guidelines

- Shared logic goes into `whisper_core.py`, so that every system gets it.
- Both windows show the same switches and texts. Change `yap_window.py` and `ui/window.css` (Linux) together with
  `ui/settings.html` (Windows and macOS). The texts that explain the switches are in `ABOUT` in `yap_settings.py`.
- Never log or print API keys or anything the user said.
- Changes in `extension/` load after you log out and back in.
- Changes to `INTENT_PROMPT` or `DEFAULT_LLM_PROMPT`: show before and after examples in the pull request. A prompt must never
  change the meaning or answer the text.
- Say on which system you tested your change.

## Releasing

Everyone gets a release within hours, so only release what you have tested.

1. Raise `__version__` in `whisper_core.py`, add the version to [CHANGELOG.md](CHANGELOG.md) and commit.
2. Try the builds first: on GitHub, **Actions → Release → Run workflow** builds and tests every system without publishing.
3. Tag it, for example: `git tag v0.3.0 && git push origin main v0.3.0`.

The workflow publishes the files and `checksums.txt` only if every build starts. Pushes to `main` without a tag don't reach users.

## Reporting a bug

Tell us your system (for example Fedora with GNOME on Wayland), how you installed yap, and what the pill said. On Linux, add the
log lines from around that moment:
```bash
journalctl --user -u yap -n 50
```
The log doesn't contain what you said. Read it through anyway before you post it.
