#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Мини-конфигуратор диктовки: настройки -> config.json рядом со скриптами.
# Переводы интерфейса: i18n.json - добавляй языки и ключи, код подхватит.
# Запуск: python3 ~/programs/saypaste/configure.py
import json, os, shutil, subprocess, sys, time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox
import sounddevice as sd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
import hotkey_gnome

CONFIG = os.path.join(HERE, "config.json")
I18N = os.path.join(HERE, "lib", "i18n.json")
RUN = os.path.join(HERE, "run.sh")
SOUND_DIR = "/usr/share/sounds/freedesktop/stereo"
LEVEL_FULL_RMS = 0.05  # RMS, при котором индикатор микрофона заполнен

# ключ перевода -> имя файла звука ("" = без звука); ключа нет в i18n - покажется сам ключ
SOUNDS = [
    ("sound_none", ""),
    ("sound_bell", "bell.oga"),
    ("sound_message", "message-new-instant.oga"),
    ("dialog-information", "dialog-information.oga"),
    ("window-attention", "window-attention.oga"),
    ("sound_complete", "complete.oga"),
    ("device-added", "device-added.oga"),
]

def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default

cfg = load_json(CONFIG, {})
i18n = load_json(I18N, {}) or {"en": {"language_name": "English"}}

def detect_lang():
    env = os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
    code = env.split("_")[0].split(".")[0].lower()
    return code if code in i18n else next(iter(i18n), "en")

lang = cfg.get("ui_language")
if lang not in i18n:
    lang = detect_lang()

def t(key, **kw):
    s = i18n.get(lang, {}).get(key) or i18n.get("en", {}).get(key) or key
    return s.format(**kw) if kw else s

_registry = []

def reg(widget, key, attr="text"):
    # запоминаем виджет -> ключ перевода, чтобы переводить на лету
    _registry.append((widget, key, attr))
    widget.configure(**{attr: t(key)})
    return widget

root = tk.Tk()
root.geometry("660x760")
root.minsize(580, 680)

style = ttk.Style(root)
hint_font = tkfont.nametofont("TkDefaultFont").copy()
hint_font.configure(size=max(8, hint_font.cget("size") - 1))
style.configure("Hint.TLabel", foreground="#888", font=hint_font)
style.configure("Ok.TLabel", foreground="#26a269", font=hint_font)
style.configure("Bad.TLabel", foreground="#c01c28", font=hint_font)

outer = ttk.Frame(root, padding=12)
outer.pack(fill="both", expand=True)
outer.columnconfigure(0, weight=1)
outer.rowconfigure(4, weight=1)

# --- Микрофон ---
mic = reg(ttk.LabelFrame(outer, padding=8), "group_mic")
mic.grid(row=0, column=0, sticky="we", pady=(0, 8))
mic.columnconfigure(1, weight=1)

devices = [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0]
reg(ttk.Label(mic), "device").grid(row=0, column=0, sticky="w")
dev_var = tk.StringVar(value=cfg.get("device") if cfg.get("device") in devices
                       else ("default" if "default" in devices
                             else (devices[0] if devices else "")))
ttk.Combobox(mic, textvariable=dev_var, values=devices,
             state="readonly").grid(row=0, column=1, sticky="we", padx=8)
test_btn = ttk.Button(mic, command=lambda: test_mic())
test_btn.grid(row=0, column=2)
reg(test_btn, "test_btn")

level_canvas = tk.Canvas(mic, height=14, highlightthickness=0,
                         bg=style.lookup("TFrame", "background") or root.cget("background"))
level_canvas.grid(row=1, column=1, sticky="we", padx=8, pady=(6, 0))
level_label = ttk.Label(mic, text="", style="Hint.TLabel", width=26)
level_label.grid(row=1, column=2, sticky="w")
minmax_label = ttk.Label(mic, text="", style="Hint.TLabel")
minmax_label.grid(row=2, column=1, columnspan=2, sticky="w", padx=8)

