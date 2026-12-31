# Changelog

yap updates itself, so you don't have to do anything to get a new version. The newest version is at the top.

## 0.3.9 (2026-12-31)

Three fixes for the **Mac**:

- The text goes where your cursor is. Before, yap's pill became the active window and swallowed it.
- yap no longer closes by itself on newer versions of macOS.
- If macOS doesn't let yap type, the pill says so and the text is copied, so you can paste it. After a new version, yap also asks for
  the permission again by itself, and starts working as soon as you allow it.

## 0.3.8 (2026-12-31)

- **Mac:** yap connects to Groq on every Mac. Before, it said "Can't reach Groq" unless Python was installed. Updates failed for the
  same reason, so if you have an older version on a Mac, download yap once more.

## 0.3.7 (2026-12-31)

- Two dictations in a row no longer stick together ("Hello.How are you?"): yap ends every sentence with a space. A single word, such
  as an email address, stays without one.
- The exams JEE and NEET are spelled right, instead of "JEEE" and "neat".

## 0.3.6 (2026-12-31)

- New switch, **Tidy up with Alt**: `Ctrl + Shift` types your words as you said them, and `Ctrl + Shift + Alt` tidies them up. You
  can add Alt at any moment while you talk. On a Mac it's the left or right Option key. If your shortcut is `Ctrl + Alt`, the extra
  key is Shift.

## 0.3.5 (2026-12-31)

- Windows and macOS: `Ctrl + Shift` works right after you paste your key. Before, yap only listened once its first window was closed,
  although that window has a box to try it.
- Windows and macOS: `Ctrl + Shift` no longer stops working after a capital letter, a shortcut or the lock screen.
- yap now knows a voice when it hears one. A small trained detector replaces the old rules: typing, coughs and rain are taken for
  speech about six times less often, and short words like "yeah" are hardly ever missed.
- A real "Thank you." is typed. Before, yap always threw it away, because Whisper likes to write it for noise.
- Linux: a better offline model, with fewer mistakes and the same size and speed. It downloads by itself if you use
  **Work without internet**; the old one keeps working until then and is deleted afterwards.
- Linux, offline: a pause to think no longer leaves a full stop and a capital letter in the middle of a sentence.

## 0.3.4 (2026-12-31)

- Soft voices, second try: short dictations and laptops with a noisy microphone still got "Didn't catch that". Now yap hears voices
  about ten times softer than before, the last word isn't cut off, and the waveform moves for soft voices too.
- Linux: the low rumble of a laptop's microphone is filtered out, so a soft voice comes through clearer.
- When Groq is slow, yap asks its second model after 0.8 seconds instead of 2.

## 0.3.3 (2026-12-31)

- You can sit back: yap hears soft voices, and microphones that are turned down low. Before, it often answered "Didn't catch that".
  It now listens for a voice instead of loudness, so silence, typing and fans still don't count.

## 0.3.2 (2026-12-31)

- **Names** no longer show up when you didn't say them. They were sent to the voice model as a hint, and it wrote them even
  in silence. Now they belong to **Tidy up**, and only count when you said something close to them. Without Tidy up, yap types exactly
  what it heard.
- New versions arrive faster: yap looks for one every hour instead of every 6 hours.
- The green dot in the logo, and in the recording pill on Windows and macOS, is now white.

## 0.3.1 (2026-12-31)

- Linux: going from page to page in yap's window is smooth. History no longer freezes while it opens.

## 0.3.0 (2026-12-31)

**New**

- A new window on every system: one page of switches. Rest the pointer on one to see what it does. Changes are saved right
  away.
- **History.** Find an earlier dictation, click to copy it, delete one or all of them. It stays on your computer and can be
  switched off.
- **Names.** Teach yap how to spell names and words, and what it often hears instead.
- **Casual speech** switch: keeps slang and Hinglish the way you say it.
- `Esc` cancels a dictation while you hold the keys.
- When something goes wrong, the pill says what: no internet, a muted microphone, a wrong key, or a used-up limit.
- Linux: **Work without internet** downloads a voice model that takes over when Groq can't be reached. It is
  500 MB, writes English, and is off by default.
- Linux: a **Groq** switch. When it's off, nothing you say leaves your computer.
- Linux with GNOME: **Return to where you started** puts the text into the field you started in, even if you switched tabs or
  windows while talking. Off by default.
- Linux: pick another shortcut (`Ctrl+Alt`, `Ctrl+Super` or the right `Ctrl`).
- macOS: a build for Macs with an Intel chip.

**Faster**

- Your voice is sent while you are still talking. Long dictations are ready about as fast as short ones.
- The microphone opens as soon as you press the keys, so the first word isn't cut.
- Clean-up is skipped when a sentence has nothing to fix.
- Linux: the window opens in a fraction of a second. It no longer needs a browser engine.

**More reliable**

- If Groq is slow or its free limit is used up, a second Whisper model is asked. Groq has allowed 100 requests a day for each
  model since December 2026.
- One stuck request no longer holds up the next dictation.
- Quiet voices are turned up before they are sent.
- Updates are checked every 6 hours, also after the computer was asleep. A new version must start on your computer before it
  replaces the old one.
- Windows: yap restarts by itself after an update. Older versions install the update to 0.3.0 but don't come back: open yap once from
  the Start menu.
- Linux: the one-line install now installs a copy that updates itself. Older ones never did: run the command once more.
- Your words are no longer written to the system log on Linux.

**Changed**

- **Tidy up** replaces the Smart and Light clean-up choice. The old settings still work in the config file.
- The new voice model replaces whisper.cpp as the way to work offline. An existing whisper.cpp model is still used as a last
  resort.

## 0.2.7 (2026-12-27)

- Linux: the start of a dictation no longer gets cut when it is also copied to the clipboard.

## 0.2.6 (2026-12-21)

- New switch: also copy each dictation to the clipboard. The text is still typed.

## 0.2.5 (2026-12-14)

- Dashes, curly quotes and dots are typed as plain keyboard characters. Some web forms garbled the words after them.

## 0.2.4 (2026-12-14)

- Whisper sometimes added the style hint to the end of real speech. Those sentences are removed now.

## 0.2.3 (2026-12-12)

- The settings window opens about 0.8 seconds faster.

## 0.2.2 (2026-12-12)

- yap waits until you have let go of `Ctrl`, `Shift` and `Alt` before it types. On Linux, Caps Lock no longer changes the text.
- Updates are always on. The Save button is always visible.

## 0.2.1 (2026-12-12)

- Clicks from a microphone that wakes up are no longer typed as words. The pill disappears the moment you let go.

## 0.2.0 (2026-12-12)

- A settings window in the app menu on every system, automatic updates, and a download for Linux (`yap-linux.tar.gz`).

## 0.1.1 (2026-12-12)

- New fonts and colours.

## 0.1.0 (2026-12-12)

- First release as yap: hold `Ctrl+Shift`, talk, let go. With a one-line installer for Linux and downloads for Windows and macOS.

## Before the first release (2026-12-11 to 2026-12-12)

yap started as "Local Whisper Flow", then "Whisper Flow Free".

- Push-to-talk with Groq's Whisper, and a small whisper.cpp model on Linux for when there is no internet.
- The text is typed into the field you are in, instead of being pasted.
- Clean-up: removes fillers, applies corrections ("7, sorry, 8" becomes 8) and makes numbered lists.
- A style hint, so slang and Hinglish stay the way you say them. Text that only repeats the hint is dropped.
- The last words are no longer cut off.
- On Linux, yap keeps running when a keyboard or headset disconnects.
