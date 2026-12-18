# Third-party software and models

BabelBuddy's own code is MIT-licensed (see `LICENSE`). It does **not** ship any
third-party code or AI models: `setup.bat` and the first run download them from
their official sources onto each user's PC, under their own licenses.
Please check each project for its current terms.

| Component | What it does | License |
|---|---|---|
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) + OpenAI Whisper models | Speech recognition, translation to English | MIT |
| [Argos Translate](https://github.com/argosopentech/argos-translate) | Offline English → other languages | MIT (language packs have their own licenses) |
| [Piper](https://github.com/OHF-Voice/piper1-gpl) (`piper-tts`) | Fast text-to-speech | GPL-3.0 (each voice has its own license, see its model card) |
| [Coqui TTS](https://github.com/idiap/coqui-ai-TTS) (`coqui-tts`) | "My voice" engine (optional) | MPL-2.0 |
| [XTTS-v2 model](https://huggingface.co/coqui/XTTS-v2) | "My voice" model (optional) | Coqui Public Model License: **non-commercial use only** |
| [soundcard](https://github.com/bastibe/SoundCard) | Audio capture and playback | BSD-3-Clause |
| [pycaw](https://github.com/AndreMiras/pycaw) | Muting another app's audio | MIT |
| [NumPy](https://numpy.org), [PyTorch](https://pytorch.org) | Math / GPU support | BSD-3-Clause |
| [VB-Cable](https://vb-audio.com/Cable/) | Virtual microphone (installed separately) | Donationware, by VB-Audio |

Because of the XTTS-v2 license, BabelBuddy must not be sold or used commercially
with "My voice" mode.
