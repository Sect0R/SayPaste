#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Установка saypaste: apt-зависимости, python-пакеты, хоткей GNOME.
# Использование: ./install.sh [клавиша]   (по умолчанию Scroll_Lock)
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
KEY="${1:-Scroll_Lock}"

echo "== apt-пакеты"
sudo apt-get install -y python3-tk xclip xdotool libportaudio2

echo "== python-пакеты"
if python3 -m pip install --user faster-whisper sounddevice onnxruntime 2>/dev/null; then
    echo "установлено в ~/.local (pip --user)"
else
    echo "pip --user недоступен (PEP 668, Ubuntu 24.04+) - создаю .venv"
    python3 -m venv "$HERE/.venv"
    "$HERE/.venv/bin/pip" install --quiet --upgrade pip
    "$HERE/.venv/bin/pip" install faster-whisper sounddevice onnxruntime
fi

chmod +x "$HERE/run.sh" "$HERE/saypaste.py" "$HERE/configure.py"

if [ "$XDG_SESSION_TYPE" = "wayland" ]; then
    echo "ВНИМАНИЕ: сессия Wayland - вставка через xdotool не работает."
    echo "Нужна X11-сессия (см. README, раздел Wayland)."
fi

echo "== хоткей GNOME: $KEY"
BASE=/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings
CUR=$(gsettings get org.gnome.settings-daemon.plugins.media-keys custom-keybindings)
IDX=0
while echo "$CUR" | grep -q "custom$IDX/"; do IDX=$((IDX+1)); done
P="$BASE/custom$IDX/"
if [ "$CUR" = "@as []" ]; then
    NEW="['$P']"
else
    NEW="${CUR%]}, '$P']"
fi
gsettings set org.gnome.settings-daemon.plugins.media-keys custom-keybindings "$NEW"
gsettings set org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$P name 'Dictate'
gsettings set org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$P command "$HERE/run.sh"
gsettings set org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$P binding "$KEY"

echo "Готово. Первый запуск скачает модель (~500 МБ на small)."
echo "Настройки: python3 $HERE/configure.py"
