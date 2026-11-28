#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# GUI-установка saypaste: apt-пакеты (через pkexec, спросит пароль системным диалогом),
# python-пакеты (pip --user, при PEP 668 - .venv), права на исполнение, хоткей GNOME.
# Запускать от обычного пользователя: root нужен только apt-шагу.
import json, os, queue, shutil, subprocess, sys, threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
import hotkey_gnome

CONFIG = os.path.join(HERE, "config.json")
I18N = os.path.join(HERE, "lib", "i18n.json")
RUN = os.path.join(HERE, "run.sh")
APT_PKGS = ["python3-tk", "xclip", "xdotool", "libportaudio2"]
PIP_PKGS = ["faster-whisper", "sounddevice", "onnxruntime"]

def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default

i18n = load_json(I18N, {}) or {"en": {"language_name": "English"}}
cfg = load_json(CONFIG, {})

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

root = tk.Tk()
root.title(t("install_title"))
root.geometry("620x450")
root.minsize(560, 420)

style = ttk.Style(root)
hint_font = tkfont.nametofont("TkDefaultFont").copy()
hint_font.configure(size=max(8, hint_font.cget("size") - 1))
style.configure("Hint.TLabel", foreground="#888", font=hint_font)
style.configure("Ok.TLabel", foreground="#26a269", font=hint_font)
style.configure("Bad.TLabel", foreground="#c01c28", font=hint_font)

outer = ttk.Frame(root, padding=12)
outer.pack(fill="both", expand=True)
outer.columnconfigure(1, weight=1)
outer.rowconfigure(5, weight=1)

# --- Горячая клавиша ---
ttk.Label(outer, text=t("hotkey_key")).grid(row=0, column=0, sticky="w")
hotkey_var = tk.StringVar(value=hotkey_gnome.get_binding(RUN) or "Scroll_Lock")
ttk.Entry(outer, textvariable=hotkey_var, width=26).grid(row=0, column=1, sticky="w", padx=8)
ttk.Label(outer, text=t("hotkey_hint"), style="Hint.TLabel").grid(
    row=1, column=1, sticky="w", padx=8)

# --- Шаги и их статусы ---
status_vars = []
status_labels = []
for i, key in enumerate(("install_step_apt", "install_step_pip", "install_step_hk")):
    ttk.Label(outer, text=t(key)).grid(row=2 + i, column=0, sticky="w", pady=(8, 0))
    var = tk.StringVar(value="")
    lbl = ttk.Label(outer, textvariable=var, style="Hint.TLabel")
    lbl.grid(row=2 + i, column=1, sticky="w", padx=8, pady=(8, 0))
    status_vars.append(var)
    status_labels.append(lbl)

log_text = tk.Text(outer, height=8, wrap="none", relief="flat",
                   highlightthickness=1, highlightbackground="#ccc",
                   state="disabled")
log_text.grid(row=5, column=0, columnspan=2, sticky="nsew", pady=(10, 0))

q = queue.Queue()

def log(msg):
    log_text.configure(state="normal")
    log_text.insert("end", msg.rstrip("\n") + "\n")
    log_text.see("end")
    log_text.configure(state="disabled")

def set_status(idx, text, style_key):
    q.put(("status", idx, text, style_key))

def worker(hotkey):
    try:
        # 1. apt через pkexec: системный диалог пароля, root нужен только здесь
        set_status(0, "...", "Hint.TLabel")
        if shutil.which("pkexec"):
            r = subprocess.run(
                ["pkexec", "sh", "-c", "apt-get install -y " + " ".join(APT_PKGS)],
                capture_output=True, text=True)
            log(r.stdout[-3000:] or "")
            log(r.stderr[-1500:] or "")
            if r.returncode != 0:
                set_status(0, "FAIL", "Bad.TLabel")
                log(t("install_failed"))
                return
        else:
            set_status(0, "FAIL", "Bad.TLabel")
            log(t("install_pkexec_missing"))
            return
        set_status(0, "OK", "Ok.TLabel")

        # 2. python-пакеты: pip --user, при PEP 668 - .venv
        set_status(1, "...", "Hint.TLabel")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", *PIP_PKGS],
                           capture_output=True, text=True)
        if r.returncode != 0:
            log(r.stderr[-1500:] or "")
            log("pip --user failed, creating .venv")
            venv = os.path.join(HERE, ".venv")
            if subprocess.run([sys.executable, "-m", "venv", venv]).returncode != 0:
                set_status(1, "FAIL", "Bad.TLabel")
                log(t("install_failed"))
                return
            pip = os.path.join(venv, "bin", "pip")
            r = subprocess.run([pip, "install", *PIP_PKGS],
                               capture_output=True, text=True)
            if r.returncode != 0:
                log(r.stderr[-1500:] or "")
                set_status(1, "FAIL", "Bad.TLabel")
                log(t("install_failed"))
                return
        set_status(1, "OK", "Ok.TLabel")

        # 3. права на исполнение, хоткей, запись hotkey в конфиг
        set_status(2, "...", "Hint.TLabel")
        for f in ("run.sh", "saypaste.py", "configure.py", "install.sh"):
            os.chmod(os.path.join(HERE, f), 0o755)
        if not hotkey_gnome.set_binding(hotkey, RUN):
            set_status(2, "FAIL", "Bad.TLabel")
            log(t("install_failed"))
            return
        cfg.update({"hotkey": hotkey})
        with open(CONFIG, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        set_status(2, "OK", "Ok.TLabel")
        log(t("install_done"))
    finally:
        q.put(("done",))

def run_install():
    install_btn.configure(state="disabled")
    hotkey = hotkey_var.get().strip() or "Scroll_Lock"
    threading.Thread(target=worker, args=(hotkey,), daemon=True).start()

def poll():
    try:
        while True:
            item = q.get_nowait()
            if item[0] == "status":
                _, idx, text, style_key = item
                status_vars[idx].set(text)
                status_labels[idx].configure(style=style_key)
            elif item[0] == "done":
                install_btn.configure(state="normal")
    except queue.Empty:
        pass
    root.after(100, poll)

install_btn = ttk.Button(outer, text=t("install_btn"), command=run_install)
install_btn.grid(row=6, column=0, sticky="w", pady=(10, 0))
close_btn = ttk.Button(outer, text=t("close"), command=root.destroy)
close_btn.grid(row=6, column=1, sticky="e", pady=(10, 0))

poll()
root.mainloop()
