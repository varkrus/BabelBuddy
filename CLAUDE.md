# CLAUDE.md: notes for working on BabelBuddy

BabelBuddy is a free, offline voice translator for PC games and voice chat (Windows).
- **They talk:** it listens to the PC's speaker output and shows subtitles in the user's language (pop-out window, Live tab or overlay).
- **You talk:** it transcribes the user's mic, translates it, and speaks it in another language into VB-Cable, which the game or Discord uses as its microphone.

Everything runs locally. The owner is not a programmer, so explain things in plain language and keep changes safe.

## Files
| File | What it is |
|---|---|
| `babelbuddy.py` | The whole app (~3,100 lines, Python 3.11 + Tkinter) |
| `requirements.txt` | Base libraries (installed by `setup.bat` or the installer build) |
| `setup.bat`, `run.bat`, `setup_myvoice.bat`, `Create Shortcuts.bat`, `make_shortcuts.ps1`, `Uninstall.bat` | The "run from the folder" version |
| `installer/babelbuddy.iss` | Inno Setup installer (per-user, no admin; asks on uninstall whether to remove data and models) |
| `.github/workflows/build-installer.yml` | Builds `BabelBuddy-Setup-<version>.exe` on GitHub's Windows machines when a Release is published (or by hand from the Actions tab) |
| `tests/test_logic.py` | Logic tests that run without audio hardware: `python tests/test_logic.py` |
| `README.md` (user guide), `MAINTAINING.md` (releases, code signing), `THIRD_PARTY_NOTICES.md`, `LICENSE` (MIT) | Docs |

## How `babelbuddy.py` is organised (top to bottom)
1. **Paths and migration:** `DATA_DIR` = `%APPDATA%\BabelBuddy` (settings, voice sample, log). `MODELS_DIR` = `%LOCALAPPDATA%\BabelBuddy\models`, where *all* downloaded models go: `HF_HOME`, `TTS_HOME` and `XDG_*` point there, so uninstalling or "Free up space" leaves nothing behind. `_migrate_old_files()` moves downloads from older versions' locations.
2. **Constants:** `LANGS` / `ALL_LANGS` (English + 17 languages), `TARGETS`, `FLAGS`, `PIPER_VOICES`, `XTTS_LANGS`, `AI_VOICES`, `LOOKALIKES`, `DEFAULTS`.
3. **Helpers:** settings load and validation (`load_settings` sanitises every value), audio devices, app muting via pycaw (`set_app_muted`, which looks across all playback devices), and hotkeys (`GlobalHotkey` uses Windows `RegisterHotKey`, not a keyboard hook, on purpose for anti-cheat safety).
4. **`Segmenter`:** cuts audio into sentences with an adaptive loudness gate.
5. **`LanguagePicker`:** smarter language detection: look-alike folding, "Expect" filter, recent-speaker context, accent handling, and the Auto reply language.
6. **Models:** `Ears` (faster-whisper; falls back from GPU to CPU), `Translator` (Argos; non-English pairs go through English via `Engine.translate_any`), `PiperMouth` (fast voices), `XttsMouth` + `XttsVoice` (AI voices / voice clone, an optional add-on).
7. **`Player`, `Engine`:** background threads for both directions. Each session reports `("status", (state, engine))`, and the UI ignores messages from older sessions.
8. **UI:** `Theme` (warm dark palette; the accent comes from a hue the user picks), custom widgets (`FlatButton`, `Switch`, `Slider`, `ChipPicker`, `HueSlider`, `Segmented`), `SubtitleView` / `SubtitleWindow`, and `App` (Setup and Live tabs, steps 1–3, Advanced, Storage).
9. **`main()`:** a single-instance guard (Windows mutex), then `App().run()`.

Worker threads never touch Tk directly: they put `(kind, payload)` on `App.uiq`, and `App._pump` / `App._handle` apply it on the Tk thread. `_pump` must never stop rescheduling itself.

## Rules for this project
- **Privacy (the repo is meant to go public):** never add personal details. That means no names, usernames, device names, file paths, emails, specific games or communities, or the owner's own setup. `.gitignore` blocks `my_voice.wav`, `settings.json`, `babelbuddy.log`, `.venv/`, `voices/`, `build/` and `dist/`; keep it that way. (`es_MX-claude-high` is just a public Piper voice's name.)
- **Anti-cheat friendly:** never read, inject into or draw inside game processes, and avoid system-wide keyboard hooks. Push-to-talk via `pynput` stays optional and off by default.
- **Plain, friendly wording** in the UI and docs. No jargon. Say what the user should do.
- **Keep the default look:** the default accent is hue 15 (`#d97757`). Light accents switch the button text to dark automatically.
- **Don't install packages into a running BabelBuddy:** the voice add-on install closes the app first (`ADDON_INSTALLER`), because Windows can't replace files that are in use.
- **After changing code:** run `python -m py_compile babelbuddy.py` and `python tests/test_logic.py`, then actually start the app and use the changed feature.

## Testing status
Tested so far: logic (30 tests), full UI click-through in a virtual display, storage and migration, keybind recorder, and the colour picker.
**Not yet tested on real Windows** (these were built without a Windows machine, so check them first):
- A real end-to-end session: game audio → subtitles, mic → VB-Cable, with the switch key.
- The first GitHub Actions build and the installed app (the installer's uninstall prompt, its `MinVersion`, and the add-on install-and-reopen flow).
- Piper's new Japanese and Korean voices (they may need extra phonemizer support), and the AI voices preview.
- Overlay mode with `WS_EX_NOACTIVATE` (it should never take focus from a game).
- Version pins that may need updating over time: `transformers>=4.43,<5` (XTTS breaks on 5.x), torch from the `cu124` index.

## Releasing
Publish a GitHub Release tagged `vX.Y.Z`. The workflow stamps the version, builds the installer and attaches it. Details are in `MAINTAINING.md`.
