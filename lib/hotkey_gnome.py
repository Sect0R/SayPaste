#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Кастомные хоткеи GNOME (gsettings): найти слот по команде, прочитать/заменить биндинг.
Используется install.py и configure.py: системный биндинг меняется только при реальном изменении."""
import subprocess

SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
BASE = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings"


def _gs(*args):
    return subprocess.run(["gsettings", *args], capture_output=True, text=True)


def get_slots():
    out = _gs("get", SCHEMA, "custom-keybindings").stdout.strip()
    if not out.startswith("["):
        return []
    return [p.strip(" '") for p in out[1:-1].split(",") if p.strip(" '")]


def find_slot(command):
    for path in get_slots():
        r = _gs("get", f"{SCHEMA}.custom-keybinding:{path}", "command")
        if r.stdout.strip().strip("'") == command:
            return path
    return None


def get_binding(command):
    """Текущий биндинг слота с этой командой (None, если слота нет)."""
    path = find_slot(command)
    if not path:
        return None
    return _gs("get", f"{SCHEMA}.custom-keybinding:{path}", "binding").stdout.strip().strip("'") or None


def set_binding(key, command, name="Dictate"):
    """Поставить биндинг (создав слот, если нашего ещё нет). True при успехе."""
    path = find_slot(command)
    if path is None:
        slots = get_slots()
        i = 0
        while f"{BASE}/custom{i}/" in slots:
            i += 1
        path = f"{BASE}/custom{i}/"
        val = "[" + ", ".join(f"'{p}'" for p in slots + [path]) + "]"
        if _gs("set", SCHEMA, "custom-keybindings", val).returncode != 0:
            return False
    ok = True
    ok = _gs("set", f"{SCHEMA}.custom-keybinding:{path}", "name", name).returncode == 0 and ok
    ok = _gs("set", f"{SCHEMA}.custom-keybinding:{path}", "command", command).returncode == 0 and ok
    ok = _gs("set", f"{SCHEMA}.custom-keybinding:{path}", "binding", key).returncode == 0 and ok
    return ok