reg(ttk.Label(mic), "silence_lvl").grid(row=3, column=0, sticky="w", pady=(6, 0))
silence_level_var = tk.DoubleVar(value=float(cfg.get("min_level", 0.0)))
silence_level_txt = tk.StringVar()
ttk.Scale(mic, from_=0.0, to=0.02, variable=silence_level_var,
          command=lambda v: refresh_silence_level()).grid(
    row=3, column=1, sticky="we", padx=8, pady=(6, 0))
ttk.Label(mic, textvariable=silence_level_txt).grid(row=3, column=2, sticky="w")
reg(ttk.Label(mic, style="Hint.TLabel"), "silence_lvl_hint").grid(
    row=4, column=1, columnspan=2, sticky="w", padx=8)

def draw_level(cur_v, max_v):
    # текущий уровень - зелёный столбик, пик - красная полоска
    _last_level[0], _last_level[1] = cur_v, max_v
    w = max(level_canvas.winfo_width(), 300)
    level_canvas.delete("all")
    level_canvas.create_rectangle(0, 3, w, 11, fill="#666666", width=0)
    x_cur = w * min(1.0, cur_v / LEVEL_FULL_RMS)
    level_canvas.create_rectangle(0, 3, x_cur, 11, fill="#26a269", width=0)
    x_max = w * min(1.0, max_v / LEVEL_FULL_RMS)
    if x_max > 1:
        level_canvas.create_line(x_max - 1, 0, x_max - 1, 14,
                                 fill="#c01c28", width=2)

_last_level = [0.0, 0.0]
level_canvas.bind("<Configure>",
                  lambda e: draw_level(_last_level[0], _last_level[1]))

_mm = {"min": None, "max": 0.0}      # минимум/максимум последней проверки
_verdict = {"kind": None, "err": ""}  # ok | quiet | error

def refresh_minmax():
    if _mm["min"] is None:
        minmax_label.configure(text="")
    else:
        minmax_label.configure(text=t("mic_minmax", min=f"{_mm['min']:.3f}",
                                      max=f"{_mm['max']:.3f}"))

def refresh_verdict():
    kind = _verdict["kind"]
    if kind == "ok":
        level_label.configure(text=t("mic_ok"), style="Ok.TLabel")
    elif kind == "quiet":
        level_label.configure(text=t("mic_quiet"), style="Bad.TLabel")
    elif kind == "error":
        level_label.configure(text=t("mic_error", err=_verdict["err"]),
                              style="Bad.TLabel")

def refresh_silence_level():
    silence_level_txt.set(f"{silence_level_var.get():.3f}")

def test_mic():
    dev = dev_var.get()
    idx = next((i for i, d in enumerate(sd.query_devices())
                if d["name"] == dev and d["max_input_channels"] > 0), None)
    peak = [0.0]
    low = [None]
    cur = [0.0]

    def cb(indata, frames, t_, status):
        v = float((indata ** 2).mean() ** 0.5)
        cur[0] = v
        peak[0] = max(peak[0], v)
        low[0] = v if low[0] is None else min(low[0], v)

    try:
        stream = sd.InputStream(samplerate=16000, channels=1, dtype="float32",
                                device=idx, callback=cb)
        stream.start()
    except Exception as e:
        _verdict.update(kind="error", err=str(e))
        refresh_verdict()
        return
    t0 = time.time()
    _mm.update(min=None, max=0.0)
    level_label.configure(style="Hint.TLabel")

    def poll():  # Tk-вызовы только из главного потока, колбек пишет в peak/low/cur
        draw_level(cur[0], peak[0])
        level_label.configure(text=t("mic_now", v=f"{cur[0]:.3f}"))
        _mm.update(min=low[0], max=peak[0])
        refresh_minmax()
        if time.time() - t0 < 5:
            root.after(80, poll)
        else:
            stream.stop()
            stream.close()
            mx = peak[0]
            draw_level(0.0, mx)  # столбик гаснет, полоска пика остаётся
            _verdict.update(kind="quiet" if mx < 0.005 else "ok")
            refresh_verdict()

    root.after(80, poll)

# --- Распознавание ---
rec = reg(ttk.LabelFrame(outer, padding=8), "group_recog")
rec.grid(row=1, column=0, sticky="we", pady=(0, 8))
rec.columnconfigure(1, weight=1)

