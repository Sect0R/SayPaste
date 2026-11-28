#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Обёртка для хоткея: лог рядом со скриптом, python из .venv (если установлен) или системный.
HERE=$(cd "$(dirname "$0")" && pwd)
LOG="$HERE/saypaste.log"
PY="$HERE/.venv/bin/python3"
[ -x "$PY" ] || PY=/usr/bin/python3
echo "=== $(date '+%F %T')" >> "$LOG"
exec "$PY" "$HERE/saypaste.py" >> "$LOG" 2>&1
