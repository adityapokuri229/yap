# Installing yap

The quick way is in the [README](../README.md#install). This page has every manual step.

You need a free Groq API key for everything except fully-offline Linux:
1. Sign in at https://console.groq.com (Google, GitHub or email). No credit card.
2. **API Keys** (https://console.groq.com/keys) → **Create API Key** → name it `yap` → **Submit**.
3. Copy it now (starts with `gsk_`); Groq shows it once. Paste it into yap's window.

Keep it private. If it leaks, delete it on the API Keys page and make a new one.

## Linux (native app, recommended)

Uses `evdev` (hotkey), `parecord` (mic), `ydotool` (typing), GTK (pill and window), and optionally
a GNOME Shell extension and AT-SPI (returning text to where you started). Best on GNOME Wayland; works on X11 and other desktops. `install.sh` does all of this; manual steps:

1. Packages:
   ```bash
   # Fedora
   sudo dnf install -y python3-gobject python3-cairo gtk3 at-spi2-core python3-numpy python3-evdev ydotool pulseaudio-utils
   # Debian / Ubuntu
   sudo apt install -y python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-atspi-2.0 python3-numpy python3-evdev ydotool pulseaudio-utils
   # Arch
   sudo pacman -S --needed python-gobject python-cairo gtk3 at-spi2-core python-numpy python-evdev ydotool libpulse
   ```
   yap needs **ydotool 1.0 or newer** (`ydotool type --key-delay`). Older Ubuntu releases ship 0.1.x: build a
   newer one from https://github.com/ReimuNotMoe/ydotool if typing fails.
2. Let your user read the keyboard and type:
   ```bash
   sudo usermod -aG input $USER
   echo 'KERNEL=="uinput", GROUP="input", MODE="0660"' | sudo tee /etc/udev/rules.d/80-uinput.rules
   sudo udevadm control --reload-rules && sudo udevadm trigger
   ```
   Log out and back in.
3. Get the code and link it:
   ```bash
   git clone https://github.com/adityapokuri229/yap.git ~/.local/share/yap
   cd ~/.local/share/yap && ./install.sh
   ```
   `install.sh` also writes `~/.config/systemd/user/yap.service` and `ydotoold.service` and enables them.
4. Check: `systemctl --user status yap`, logs with `journalctl --user -u yap -f`.
   The window: search **yap** in the app menu (or run `yap --setup`). Updates install themselves; in a git
   checkout use `git pull && ./update.sh`.

### Optional: return text to where you started (GNOME)

Off by default. Open yap and switch on **Return to where you started**, then log out and back in once.
Switching it on:

- copies yap's extension to `~/.local/share/gnome-shell/extensions/yap@adityapokuri229.github.io`. It tells yap which
  window you started in, hands text to it and draws the pill; it only answers yap.
- turns on GNOME's accessibility setting (`toolkit-accessibility`), because apps only let their text fields be filled in
  the background while it's on.

Switching it off removes the extension and puts the setting back.

### Optional: work without internet

Off by default. Open yap and switch on **Work without internet**: it downloads a 510 MB voice model (checked against fixed
SHA-256 sums, stored in `~/.local/share/yap-voice`). The model takes over when Groq can't be reached or its free limit is
used up. It uses about 800 MB of memory while it works, none otherwise. Without a Groq key it does all the work, and
nothing you say leaves your computer.

An existing whisper.cpp setup (`whisper-cli` in your `PATH` and `"model_path"` in the config) is still used as a last
resort when Groq can't be reached and the voice model isn't installed.

## Windows

**Binary:** download `yap-windows.exe` from [Releases](https://github.com/adityapokuri229/yap/releases/latest)
and run it. SmartScreen: **More info → Run anyway**. On first run yap adds itself to the Start menu;
opening it from there while it's running shows its settings.

**From source:** install Python 3.10+ from python.org (tick **Add python.exe to PATH**), then:
```powershell
git clone https://github.com/adityapokuri229/yap.git
cd yap
pip install -r requirements.txt
pythonw yap.py
```

**Start on login:** `Win + R` → `shell:startup` → put a shortcut to `yap-windows.exe` (or `pythonw yap.py`) there.

## macOS

**Binary:** download `yap-macos.zip` from [Releases](https://github.com/adityapokuri229/yap/releases/latest),
unzip, move the app to Applications, right-click → **Open** the first time. It then shows up in Launchpad
and Spotlight; opening it again while it's running shows its settings.

**From source:**
```bash
brew install python python-tk
git clone https://github.com/adityapokuri229/yap.git && cd yap
pip3 install -r requirements.txt
python3 yap.py
```

Allow the app (or your Terminal) in **System Settings → Privacy & Security** under **Microphone**,
**Accessibility** and **Input Monitoring**, then restart it.

**Start on login:** System Settings → General → **Login Items** → add the app.

## Uninstall (Linux)

```bash
systemctl --user disable --now yap ydotoold
rm -f ~/.config/systemd/user/{yap,ydotoold}.service ~/.local/bin/yap ~/.local/share/applications/yap.desktop
rm -rf ~/.local/share/yap ~/.local/share/yap-voice ~/.config/yap
# If "Return to where you started" was on (or switch it off in yap first):
gnome-extensions uninstall yap@adityapokuri229.github.io
gsettings reset org.gnome.desktop.interface toolkit-accessibility   # unless you use a screen reader
```