reg(ttk.Label(rec), "model").grid(row=0, column=0, sticky="w")
model_var = tk.StringVar(value=cfg.get("model", "small"))
ttk.Combobox(rec, textvariable=model_var, values=["base", "small", "medium"],
             width=10, state="readonly").grid(row=0, column=1, sticky="w", padx=8)
reg(ttk.Label(rec), "language").grid(row=0, column=2, sticky="w")
lang_var = tk.StringVar(value=cfg.get("language", "ru"))
ttk.Combobox(rec, textvariable=lang_var, values=["ru", "en", "auto"],
             width=8, state="readonly").grid(row=0, column=3, sticky="w", padx=8)
reg(ttk.Label(rec, style="Hint.TLabel"), "model_hint").grid(
    row=1, column=1, columnspan=3, sticky="w", padx=8, pady=(2, 6))

reg(ttk.Label(rec), "pause").grid(row=2, column=0, sticky="w")
silence_var = tk.DoubleVar(value=float(cfg.get("silence_duration", 1.5)))
pause_txt = tk.StringVar()
ttk.Scale(rec, from_=0.5, to=4.0, variable=silence_var,
          command=lambda v: refresh_pause()).grid(
    row=2, column=1, columnspan=2, sticky="we", padx=8)
ttk.Label(rec, textvariable=pause_txt).grid(row=2, column=3, sticky="w")

def refresh_pause():
    pause_txt.set(t("pause_value", v=f"{silence_var.get():.1f}"))

# --- Вывод ---
out = reg(ttk.LabelFrame(outer, padding=8), "group_output")
out.grid(row=2, column=0, sticky="we", pady=(0, 8))
out.columnconfigure(1, weight=1)

reg(ttk.Label(out), "sound").grid(row=0, column=0, sticky="w")
sound_fname_var = tk.StringVar(value=os.path.basename(cfg.get("sound") or ""))
sound_disp_var = tk.StringVar()
sound_box = ttk.Combobox(out, textvariable=sound_disp_var, state="readonly", width=26)
sound_box.grid(row=0, column=1, sticky="w", padx=8)

def sound_label(fname):
    for key, f in SOUNDS:
        if f == fname:
            return t(key)
    return t("sound_none")

def refresh_sound():
    sound_box.configure(values=[t(key) for key, _ in SOUNDS])
    sound_disp_var.set(sound_label(sound_fname_var.get()))

def on_sound_pick(_event=None):
    labels = {t(key): f for key, f in SOUNDS}
    if sound_disp_var.get() in labels:
        sound_fname_var.set(labels[sound_disp_var.get()])

sound_box.bind("<<ComboboxSelected>>", on_sound_pick)

