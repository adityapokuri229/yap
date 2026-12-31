<p align="center">
  <img src="assets/hero.svg" width="100%" alt="yap. You hold Ctrl + Shift and say: Um, so let's meet at 7, sorry, 8, and uh, bring snacks. You let go, and yap types: Let's meet at 8 and bring snacks.">
</p>

<p align="center">
  <a href="https://github.com/adityapokuri229/yap/releases/latest/download/yap-linux.tar.gz"><img src="assets/get-linux.svg" width="200" alt="Download for Linux"></a>
  <a href="https://github.com/adityapokuri229/yap/releases/latest/download/yap-windows.exe"><img src="assets/get-windows.svg" width="200" alt="Download for Windows"></a>
  <a href="https://github.com/adityapokuri229/yap/releases/latest/download/yap-macos.zip"><img src="assets/get-macos.svg" width="200" alt="Download for macOS with an Apple chip"></a>
  <a href="https://github.com/adityapokuri229/yap/releases/latest/download/yap-macos-intel.zip"><img src="assets/get-macos-intel.svg" width="200" alt="Download for macOS with an Intel chip"></a>
</p>

<p align="center">
  Talk instead of typing, in any app. Needs a <a href="https://console.groq.com/keys">free Groq key</a>, no credit card. Updates itself.
</p>

<p align="center">
  <a href="https://adityapokuri229.github.io/yap/"><img src="assets/web-page.svg" width="200" alt="Web page"></a>
  <a href="CHANGELOG.md"><img src="assets/changelog.svg" width="200" alt="Changelog"></a>
</p>

<br>

<p align="center">
  <img src="assets/says.webp" width="100%" alt="Four examples. Slips: 7pm, sorry, 8pm becomes 8 PM. Fillers: um and uh are gone. Lists: bananas, apples becomes a numbered list. Hinglish stays Hinglish.">
</p>

<p align="center">
  Tidied up every time, or only when you want it:<br>
  <kbd>Ctrl</kbd> <kbd>Shift</kbd> types what you said. Add <kbd>Alt</kbd>, and it types what you meant.
</p>

<br>

<p align="center">
  <img src="assets/speed.webp" width="100%" alt="After 16.5 seconds of talking the words are back in 288 ms with yap, and in 588 ms when everything is sent at the end. After 5 seconds of talking: 399 ms and 628 ms.">
</p>

<p align="center">
  Opening the microphone, connecting, sending: yap has done all of it by the time you let go.<br>
  <a href="docs/ARCHITECTURE.md#why-it-is-fast">How it gets this fast</a>
</p>

<br>

<p align="center">
  <img src="assets/architecture.webp" width="100%" alt="The keys go down and the microphone opens. While you talk, your voice goes to Whisper v3 turbo on Groq. If that is slow or out of free requests, Whisper large v3 is asked. Without internet or with Groq off, Parakeet Unified on your computer takes over. Qwen 3.8 27B tidies up Groq's text, and it is typed where your cursor is.">
</p>

<p align="center">
  About 55 MB of memory on Linux. No Electron, no account with us, no subscription.<br>
  <a href="docs/ARCHITECTURE.md">Every part, and why it is built this way</a>
</p>

<br>

<p align="center">
  <img src="assets/window.webp" width="100%" alt="Left: yap's one page of switches. Right: the history, with search.">
</p>

<p align="center">
  One page. Rest the pointer on a switch to see what it does.<br>
  On Linux, switch <b>Groq</b> off and nothing you say leaves your computer.
</p>

<br>

**On Linux, one line does it all:**

```bash
curl -fsSL https://raw.githubusercontent.com/adityapokuri229/yap/main/install.sh | bash
```

<details>
<summary><b>The first start</b> on Linux, Windows and macOS</summary>
<br>

**Linux.** The installer asks for your password to add what's missing. Log out and back in once if it tells you to. Works on any desktop
with systemd, best on GNOME with Wayland.

**Windows.** Open the file. If SmartScreen warns you, choose **More info → Run anyway**: yap isn't code-signed yet. Windows 10 also
needs WebView2, which most computers already have.

**macOS.** Unzip it, move yap to **Applications**, then right-click it and choose **Open**. Allow **Microphone**, **Accessibility** and
**Input Monitoring** when asked.

**With an AI agent.** Open this folder in Claude Code, Cursor or Codex and say *"set up yap for me"*. It follows [AGENTS.md](AGENTS.md).

Everything else, from offline mode to uninstalling: [docs/INSTALL.md](docs/INSTALL.md)

</details>

<details>
<summary><b>Your privacy</b></summary>
<br>

With Groq, your voice goes to [Groq](https://groq.com/privacy-policy/) to become text, and the text goes there once more to be tidied up. It's sent
while you talk, so part of a dictation you cancel with `Esc` may already be there. With Groq off (Linux), nothing you say leaves your
computer.

No analytics, no telemetry, and your words are never written to a log. Your history and your key are files on your computer that only
you can read. Every few hours yap asks GitHub for a newer version, and checks it before using it. More in [SECURITY.md](SECURITY.md).

</details>

<details>
<summary><b>Questions</b></summary>
<br>

**Is it really free?** Yes. Groq's [free plan](https://console.groq.com/docs/rate-limits) allows 100 requests a day for each model. yap uses two for
your voice, so that's about 200 dictations a day, and Tidy up can fix 100 of them.

**Which languages?** Whisper knows about 100, and you can mix them. The offline model writes English.

**Does it work offline?** On Linux, yes: switch on **Work without internet** (500 MB, once). The text is then typed as it was heard, because Tidy up
needs Groq. Windows and macOS need Groq too.

**Can I switch tabs while I talk?** On GNOME, yes: switch on **Return to where you started**, and the text goes back to that field.

**Can I clean up only some dictations?** Yes. Switch on **Tidy up with Alt**: `Ctrl + Shift` types what you said, `Ctrl + Shift + Alt` tidies it up.

**Can it learn names?** Yes. Add them under **Names**, with what yap often hears instead. Tidy up then spells them your way.

</details>

<br>

<p align="center">
  <a href="docs/INSTALL.md">Guide</a> &nbsp;·&nbsp;
  <a href="docs/ARCHITECTURE.md">Architecture</a> &nbsp;·&nbsp;
  <a href="CHANGELOG.md">What's new</a> &nbsp;·&nbsp;
  <a href="CONTRIBUTING.md">Contribute</a> &nbsp;·&nbsp;
  <a href="https://github.com/adityapokuri229/yap/issues">Report a problem</a>
</p>

<p align="center">
  <sub>
    Made possible by <a href="https://github.com/openai/whisper">Whisper</a>, <a href="https://groq.com">Groq</a>,
    <a href="https://huggingface.co/nvidia/parakeet-unified-en-0.6b">Parakeet Unified</a> (<a href="https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/">NVIDIA Open Model License</a>),
    <a href="https://github.com/snakers4/silero-vad">Silero VAD</a>, <a href="https://github.com/anomalyco/hex">Hex</a>,
    <a href="https://github.com/handy-computer/transcribe.cpp">transcribe.cpp</a>,
    <a href="https://github.com/rsms/inter">Inter</a> and <a href="https://github.com/lucide-icons/lucide">Lucide</a>.
    yap is <a href="LICENSE">MIT licensed</a>.
  </sub>
</p>
