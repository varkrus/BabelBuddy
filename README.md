# BabelBuddy

**Free, offline voice translation for PC games and voice chat.**

- **Not just for English speakers:** pick the language you speak. Subtitles come out in it, and you talk in it.
- **They talk:** almost any language (about 99). You read **subtitles in your language** in their own window, which you can put on a second monitor, or have them read out loud in English.
- **You talk:** in your language. They hear you in **English or 17 other major languages**: Spanish, Portuguese, French, German, Italian, Russian, Ukrainian, Polish, Turkish, Dutch, Arabic, Hindi, Mandarin, Japanese, Korean, Indonesian or Vietnamese. You get a fast voice, **10 natural AI voices** to choose from (like picking Siri's voice), or a **clone of your own voice**.
- **One hotkey** (Ctrl+Alt+T) switches between your normal voice and your translated voice.

Everything runs on your own PC. There are no accounts, no credits and no time limits. After the first run it works without internet. It installs like any other Windows app.

---

## Contents
1. [What you need](#what-you-need)
2. [Install](#install)
3. [Connect it to your game or Discord](#connect-it-to-your-game-or-discord)
4. [First launch](#first-launch)
5. [Using it](#using-it)
6. [AI voices and your own voice](#ai-voices-and-your-own-voice)
7. [Using a voice-effects app](#using-a-voice-effects-app)
8. [Picking the right accuracy](#picking-the-right-accuracy)
9. [Privacy and anti-cheat](#privacy-and-anti-cheat)
10. [Troubleshooting](#troubleshooting)
11. [Uninstall](#uninstall)
12. [Is it safe? Why does Windows warn me?](#is-it-safe-why-does-windows-warn-me)
13. [Licenses](#licenses)

---

## What you need

### System requirements

| | Minimum | Recommended |
|---|---|---|
| **Windows** | Windows 10 (64-bit) | Windows 11 |
| **Processor** | 4 cores | 6+ cores |
| **Memory (RAM)** | 8 GB | 16 GB (you're also running a game) |
| **Free disk space** | 3 GB | 5 GB, plus about 7 GB for the voice add-on |
| **Graphics card** | Not needed | NVIDIA, 6 GB+ video memory (for *AI voices*, *My voice* and *Medium* accuracy) |
| **Internet** | Only for installing and the first start | |
| **Audio** | Headphones and a microphone | |

Optional: [VB-Cable](https://vb-audio.com/Cable/) (free) so others can hear your translated voice, and a second monitor for the subtitles window.

### How much space it uses

| What | Size | Where |
|---|---|---|
| The program | about 2 GB | `%LOCALAPPDATA%\Programs\BabelBuddy` |
| Speech recognition model | 75 MB (Tiny) to 1.5 GB (Medium); *Small* is about 0.5 GB | `%LOCALAPPDATA%\BabelBuddy\models` |
| Each language you use | about 150 MB (translation pack + voice) | `%LOCALAPPDATA%\BabelBuddy\models` |
| Voice add-on (optional) | about 7 GB | inside the program folder + models folder |
| Your settings, voice sample, log | under 5 MB | `%APPDATA%\BabelBuddy` |

A typical setup (Small accuracy, two languages, no voice add-on) uses **about 3 GB**. *Advanced settings → Storage* in the app shows the exact amount, and *Free up space* deletes the downloaded models (they download again when needed).

These numbers are estimates and vary with the languages and options you pick.

---

## Install

### 1. Install VB-Cable
Download it from [vb-audio.com/Cable](https://vb-audio.com/Cable/), unzip it, right-click `VBCABLE_Setup_x64.exe`, choose **Run as administrator**, then click *Install Driver*. **Restart your PC.**
*(Only needed if you want others to hear your translated voice. Subtitles work without it.)*

### 2. Install BabelBuddy
1. On this page, open **Releases** (right side) and download **`BabelBuddy-Setup-X.Y.Z.exe`**.
2. Double-click it. It installs just for your Windows account, so no admin password is needed.
3. If Windows shows **"Windows protected your PC"**, click **More info → Run anyway**. That screen appears for any app that isn't code-signed yet ([why?](#is-it-safe-why-does-windows-warn-me)).
4. Follow the wizard. Tick *Create a desktop shortcut* if you want one.

BabelBuddy is now in your **Start menu**. You can pin it to the taskbar from there (right-click → *Pin to taskbar*).

### 3. *(Optional)* Add "My voice"
For AI voices or a clone of your own voice, open BabelBuddy, pick **AI voices** or **My voice** in step ②, and click **Install add-on**. BabelBuddy closes, installs the add-on (about 3–4 GB) in its own window, and opens again by itself when it's done.

### Updating
Download the newest `BabelBuddy-Setup` from Releases and run it. It updates in place. Your settings and voice sample are kept. If you use AI voices or My voice, click **Install add-on** once more after updating. It's much faster the second time, because the big files are reused from the earlier download.

## Connect it to your game or Discord

BabelBuddy sends your translated voice into VB-Cable. Your game or Discord then uses VB-Cable as its microphone.

| Where | Setting | Set it to |
|---|---|---|
| Your game → Audio / Voice | Microphone / input device | **CABLE Output (VB-Audio Virtual Cable)** |
| Your game → Audio / Voice | Voice mode | Open mic / voice activation |
| Discord → User Settings → Voice & Video | Input Device | **CABLE Output (VB-Audio Virtual Cable)** |
| Discord → Voice & Video | Noise Suppression | **Off** (it can chop up computer voices) |

**VB-Cable names vary between versions.** The *input* end (where BabelBuddy sends audio) may be called **"CABLE Input"** or **"Speakers (VB-Audio Virtual Cable)"**. The *output* end (what your game uses as its mic) is always **"CABLE Output"**. Avoid **"CABLE In 16 Ch"**, unless your voice-effects app already uses it ([see below](#using-a-voice-effects-app)).

---

## First launch

Open **BabelBuddy** from the Start menu. It has two tabs: **Setup** (where you set things up once) and **Live** (what you look at while playing).

At the top of **Setup**, set **I speak** to your language (English by default). Subtitles come out in that language, and you talk in it. Then go through three steps, top to bottom:

**① Hear them**: subtitles in your language for every other language
| Setting | Choose |
|---|---|
| Listen to | The speakers/headset you hear your game on (or *Windows default*) |
| Expect | Optional: click the languages you usually hear (e.g. Spanish + Portuguese). Detection becomes much more accurate. Leave all unpicked to detect any language |
| Subtitles | **Pop-out** (its own window, great for a second monitor), **Live tab** (inside the main window), Overlay, or Off |
| Your language | Optional: also write out speech in your own language (e.g. your English-speaking friends) |
| Read aloud | Optional: also say the subtitles out loud in English |

**② Talk to them**: your English, spoken in another language
| Setting | Choose |
|---|---|
| Your mic | Your **actual microphone**. ⚠️ Never CABLE Output |
| Send voice to | **CABLE Input** / **Speakers (VB-Audio Virtual Cable)** |
| Speak in | *Auto* (matches the language you've mostly been hearing), English, or any of the 17 languages |
| Voice | **Fast voice** (works on any PC), **AI voices** (pick one of 10 natural voices, then *Preview*), or **My voice** ([see below](#ai-voices-and-your-own-voice)) |
| Volume | Start around 60% |

Each step has an on/off switch in its corner. Turn one off and it folds away.

**③ Go**: press **Start**. The first time, it downloads the speech models (about 1 GB), which takes a few minutes. BabelBuddy switches to the **Live** tab, and the status in the top-right corner changes to **Running**.

**The Live tab** has everything you need while playing: the subtitles, Start/Stop, and the switch between your normal and translated voice, plus a status line showing what BabelBuddy is doing. **Pop out** moves the subtitles into their own window.

**Switch key** (under the Start button): the key that flips your voice, Ctrl+Alt+T by default. Click **Change** and press the keys you want, like in a game's keybind menu. Hold Ctrl and/or Alt and press a key, or use an F-key on its own. **Clear** removes it, and you can use the on-screen switch instead.

**+ Advanced settings** (folded away; most people never need them): **accent color** (drag the rainbow slider and the whole app recolors live), muting your voice-effects app, push-to-talk, previewing your own translated voice, accuracy, and CPU/GPU.
**+ Activity** shows what BabelBuddy is doing, which is handy when something goes wrong.

## Using it

### Subtitles (they talk → you read)
Subtitles run the whole time. Each line is tagged with the speaker's language, like `[ES]` Spanish, `[PT]` Portuguese, `[FR]` French, `[RU]` Russian, `[ZH]` Chinese, `[JA]` Japanese or `[KO]` Korean, and each language has its own color.

**Speech in your own language is skipped,** since there's nothing to translate. To see it anyway, turn on **Your language → Also show … speech** in step ①. If you set *I speak* to another language, English speech gets translated into it like any other language. To test it, play a Spanish YouTube video, and lines should appear within a few seconds.

**How BabelBuddy picks the language:**
- **Expect** (step ①) is the biggest accuracy boost. If you pick the languages you usually hear, it only chooses among those and English.
- It **learns who's talking.** Short phrases ("sí", "vamos") are where detection usually fails, so those lean on the languages it heard clearly in the last few minutes.
- **Look-alike languages are merged:** Galician → Spanish/Portuguese, Catalan → Spanish, Cantonese → Chinese, Belarusian → Russian, Urdu → Hindi, Malay → Indonesian.
- **Accented English isn't subtitled.** If it isn't sure the speaker isn't English, it stays quiet.

### Your translated voice (you talk → they hear)
BabelBuddy always starts in **normal voice**, so nothing is translated.

- Press your **switch key** (Ctrl+Alt+T unless you changed it), or flip the switch in step ③ (or click the button in the Subtitles window), to switch to **translated voice**. The panel lights up in your accent color and says *Translating to …*.
- Speak in short, clear sentences and pause briefly at the end. Translation starts once you stop talking.
- Press **Ctrl+Alt+T** again to go back to your normal voice.
- To check how you sound, turn on **Advanced settings → Preview**.

| Speak in | Fast voice | AI voices & My voice |
|---|---|---|
| Spanish, Portuguese, French, German, Italian, Russian, Polish, Turkish, Dutch, Arabic, Hindi, Mandarin, Japanese, Korean | ✅ | ✅ |
| Ukrainian, Indonesian, Vietnamese | ✅ | Uses the fast voice |

**Auto** replies in the language you've *mostly* been hearing over the last few minutes, so one misheard line doesn't switch it.

Expect a delay of 1–3 seconds. Several people talking over loud game sounds lowers accuracy.

---

## AI voices and your own voice

Both need the one-time **voice add-on** (about 3–4 GB, best with an NVIDIA GPU). In step ②, pick **AI voices** or **My voice** and click **Install add-on**. BabelBuddy closes, installs it in its own window, and reopens by itself. The first time, BabelBuddy asks you to accept the voice model's license (non-commercial use only).

### AI voices
Pick one of 10 voices (Ana, Claribel, Daisy, Gracie, Sofia, Andrew, Craig, Damien, Royston, Viktor) and click **Preview** to hear it. The same voice speaks every language, so your friends always hear the same "you".

### Your own voice

1. Set **Voice** to **My voice** (after installing the add-on).
   You can read the text in your own language if you prefer.
2. Click **Record my voice**, and read the text out loud for 20 seconds:
   - in a quiet room,
   - at a **relaxed, normal pace**, because rushing makes the clone sound choppy,
   - the way you'd talk to friends, not in a flat reading voice.
3. Press **Start**. The first time, it downloads the voice model (about 2 GB).

It sounds best with an NVIDIA GPU. Without one it still works, but each sentence takes several seconds. If you ever sound robotic, record your sample again, more slowly.

---

## Using a voice-effects app

If you already use a voice-effects app that sends your mic into VB-Cable (for example Voicemeeter):

1. Leave that app's setup alone. Your game's or Discord's mic stays **CABLE Output**.
2. In BabelBuddy, set **Send voice to** to **the same VB-Cable entry your effects app outputs to**. Some setups only allow one VB-Cable entry to be used at a time.
3. Open **Advanced settings** and type the app's name in **Mute app**, as it appears in the Windows Volume Mixer.

Now **Ctrl+Alt+T** mutes your effects voice while you're translating, so people don't hear your English and the translation at the same time. It unmutes it again when you switch back, press Stop or close BabelBuddy.

---

## Picking the right accuracy

Set these under **Advanced settings**:

| Your PC | Accuracy | Run on |
|---|---|---|
| Basic laptop, no gaming GPU | `Base` | `Auto` |
| Normal gaming PC | `Small` | `Auto` |
| Strong CPU (8+ cores), want the best accuracy | `Medium` | `CPU` |

Subtitles slow? Go one size smaller. Often wrong? Go one size bigger.

### While gaming

Your game, your recording app and BabelBuddy all share your graphics card's memory (VRAM). If it fills up, games drop to very low FPS.

- **Start with `Small` and `Auto`.** It's accurate enough for voice chat and light on your PC.
- **Graphics card with 8 GB or less?** Avoid `Medium` on the GPU while playing. Use `Medium` on `CPU` instead if you want the extra accuracy.
- **AI voices / My voice** use another 2–3 GB of graphics memory. If your game stutters with them, set **Run on** to `CPU` so speech recognition leaves the graphics card alone.
- **Check it:** Task Manager → Performance → GPU → *Dedicated GPU memory*. Keep it below the maximum while you play.

BabelBuddy runs at low priority, so Windows always gives your game the CPU first.

---

## Privacy and anti-cheat

**Privacy**
- All speech recognition, translation and voice generation happens **on your PC**. Nothing you say or hear is sent anywhere.
- The internet is only used to download the software and AI models.
- Your voice sample (`my_voice.wav`), settings and log are stored in **`%APPDATA%\BabelBuddy`**. They stay on your PC. **Don't share `my_voice.wav`**: anyone who has it could clone your voice.

**Anti-cheat**
- BabelBuddy never opens, reads, injects into or draws inside any game. It only records your speaker output through the standard Windows audio feature, the same way OBS and Discord do.
- Subtitles appear in a normal window that isn't hooked into the game.
- BabelBuddy runs on its own private copy of the official Python, signed by the Python Software Foundation. It installs no drivers. VB-Cable is a separate, signed audio driver.
- The toggle hotkey uses Windows' official shortcut feature (`RegisterHotKey`), which only reacts to that one combo. Push-to-talk is off by default because it would need a system-wide keyboard hook. It's an optional add-on (`pip install pynput`).
- **Nobody can guarantee what an anti-cheat will do.** If you're unsure, email your game's support and ask whether a speech-to-text translator that only records system audio and shows subtitles in a separate window is allowed. Getting a written "yes" is the safest route.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| "Windows protected your PC" when installing | Click **More info → Run anyway** ([why?](#is-it-safe-why-does-windows-warn-me)) |
| No subtitles | Remember that English is skipped. Set *Listen to* to the device you actually hear audio on, then Stop → Start |
| Subtitles window disappeared | In step ①, click *Pop-out* again (or use the **Live** tab) |
| Others can't hear the translation | Your game/Discord mic must be **CABLE Output**, and BabelBuddy must send to **CABLE Input** / **Speakers (VB-Audio Virtual Cable)**. Make sure the step ③ panel says *Translating* |
| `Error 0x8889000A` when playing audio | Another app has that VB-Cable entry locked. Send to the same entry your effects app uses, or in `mmsys.cpl` → Playback → the cable → Properties → Advanced, untick both *Exclusive Mode* boxes |
| Others hear English and the translation | Type your effects app's name in *Advanced settings → Mute app* |
| "…is already used by another app" under Switch key | Click **Change** in step ③ and press a different combo (e.g. Ctrl + Alt + Y or F9) |
| Voice add-on failed to install | The install window shows the error in red. Check your internet and free disk space (about 6 GB), then click **Install add-on** again |
| Your voice sounds robotic | Record the voice sample again more slowly. Turn off Discord's Noise Suppression. Lower the volume slider |
| Wrong language detected | Pick the languages you usually hear under *Expect* in step ① |
| It translates game sounds or music | Wear headphones and turn game effects volume down |
| Everything is slow | Lower *Advanced settings → Accuracy* one size |

Still stuck? Open an **Issue** on this page and attach `babelbuddy.log`. To find it, press **Windows key + R**, type `%APPDATA%\BabelBuddy` and press Enter. ⚠️ Never attach `my_voice.wav`.

---

## Uninstall

**Installed with BabelBuddy-Setup** (the normal way):
1. Open **Windows Settings → Apps → Installed apps → BabelBuddy → Uninstall**, or click **Uninstall…** in BabelBuddy under *Advanced settings → Storage*.
2. The uninstaller asks: **"Also remove your settings, voice sample and downloaded AI models?"**
   - **Yes:** everything BabelBuddy put on your PC is removed.
   - **No:** your settings and models are kept for a future reinstall.

**Running from the folder** (the source version): close BabelBuddy, double-click **`Uninstall.bat`** in its folder (it removes the shortcuts and asks about your settings and models), then delete the folder.

**Optional extras** to remove yourself, if you want:
- **VB-Cable:** uninstall it from Windows Settings → Apps.
- **Python's download cache:** delete `%LOCALAPPDATA%\pip\cache`. This is only used for faster reinstalls, and other Python programs use it too.

---

## Is it safe? Why does Windows warn me?

Windows shows "Windows protected your PC" for any program that isn't **code-signed**, a paid certificate that identifies the publisher. BabelBuddy is a free hobby project, so it isn't signed yet. That's normal for small open-source apps.

What you can check yourself:
- The **source code is all here**. The installer is built from it automatically by GitHub (see the *Actions* tab), not on someone's PC.
- BabelBuddy runs on the official Python from python.org, which is signed by the Python Software Foundation.
- It needs no admin rights, installs no drivers, and doesn't run in the background or at startup.

---

## Run from source (advanced)

You can also run BabelBuddy without the installer: install Python 3.11, download the source code, run `setup.bat`, then `run.bat`. `Create Shortcuts.bat` adds Desktop and Start menu shortcuts, the optional `setup_myvoice.bat` installs the voice add-on, and `Uninstall.bat` removes everything again.

---

## Licenses

BabelBuddy's code is [MIT-licensed](LICENSE). It downloads third-party software and AI models under their own licenses. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The XTTS-v2 model used for "My voice" is licensed for **non-commercial use only**.

*Use BabelBuddy respectfully: don't impersonate other people's voices, and follow the rules of the games and communities you play in.*
