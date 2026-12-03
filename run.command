#!/bin/bash
# Запуск замера GTmetrix на Mac: двойной клик в Finder.
cd "$(dirname "$0")" || exit 1

if ! command -v python3 >/dev/null 2>&1 || ! python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >/dev/null 2>&1; then
  echo "Python 3 не найден."
  echo "Сейчас macOS предложит установить «инструменты командной строки» — нажмите «Установить»."
  echo "Когда установка закончится, запустите run.command ещё раз."
  python3 --version >/dev/null 2>&1
  echo
  read -r -p "Нажмите Enter, чтобы закрыть окно..."
  exit 1
fi

python3 launcher.py
echo
read -r -p "Нажмите Enter, чтобы закрыть окно..."
