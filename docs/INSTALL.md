# Installing yap

Pick your system: [Linux](#linux) · [Windows](#windows) · [macOS](#macos)

Also here: [Groq key](#your-free-groq-key) · [Offline mode](#offline-mode) · [Return to where you started](#return-to-where-you-started) ·
[Updates](#updates) · [Troubleshooting](#troubleshooting) · [Uninstall](#uninstall)

## What you need

| | Linux | Windows | macOS |
|---|---|---|---|
| System | A desktop with systemd. Best on GNOME with Wayland; X11 and other desktops work too | Windows 11, or Windows 10 with WebView2 | Apple chip or Intel |
| Download | `yap-linux.tar.gz` | `yap-windows.exe` | `yap-macos.zip` (Apple chip), `yap-macos-intel.zip` (Intel) |
| Works without Groq and internet | Yes, with a 500 MB download | No | No |
| Memory | About 55 MB. The offline model adds about 800 MB while it works | Not measured | Not measured |

Everyone also needs a microphone and a Groq key. Only fully offline Linux works without a key.

## Your free Groq key

1. Sign in at [console.groq.com](https://console.groq.com) with Google, GitHub or email. No credit card is needed.
2. Open [API Keys](https://console.groq.com/keys), choose **Create API Key**, and give it a name such as `yap`.
3. Copy the key. It starts with `gsk_`, and Groq shows it only once.
4. Paste it into yap's window. yap checks it and saves it by itself.

The free plan allows 10 requests a minute and 100 a day for each model. yap uses two speech models, so that is about 200
dictations a day. Keep the key to yourself. If it leaks, delete it on the same page and make a new one.

## Linux

**Install**

Download `yap-linux.tar.gz` from [Releases](https://github.com/adityapokuri229/yap/releases/latest), then:
```bash
tar xzf yap-linux.tar.gz && ./yap-linux/install.sh
```
Or use one command, which downloads and unpacks the same file:
```bash
curl -fsSL https://raw.githubusercontent.com/adityapokuri229/yap/main/install.sh | bash
```

The installer asks for your password, because it:

- installs the packages that are missing (Fedora, Debian, Ubuntu and Arch),
- adds you to the `input` group and adds a rule for `/dev/uinput`, so that yap can notice the shortcut and type,
- puts yap into the app menu and starts it when you log in.

**First start**

Log out and back in if the installer says so. yap then opens its window by itself. Paste your key, click into any text field, hold
`Ctrl + Shift`, talk, and let go. To open the window later, search for **yap** in the app menu.

<details>
<summary>By hand, step by step</summary>

1. Packages:
   ```bash
   # Fedora
   sudo dnf install -y python3-gobject python3-cairo gtk3 at-spi2-core python3-numpy python3-evdev ydotool pulseaudio-utils
   # Debian, Ubuntu
   sudo apt install -y python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-atspi-2.0 python3-numpy python3-evdev ydotool pulseaudio-utils
   # Arch
   sudo pacman -S --needed python-gobject python-cairo gtk3 at-spi2-core python-numpy python-evdev ydotool libpulse
   ```
   yap needs ydotool 1.0 or newer. Older Ubuntu releases have 0.1. If nothing is typed there, build a newer one from
   [its repository](https://github.com/ReimuNotMoe/ydotool).
2. Let your user read the keyboard and type:
   ```bash
   sudo usermod -aG input $USER
   echo 'KERNEL=="uinput", GROUP="input", MODE="0660"' | sudo tee /etc/udev/rules.d/80-uinput.rules
   sudo udevadm control --reload-rules && sudo udevadm trigger --name-match=uinput
   ```
   Log out and back in.
3. Download `yap-linux.tar.gz` and run the installer in it. It finds the packages and skips that part:
   ```bash
   tar xzf yap-linux.tar.gz && ./yap-linux/install.sh
   ```
   It writes `yap.service` and `ydotoold.service` to `~/.config/systemd/user` and starts them.
4. Check that it runs:
   ```bash
   systemctl --user status yap
   ```

</details>

### Offline mode

Open yap and switch on **Work without internet**. It downloads a voice model once (500 MB) and keeps it in
`~/.local/share/yap-voice`. If the download is interrupted, it continues when you open yap again.

- With **Groq** on, the model takes over only when Groq can't be reached, doesn't answer, or its free limit is used up.
- With **Groq** off, the model does all the work and nothing you say leaves your computer. **Work without internet** switches
  itself on and stays on until you switch Groq on again. Your key is kept.
- It always writes English.
- **Tidy up**, with its **Names**, and **Casual speech** need Groq, so text from the offline model is typed as it was heard.
- It needs about 800 MB of memory while it works, and none otherwise.
- It runs on 64-bit Intel, AMD and ARM processors.

To remove the model, switch **Work without internet** off and choose **Delete download**.

If you already use whisper.cpp, yap can use it as a last resort: `whisper-cli` has to be in your `PATH`, and `model_path` in the
config has to point to a model.

### Return to where you started

GNOME only (46 to 51). Switch it on in yap's window, then log out and back in once. Start talking in one field, switch to
another tab or window, and the text still lands in the first field.

- Firefox and most GNOME apps are filled in the background.
- Chrome doesn't allow that. The pill then shows **Click to insert**: click it and yap brings you back and inserts the text.

Switching it on installs yap's GNOME extension and turns on GNOME's accessibility setting, because programs only let their text
fields be filled from outside while it's on. Switching it off undoes both.

## Windows

**Install**

1. Download `yap-windows.exe` from [Releases](https://github.com/adityapokuri229/yap/releases/latest) and put it in a folder
   where it can stay, not in Downloads.
2. Open it. Windows may show a blue warning, because the app isn't signed with a paid certificate. Choose **More info**, then
   **Run anyway**.
3. Paste your key. yap adds itself to the Start menu.

**Use**

Hold `Ctrl + Shift`, talk, and let go. To open the window, open yap from the Start menu while it is running.

**Start with Windows**

Press `Win + R`, enter `shell:startup`, and put a shortcut to `yap-windows.exe` into the folder that opens.

**From source** (Python 3.10 or newer)
```powershell
git clone https://github.com/adityapokuri229/yap.git
cd yap
pip install -r requirements.txt
pythonw yap.py
```

## macOS

**Install**

1. Download from [Releases](https://github.com/adityapokuri229/yap/releases/latest): `yap-macos.zip` for a Mac with an Apple
   chip, `yap-macos-intel.zip` for one with an Intel chip. **Apple menu → About This Mac** shows which one you have.
2. Unzip it and **move yap to the Applications folder before you open it.** If you open it from Downloads, macOS runs it from a
   read-only place, and yap can't update itself there.
3. Right-click yap and choose **Open** the first time. If macOS still refuses, go to **System Settings → Privacy & Security** and
   choose **Open Anyway**. The warning appears because the app isn't signed with a paid Apple certificate.
4. Paste your key.
5. Allow yap in **System Settings → Privacy & Security** under **Microphone**, **Accessibility** and **Input Monitoring**. If
   the shortcut does nothing after that, quit yap and open it again.

**Use**

Hold `Ctrl + Shift` (the Control key, not Command), talk, and let go. To open the window, open yap again while it is running.

**Start at login**

**System Settings → General → Login Items**, then add yap.

**From source**
```bash
brew install python python-tk
git clone https://github.com/adityapokuri229/yap.git && cd yap
pip3 install -r requirements.txt
python3 yap.py
```
In this case, allow your terminal instead of yap.

## Updates

yap updates itself. It looks for a new version shortly after it starts and then every hour, checks the download, makes sure the
new version starts on your computer, and restarts. It never does this while you are dictating.

- **macOS:** after an update, macOS may ask for Accessibility and Input Monitoring again, because the app isn't signed with a paid
  Apple certificate. Allow yap again when it asks.
- **Windows, updating from a version before 0.3.0:** the update is installed, but yap doesn't start again by itself. Open it once
  from the Start menu. From 0.3.0 on it restarts by itself.
- **Linux, if you used the one-line command before 0.3.0:** that copy never updated itself. Run the command once more; the new
  copy does.
- **A git checkout of your own** doesn't update itself: use `git pull && ./update.sh`.

## Troubleshooting

When something goes wrong, the pill says why. On Linux, the log has more:
```bash
journalctl --user -u yap -f
```

| What you see | What to do |
|---|---|
| Nothing happens when you hold the keys (Linux) | Log out and back in after installing, so that your user is in the `input` group. |
| Nothing happens when you hold the keys (macOS) | Allow yap under Accessibility and Input Monitoring, then open it again. |
| **Copied. Allow yap in Accessibility to type** (macOS) | Paste the text with `Cmd + V`. Then allow yap under Accessibility. |
| Nothing happens when you hold the keys (Windows) | Up to version 0.3.4: close yap's window first, it only listens after that. Also, Windows doesn't let normal programs type into a program that runs as administrator. Try another program. |
| **Your microphone is silent or muted** | Check the input device in your system's sound settings. |
| **No microphone found** (Windows, macOS) | Connect one, or allow the microphone in the privacy settings. |
| **Didn't catch that** (Linux) | Hold the keys a little longer, or speak louder. |
| **Groq didn't accept your key** | Open yap, choose **Groq**, and paste a new key. |
| **Groq's free limit reached** | Wait a minute, or until tomorrow if you used up the day. On Linux, **Work without internet** takes over. |
| **You're offline** | Check your connection. On Linux, switch on **Work without internet**. |
| **Voice model downloading** (Linux) | Groq is off and the model isn't complete yet. Open yap to see how far it is. |
| Text is recorded but nothing is typed (Linux) | Run `systemctl --user enable --now ydotoold`, and check that ydotool is version 1.0 or newer. |
| The text is changed, but you want it word for word | Switch off **Tidy up**. With **Tidy up with Alt** you choose each time: `Ctrl + Shift` types what you said, `Ctrl + Shift + Alt` tidies it up. |
| Names are spelled wrong | Switch on **Tidy up** or **Tidy up with Alt**, and add them under **Names**. |
| Slang or Hinglish comes out wrong | Switch on **Casual speech**. |

## Uninstall

**Linux**

Switch off **Return to where you started** in yap first, if it is on. Then:
```bash
systemctl --user disable --now yap ydotoold
rm -f ~/.config/systemd/user/{yap,ydotoold}.service ~/.local/bin/yap ~/.local/share/applications/yap.desktop
rm -rf ~/.local/share/yap ~/.local/share/yap-voice
```
Skip `ydotoold` in the first two lines if you use ydotool for something else.

**Windows**

End yap in the Task Manager, delete `yap-windows.exe`, and remove **yap** from the Start menu and the startup folder.

**macOS**

Quit yap and move it from Applications to the Trash. Remove it from Login Items.

**Your settings and history** are in `~/.config/yap` (Windows: `%USERPROFILE%\.config\yap`). Delete that folder too if you don't
want to keep them.
