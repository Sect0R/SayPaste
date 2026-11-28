#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# One-shot диктовка на Silero VAD (эксперимент, аналог dictate-fast.py).
# Отличие: речь детектирует нейронный VAD (вероятность 0..1), а не RMS-порог -
# не требует калибровки под микрофон, не триггерится на клики и шум.
# Модель silero_vad_v6.onnx берётся из пакета faster-whisper, новые зависимости не нужны.
import fcntl, json, os, subprocess, sys, time
import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel
from faster_whisper.utils import get_assets_path

# ---- Настройки: config.json рядом со скриптом (создаётся configure.py) ----
_CFG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
_cfg = {}
if os.path.exists(_CFG_PATH):
    try:
        with open(_CFG_PATH, encoding="utf-8") as _f:
            _cfg = json.load(_f)
    except (json.JSONDecodeError, OSError) as _e:
        print(f"конфиг не прочитан, работаю на дефолтах: {_e}", file=sys.stderr)

MODEL_SIZE = _cfg.get("model", "small")
LANGUAGE = _cfg.get("language", "ru")
if LANGUAGE == "auto":
    LANGUAGE = None
SILENCE_DURATION = float(_cfg.get("silence_duration", 1.5))   # сек ниже END_PROB -> конец фразы
SOUND_START = _cfg.get("sound", "/usr/share/sounds/freedesktop/stereo/bell.oga")
LOG_TEXT = bool(_cfg.get("log_text", False))                   # True — писать текст в saypaste.log
REPLACEMENTS = dict(_cfg.get("replacements", {}))             # {"логик": "логи"} — замены после распознавания
DEVICE_NAME = _cfg.get("device") or None                      # имя микрофона из configure.py
MIN_LEVEL = float(_cfg.get("min_level", 0.0))                 # RMS ниже этого = тишина (0 - выкл, только VAD)

SAMPLE_RATE = 16000
VAD_START_PROB = 0.5         # начало речи: 2 окна подряд выше порога
VAD_END_PROB = 0.35          # гистерезис конца (у Silero: threshold - 0.15)
WINDOW = 512                 # окно VAD: 512 сэмплов = 32 мс на 16 кГц
NO_SPEECH_TIMEOUT = 10       # сек без речи -> тихо выходим
MAX_RECORD_SEC = 60          # страховка от непрерывного шума

# Подсказка нужна только для латинских терминов: без неё small пишет "инжинкс" и
# "игрушу" вместо nginx/migration (тест 28.11). Держим коротко — длинный список
# навязывает свои слова. Добавлять только реально частые термины, по одному.
INITIAL_PROMPTS = {
    "ru": (
        "создай migration для таблицы users, "
        "настрой nginx и php-fpm, "
        "логи в папке .local"
    ),
    "en": (
        "create a migration for the users table, "
        "configure nginx and php-fpm, "
        "logs in the .local folder"
    ),
}
# auto: язык неизвестен, промпт на одном языке сбивает автоопределение
INITIAL_PROMPT = INITIAL_PROMPTS.get(LANGUAGE)

def notify(title, body=""):
    subprocess.run(["notify-send", "-t", "2500", "-a", "saypaste", title, body],
                   check=False, timeout=2)