def preview_sound():
    fname = sound_fname_var.get()
    if fname:
        subprocess.Popen(["paplay", os.path.join(SOUND_DIR, fname)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

listen_btn = ttk.Button(out, command=preview_sound)
listen_btn.grid(row=0, column=2)
reg(listen_btn, "listen_btn")
log_var = tk.BooleanVar(value=bool(cfg.get("log_text", False)))
reg(ttk.Checkbutton(out, variable=log_var), "log_text").grid(
    row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))

# --- Горячая клавиша ---
hk = reg(ttk.LabelFrame(outer, padding=8), "hotkey_group")
hk.grid(row=3, column=0, sticky="we", pady=(0, 8))
hk.columnconfigure(1, weight=1)
reg(ttk.Label(hk), "hotkey_key").grid(row=0, column=0, sticky="w")
hotkey_var = tk.StringVar(value=hotkey_gnome.get_binding(RUN) or "Scroll_Lock")
ttk.Entry(hk, textvariable=hotkey_var, width=26).grid(row=0, column=1, sticky="w", padx=8)
reg(ttk.Label(hk, style="Hint.TLabel"), "hotkey_hint").grid(
    row=1, column=1, sticky="w", padx=8)

# --- Замены ---
repl = reg(ttk.LabelFrame(outer, padding=8), "group_repl")
repl.grid(row=4, column=0, sticky="nsew", pady=(0, 8))
repl.columnconfigure(0, weight=1)
repl.rowconfigure(1, weight=1)

reg(ttk.Label(repl, style="Hint.TLabel"), "repl_hint").grid(
    row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
repl_text = tk.Text(repl, height=5, wrap="none", relief="flat",
                    highlightthickness=1, highlightbackground="#ccc")
repl_text.grid(row=1, column=0, sticky="nsew")
repl_sb = ttk.Scrollbar(repl, command=repl_text.yview)
repl_sb.grid(row=1, column=1, sticky="ns")
repl_text.configure(yscrollcommand=repl_sb.set)
if cfg.get("replacements"):
    repl_text.insert("1.0", "\n".join(
        f"{k} -> {v}" for k, v in cfg["replacements"].items()))

# --- Язык интерфейса ---
lang_names = {code: d.get("language_name", code) for code, d in i18n.items()}
lang_disp = tk.StringVar(value=lang_names.get(lang, lang))

def retranslate():
    root.title(t("title"))
    for widget, key, attr in _registry:
        try:
            widget.configure(**{attr: t(key)})
        except tk.TclError:
            pass
    refresh_sound()
    refresh_pause()
    refresh_silence_level()
    refresh_minmax()
    refresh_verdict()

def on_lang_pick(_event=None):
    global lang
    for code, name in lang_names.items():
        if name == lang_disp.get():
            lang = code
            break
    retranslate()

btns = ttk.Frame(outer)
btns.grid(row=5, column=0, sticky="we")
lang_box = ttk.Combobox(btns, textvariable=lang_disp,
                        values=list(lang_names.values()), width=12, state="readonly")
lang_box.bind("<<ComboboxSelected>>", on_lang_pick)

# --- Кнопки ---
reg(ttk.Label(btns), "ui_lang").pack(side="left")
lang_box.pack(side="left", padx=(6, 0))
cancel_btn = ttk.Button(btns, command=root.destroy)
cancel_btn.pack(side="right")
reg(cancel_btn, "cancel")
save_btn = ttk.Button(btns, command=lambda: save())
save_btn.pack(side="right", padx=(0, 8))
reg(save_btn, "save")

def parse_replacements(s):
    result = {}
    for line in s.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "->" not in line:
            raise ValueError(line)
        wrong, right = (p.strip() for p in line.split("->", 1))
        if not wrong:
            raise ValueError(line)
        result[wrong] = right
    return result

def save():
    try:
        replacements = parse_replacements(repl_text.get("1.0", "end"))
    except ValueError as e:
        messagebox.showerror(t("err_repl_title"), t("err_repl_body", line=e))
        return
    new_cfg = {
        "device": dev_var.get() or None,
        "model": model_var.get(),
        "language": lang_var.get(),
        "silence_duration": round(float(silence_var.get()), 1),
        "min_level": round(float(silence_level_var.get()), 3),
        "sound": os.path.join(SOUND_DIR, sound_fname_var.get()) if sound_fname_var.get() else "",
        "log_text": bool(log_var.get()),
        "replacements": replacements,
        "ui_language": lang,
        "hotkey": hotkey_var.get().strip() or None,
    }
    # системный хоткей меняем только при реальном изменении значения
    new_hotkey = hotkey_var.get().strip()
    if new_hotkey and new_hotkey != (hotkey_gnome.get_binding(RUN) or ""):
        if not hotkey_gnome.set_binding(new_hotkey, RUN):
            print("хоткей не обновился (gsettings)", file=sys.stderr)
    if new_cfg == cfg:
        root.destroy()  # ничего не изменилось - без бэкапа и перезаписи
        return
    # бэкап старого конфига перед перезаписью; откат:
    #   cp backups/config_ГГГГ-ММ-ДД_ЧЧ-ММ-СС.json config.json
    if os.path.exists(CONFIG):
        backup_dir = os.path.join(HERE, "backups")
        os.makedirs(backup_dir, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
        shutil.copy2(CONFIG, os.path.join(backup_dir, f"config_{stamp}.json"))
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(new_cfg, f, ensure_ascii=False, indent=2)
    root.destroy()

retranslate()
draw_level(0.0, 0.0)  # пустая серая шкала, пока проверка не запущена
root.mainloop()
