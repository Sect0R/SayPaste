# SayPaste

[![License: GPL v3](https://img.shields.io/badge/License-GPL%20v3-blue)](LICENSE) [![Platform: Linux X11](https://img.shields.io/badge/platform-Linux%20%7C%20X11-blue)](#) [![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue)](#) [![Offline](https://img.shields.io/badge/offline-no%20daemon%20%7C%20no%20cloud-green)](#)

English | [Русский](README.RU.md)

**Say it - it's pasted.** One-shot offline dictation for Linux: press a key, speak,
the text is pasted into the focused input field.

`SayPaste` is a small dictation utility built around two models: [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
(Whisper, int8) for transcription and [Silero VAD](https://github.com/snakers4/silero-vad)
for speech detection. There is no "stop" hotkey and no daemon - the voice activity
detector ends the phrase for you, the process starts on keypress and exits after
pasting. Punctuation, capitalization and code-switching (Russian with English tech
terms, and vice versa) work out of the box.

Tested on Ubuntu 22.04, GNOME, X11, Russian and English speech.

![Configurator](docs/screenshot-en.png)

## Contents

- [How it works](#how-it-works)
- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Usage](#usage)
- [Configuration](#configuration)
- [Tuning](#tuning)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)
- [Comparison with alternatives](#comparison-with-alternatives)
- [Contributing](#contributing)
- [Acknowledgements](#acknowledgements)
- [License](#license)

## How it works

1. Press the hotkey (ScrollLock by default). A short beep means the microphone
   is already recording; the Whisper model loads in the background while you speak,
   so words said before the beep are not lost.
2. Speak. Silero VAD detects speech by probability (0..1), not by volume - no
   calibration for your microphone is needed and keyboard clicks or room noise do
   not trigger recording.
3. A 1.5 s pause ends the phrase. The audio is transcribed and the text is pasted
   into the focused field via Ctrl+V (the clipboard gets overwritten).
4. If no speech is detected for 10 seconds, the process exits silently.
   Errors show desktop notifications; a second keypress while a run is active is
   ignored (lock file).

## Features

- **Single key, no stop key** - the VAD ends the phrase automatically.
- **Punctuation, capitalization, mixed languages** from Whisper:
  `create a migration for the users table and set up nginx and php-fpm` works in
  either language mix.
- **Fast cold start** (~1 s with a cached model), no resident daemon, no tray,
  no telemetry. Everything runs and exits on one keypress.
- **GUI configurator** (`configure.py`, tkinter): microphone picker with a 5-second
  live level test (min/max shown as numbers), model, language, end-of-phrase pause,
  silence level, start sound with preview, word replacements. Interface translated
  via `lib/i18n.json` - add a block with your language and it appears in the selector.
- **Post-recognition replacements** - fix systematic model errors with an exact
  dictionary (`logik -> logi` kind of thing) instead of prompt tricks.
- **Config backups** on every change (`backups/config_YYYY-MM-DD_HH-MM-SS.json`),
  one-line rollback.
- **Logs** with VAD probabilities per run; the recognized text is logged only when
  explicitly enabled.

## Requirements

- Linux with an X11 session. On Wayland the paste step does not work (see
  [Known limitations](#known-limitations)).
- GNOME for automated hotkey setup; on other desktops bind the hotkey manually
  (see [Installation](#installation)).
- Python 3.8+.
- System packages: `python3-tk xclip xdotool libportaudio2`.
- ~500 MB disk for the Whisper `small` model - downloaded once on the first run
  (internet required once, then fully offline).
- A modern x86 CPU (AVX) and ~1 GB free RAM during transcription.

## Installation

```bash
git clone <repository-url> saypaste
cd saypaste
python3 install.py         # GUI installer; the system asks for the sudo password
                           # in a polkit dialog during the apt step
./install.sh               # or the terminal way; hotkey: ScrollLock by default
./install.sh F9            # or any other key
```

`install.py` (GUI): apt packages, python packages, execution rights and the
GNOME hotkey (chosen in the window) in three steps with a log. `install.sh`
(CLI) does the same from a terminal.

Run either installer as your regular user: root rights are needed only for
the apt step - the GUI asks via the system password dialog, install.sh calls
sudo itself. Do not run the whole installer as root: it would install Python
packages into `/root` and set the hotkey for the root user.

`install.sh`:

- installs the apt packages;
- installs Python packages with `pip --user`, and on Ubuntu 24.04+ (PEP 668
  blocks user installs) creates a `.venv` inside the folder automatically -
  `run.sh` finds it either way;
- binds the hotkey in GNOME (into the first free `customN` slot, your existing
  shortcuts are untouched) and warns on a Wayland session.

Manual installation:

```bash
sudo apt install python3-tk xclip xdotool libportaudio2
python3 -m pip install --user faster-whisper sounddevice onnxruntime
chmod +x run.sh saypaste.py configure.py
```

Then bind the hotkey yourself: Settings -> Keyboard -> Keyboard Shortcuts ->
Custom Shortcuts, command `/path/to/saypaste/run.sh`. On other desktops
(KDE, XFCE...) use the respective hotkey settings with the same command.

## Structure

```text
saypaste.py            the dictation script (run.sh runs it)
run.sh                hotkey wrapper: log + python from .venv or system
configure.py          settings GUI
install.py            GUI installer
install.sh            CLI installer
lib/hotkey_gnome.py   GNOME hotkey management (gsettings)
lib/i18n.json         interface translations (ru/en, extendable)
config.example.json   config.json template
docs/                 screenshots
```

## Usage

- Press the hotkey, wait for the beep, speak, pause. The text appears in the
  focused input.
- The hotkey can be changed at any time in the configurator (Hotkey field,
  GTK format like `Scroll_Lock`, `F9`, `<Ctrl><Alt>v`); the system binding is
  updated only when the value actually changes.
- `python3 configure.py` - all settings. Use "Test" to check the microphone:
  the live bar shows the current level, red stripe marks the peak, and the
  min/max numbers tell you where to put the silence level.
- `saypaste.log` (next to the scripts) shows what happened in each run:
  timestamps, VAD probabilities, errors.
- Config rollback:
  `cp backups/config_YYYY-MM-DD_HH-MM-SS.json config.json`
- The first run downloads the model and can take a few minutes; later runs
  start in about a second.

## Configuration

All settings live in `config.json` (created by the configurator; see
`config.example.json` for the shape):

| Key | Default | Description |
| --- | --- | --- |
| `device` | `null` | microphone name as shown in the configurator; `null` = system default |
| `model` | `small` | `base` = faster, `small` = balanced, `medium` = accurate but slow on CPU |
| `language` | `ru` | recognition language, any Whisper language code or `auto` |
| `silence_duration` | `1.5` | pause in seconds that ends the phrase |
| `min_level` | `0.0` | RMS silence level: quieter audio is silence; `0` = VAD only |
| `sound` | `.../bell.oga` | start sound file; empty string = silent |
| `log_text` | `false` | write recognized text to `saypaste.log` |
| `replacements` | `{}` | post-recognition replacements, e.g. `{"logik": "logi"}` |
| `ui_language` | `ru` | configurator language (`ru`, `en`, any key from `lib/i18n.json`) |
| `hotkey` | `null` | current hotkey; managed by the installer and the configurator |

## Tuning

- **Silence level.** Press "Test" in the configurator and look at the numbers:
  min is your room's noise floor, max is your voice. Put the silence level
  between them (0.005-0.01 is typical). Do not set it high to "fix" errors -
  the VAD already rejects non-speech.
- **End-of-phrase pause.** Speak with mid-phrase pauses - raise to 2-2.5 s.
  Short commands - 1.0-1.5 s is enough.
- **Tech terms.** Latin words like `migration` or `nginx` are hinted via
  `INITIAL_PROMPT` in `saypaste.py`; add your own there, or fix persistent
  errors with `replacements` in the configurator.
- **VAD thresholds.** `VAD_START_PROB = 0.5` (speech start, 2 windows in a row)
  and `VAD_END_PROB = 0.35` (hysteresis for the end) in `saypaste.py`.
- **Interface languages.** Add a block to `lib/i18n.json` with the same keys -
  a new language appears in the selector; missing keys fall back to English.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| No beep | system sounds muted, or the file in `sound` does not exist |
| Text not pasted | Wayland session (see limitations), `xdotool`/`xclip` missing, or focus left the target field while transcribing |
| "No speech detected" after 10 s | wrong or quiet microphone - run "Test" in the configurator |
| Recognized text is garbage | raise `min_level` a bit, check `language`, make sure the mic level is not clipping |
| First run takes minutes | the model (~500 MB) is downloading; later runs are ~1 s |
| Want to see what was recognized | enable `log_text` and read `saypaste.log` |

## Known limitations

- **X11 only** for the paste step (`xdotool`). On a Wayland session dictation
  records and transcribes, but nothing is inserted. Options: use an X11 session
  or a desktop-independent tool like `ydotool` (requires its daemon and uinput
  permissions; not supported out of the box).
- The **clipboard is overwritten** with the recognized text.
- The default `INITIAL_PROMPT` is biased towards Russian with Latin tech terms.
- No undo of the last paste.

## Comparison with alternatives

| | SayPaste | [nerd-dictation](https://github.com/ideasman42/nerd-dictation) | Speech Note |
| --- | --- | --- | --- |
| Engine | Whisper (faster-whisper) | VOSK | several, incl. VOSK |
| Punctuation, capitalization | yes, out of the box | no (config hacks) | engine-dependent |
| End of phrase | automatic (Silero VAD) | second hotkey or timeout | GUI |
| Process model | one-shot per keypress | long-running process | GUI app |
| Config | JSON + tkinter GUI | Python config script | GUI |

## Contributing

Issues and pull requests are welcome. Good first contributions:

- new `lib/i18n.json` languages (no code needed);
- replacement dictionaries for common tech-term errors (per language);
- bug reports with a `saypaste.log` fragment.

## Acknowledgements

- [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) - transcription,
  and the bundled Silero VAD model.
- [snakers4/silero-vad](https://github.com/snakers4/silero-vad) - voice activity detection.
- [ideasman42/nerd-dictation](https://github.com/ideasman42/nerd-dictation) - inspiration
  and a source of good ideas (early microphone open, config backups mindset).

## License

[GPL-3.0-or-later](LICENSE). Use, study, modify and sell are all allowed.
The copyleft condition: if you distribute the software or a derivative
work, you must do it under GPL-3.0 or later, with the source code.
Personal and internal use carries no obligations.