def beep():
    # звуковой сигнал старта прослушивания (SOUND_START в настройках);
    # не блокируем — играет в фоне, пока грузится модель
    if os.path.exists(SOUND_START):
        subprocess.Popen(["paplay", SOUND_START],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# Повторное нажатие хоткея, пока жив прошлый запуск — молча выходим
_lock = open(f"{os.environ.get('XDG_RUNTIME_DIR', '/tmp')}/saypaste.lock", "w")
try:
    fcntl.flock(_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit(0)

def load_vad():
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = 1
    opts.enable_cpu_mem_arena = False
    opts.log_severity_level = 4
    path = os.path.join(get_assets_path(), "silero_vad_v6.onnx")
    return ort.InferenceSession(path, providers=["CPUExecutionProvider"],
                                sess_options=opts)

# Состояние VAD: LSTM h/c и контекст последних 64 сэмплов живут между окнами
vad_session = load_vad()
h = np.zeros((1, 1, 128), dtype="float32")
c = np.zeros((1, 1, 128), dtype="float32")
ctx = np.zeros(64, dtype="float32")

def vad_prob(pcm):
    global h, c, ctx
    x = np.concatenate([ctx, pcm]).reshape(1, 576)
    out, h, c = vad_session.run(None, {"input": x, "h": h, "c": c})
    ctx = x[0, -64:].copy()
    return float(out.ravel()[0])

audio_buffer = []
residual = np.zeros(0, dtype="float32")
last_speech = time.time()
is_speaking = False
speech_hits = 0
win_count = 0

def callback(indata, frames, t, status):
    global residual, last_speech, is_speaking, speech_hits, win_count
    if status:
        print(status, file=sys.stderr)
    audio_buffer.append(indata.copy())
    data = np.concatenate([residual, indata[:, 0]])
    n_win = len(data) // WINDOW
    for i in range(n_win):
        chunk = data[i * WINDOW:(i + 1) * WINDOW]
        prob = vad_prob(chunk)
        if MIN_LEVEL > 0.0 and float((chunk ** 2).mean() ** 0.5) < MIN_LEVEL:
            prob = 0.0  # ниже уровня тишины - тишина, даже если VAD колеблется
        win_count += 1
        if win_count % 10 == 0:
            print(f"\rprob={prob:.2f}  ", end="", flush=True)
        if not is_speaking:
            # дебаунс старта: 2 окна подряд (64 мс), одиночный щелчок не триггерит
            speech_hits = speech_hits + 1 if prob >= VAD_START_PROB else 0
            if speech_hits >= 2:
                last_speech = time.time()
                is_speaking = True
                print(f"\nречь: prob={prob:.2f}", flush=True)
        elif prob >= VAD_END_PROB:
            last_speech = time.time()
    residual = data[n_win * WINDOW:]

def resolve_input_device(name):
    # имя из конфига -> индекс sounddevice; микрофон отсоединили -> системный дефолт
    if not name:
        return None
    for i, d in enumerate(sd.query_devices()):
        if d["name"] == name and d["max_input_channels"] > 0:
            return i
    print(f"микрофон {name!r} из конфига не найден, беру системный дефолт", file=sys.stderr)
    return None

try:
    # VAD-сессия грузится ДО открытия микрофона — колбек зовёт её сразу
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                        device=resolve_input_device(DEVICE_NAME),
                        callback=callback, blocksize=WINDOW):
        # дзинь = микрофон уже пишет; модель грузится в фоне, пока ты говоришь
        beep()
        model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")
        start = time.time()

        while True:
            now = time.time()
            if is_speaking and now - last_speech > SILENCE_DURATION:
                break
            if now - start > MAX_RECORD_SEC:
                break
            if not is_speaking and now - start > NO_SPEECH_TIMEOUT:
                notify("🎙 Не услышал речь")
                sys.exit(0)
            time.sleep(0.05)

    audio = np.concatenate(audio_buffer, axis=0).flatten()
    duration_sec = len(audio) / SAMPLE_RATE
    print(f"\nчанк {duration_sec:.1f}с → распознаю...", flush=True)

    t0 = time.time()
    segments, info = model.transcribe(
        audio,
        language=LANGUAGE,
        beam_size=5,
        vad_filter=True,                # Silero вырезает из чанка тишину/шум — убирает галлюцинации ". . ." и цифр
        condition_on_previous_text=False,
        initial_prompt=INITIAL_PROMPT,
        temperature=0.0,                # детерминированно
    )
    text = " ".join(s.text.strip() for s in segments).strip()
    elapsed = time.time() - t0

    if text:
        for wrong, right in REPLACEMENTS.items():
            text = text.replace(wrong, right)
        text = text.replace("\n", " ")  # \n в поле ввода = нажатый Enter, не даём
        if LOG_TEXT:
            print(f"🎙 [{info.language}] ({elapsed:.1f}s) {text}", flush=True)
        # буфер + вставка в сфокусированное поле
        try:
            subprocess.run(["xclip", "-selection", "clipboard"],
                           input=text.encode(), check=False, timeout=2)
            time.sleep(0.15)  # selection должен дойти до X сервера до Ctrl+V
            subprocess.run(["xdotool", "key", "--clearmodifiers", "ctrl+v"],
                           check=False)
        except (FileNotFoundError, subprocess.TimeoutExpired) as e:
            # без xclip вставка воткнула бы СТАРЫЙ буфер — не даём
            print(f"вставка не удалась: {e}", file=sys.stderr, flush=True)
            notify("🎙 Не вставлено", str(e))
    else:
        print(f"⚠️ пусто ({elapsed:.1f}s)", flush=True)
        notify("🎙 Пусто")
except KeyboardInterrupt:
    sys.exit(1)
except Exception as e:
    print(f"❌ ошибка: {e}", file=sys.stderr, flush=True)
    notify("🎙 Ошибка", str(e))
