#!/usr/bin/env python3
"""Простой запуск замера GTmetrix: спрашивает ссылку, версию и (по желанию) куку.
Запускается из run.bat (Windows) двойным кликом. Ключ API спрашивается один раз и хранится в .env."""
import getpass
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
ENV = HERE / ".env"
EXAMPLE = HERE / ".env.example"

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", line_buffering=True)


def read_env():
    data = {}
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                data[k.strip()] = v.strip().strip('"').strip("'")
    return data


def set_env_value(key, value):
    lines = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    out, done = [], False
    for line in lines:
        if line.strip().startswith(key + "="):
            out.append(f"{key}={value}")
            done = True
        else:
            out.append(line)
    if not done:
        out.append(f"{key}={value}")
    ENV.write_text("\n".join(out) + "\n", encoding="utf-8")


def ask(prompt, default=""):
    try:
        v = input(prompt).strip()
    except EOFError:
        v = ""
    return v or default


def yes(prompt, default=False):
    v = ask(prompt).lower()
    if not v:
        return default
    return v in ("y", "yes", "д", "да", "1")


def copy_to_clipboard(text):
    try:
        if sys.platform.startswith("win"):
            subprocess.run(["clip"], input=text.encode("utf-16"), check=True)
        elif sys.platform == "darwin":
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)
        else:
            return
        print("(Скопировано в буфер обмена.)")
    except Exception:
        print("(Не удалось скопировать в буфер — выделите строки мышью и нажмите Enter, чтобы скопировать.)")


def open_folder(path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))
        elif sys.platform == "darwin":
            subprocess.run(["open", str(path)], check=False)
    except Exception:
        pass


def ask_new_cookie():
    print("Вставьте куку и нажмите Enter (при вводе текст не отображается):")
    cookie = getpass.getpass("Кука: ").strip()
    if not cookie:
        return ""
    if "=" not in cookie:
        sys.exit("Кука должна быть в формате имя=значение.")
    set_env_value("GTMETRIX_AUTH_COOKIE", cookie)
    print("Кука сохранена в .env на следующие запуски.")
    return cookie


def check_key(key):
    """True - ключ принят, False - GTmetrix ответил 401/403, None - проверить не удалось."""
    if os.environ.get("GTMETRIX_MOCK"):
        return True
    import base64
    import urllib.error
    import urllib.request
    base = os.environ.get("GTMETRIX_API_BASE", "https://gtmetrix.com/api/2.0").rstrip("/")
    req = urllib.request.Request(base + "/status", headers={
        "Authorization": "Basic " + base64.b64encode((key + ":").encode()).decode(),
        "Accept": "application/vnd.api+json",
        "User-Agent": os.environ.get("GTMETRIX_USER_AGENT", "gtmetrix-bench/1.0 (+curl-compatible)"),
    })
    try:
        with urllib.request.urlopen(req, timeout=30):
            return True
    except urllib.error.HTTPError as e:
        return False if e.code in (401, 403) and b"1010" not in (e.read() or b"") else None
    except Exception:
        return None


def main():
    print("=== Замер скорости GTmetrix ===\n")
    if not ENV.exists():
        ENV.write_text(EXAMPLE.read_text(encoding="utf-8") if EXAMPLE.exists() else "", encoding="utf-8")
    env = read_env()

    # 1. Ключ API: вводится один раз, проверяется в GTmetrix, неверный не сохраняется
    key = os.environ.get("GTMETRIX_API_KEY") or env.get("GTMETRIX_API_KEY", "")
    from_file = bool(key)
    for attempt in range(4):
        if not key:
            print("Нужен API-ключ GTmetrix (один раз). Его можно взять на https://gtmetrix.com/api/")
            print("Ключ при вводе не отображается — это нормально. Вставьте его (Ctrl+V / Cmd+V) и нажмите Enter.")
            key = getpass.getpass("API-ключ: ").strip()
            from_file = False
            if not key:
                print("Ключ не введён, попробуйте ещё раз.\n")
                continue
        ok = check_key(key)
        if ok is False:
            print("GTmetrix не принял этот ключ (неверный или вставлен не полностью). Введите ключ заново.\n")
            key = ""
            continue
        if ok is None:
            print("Не удалось проверить ключ (нет связи с GTmetrix). Продолжаю, но если замер упадёт — проверьте ключ и интернет.")
        if not from_file:
            set_env_value("GTMETRIX_API_KEY", key)
            print("Ключ сохранён в файл .env, больше вводить не нужно.\n")
        break
    else:
        sys.exit("Ключ так и не подошёл. Проверьте его на https://gtmetrix.com/api/ и запустите ещё раз.")

    # 2. Ссылки
    urls = ask("Ссылка на сайт (полностью, с https://). Несколько — через пробел:\n> ").split()
    bad = [u for u in urls if not urlparse(u).scheme.startswith("http") or not urlparse(u).netloc]
    if not urls or bad:
        sys.exit("Нужна полная ссылка, например https://site.com/")

    # 3. Версия релиза
    release = ask("Версия релиза (например v2.31.5), Enter — без версии:\n> ")

    # 4. Кука авторизации (может протухнуть — тогда вводится новая)
    saved_cookie = env.get("GTMETRIX_AUTH_COOKIE", "")
    cookie = ""
    if saved_cookie:
        print("Замер с авторизацией:")
        print("  Enter — использовать сохранённую куку")
        print("  2     — ввести новую куку (если старая устарела)")
        print("  3     — без авторизации")
        choice = ask("> ")
        if choice == "3":
            cookie = ""
        elif choice == "2":
            cookie = ask_new_cookie()
        else:
            cookie = saved_cookie
    else:
        print("Кука авторизации нужна для замера «как залогиненный пользователь» (формат имя=значение).")
        print("Enter — пропустить, будет только замер без авторизации.")
        cookie = ask_new_cookie()

    # 5. Пробный или полный
    trial = yes("Пробный запуск (1 прогон вместо 3, дешевле)? [д/Н]: ")
    runs = 1 if trial else 3
    credits = len(urls) * 2 * runs * (2 if cookie else 1)
    print(f"\nБудет потрачено примерно {credits} кредитов GTmetrix.")
    if not yes("Запускать? [Д/н]: ", default=True):
        sys.exit("Отменено.")

    # 6. Запуск
    cmd = [sys.executable, str(HERE / "gtmetrix_bench.py"), "run", *urls, "--runs", str(runs), "--open"]
    if release:
        cmd += ["--release", release]
    if cookie:
        cmd += ["--cookie", cookie]
    child_env = dict(os.environ, GTMETRIX_API_KEY=key, PYTHONIOENCODING="utf-8")
    print("\nЗапускаю замер, это займёт несколько минут...\n")
    rc = subprocess.call(cmd, cwd=str(HERE), env=child_env)
    if rc != 0:
        sys.exit("\nЗамер завершился с ошибкой (см. сообщения выше).")

    # 7. Блок для графика: показать в окне, скопировать в буфер и сохранить рядом с отчётом
    blocks, folders = [], []
    for u in urls:
        host = urlparse(u).netloc.replace(":", "_")
        dirs = sorted((HERE / "results" / host).glob("*/raw.json"), key=lambda p: p.parent.name)
        if not dirs:
            continue
        rep = dirs[-1].parent
        res = subprocess.run([sys.executable, str(HERE / "export_block.py"), str(rep), "--url", u],
                             cwd=str(HERE), env=child_env, capture_output=True, text=True, encoding="utf-8")
        if res.returncode == 0 and res.stdout.strip():
            text = res.stdout.rstrip()
            blocks.append((u, text))
            (rep / "block.txt").write_text(text + "\n", encoding="utf-8")
        if rep not in folders:
            folders.append(rep)

    if blocks:
        all_text = "\n".join(t for _, t in blocks)
        print("\n" + "=" * 70)
        print("БЛОК ДЛЯ ГРАФИКА — скопируйте строки ниже (они уже в буфере обмена, можно сразу Ctrl+V):")
        print("=" * 70)
        for u, t in blocks:
            if len(blocks) > 1:
                print(f"// {u}")
            print(t)
        print("=" * 70)
        copy_to_clipboard(all_text)

    for rep in folders:
        print(f"\nПапка с результатами: {rep}")
        open_folder(rep)
    print("\nГотово. Таблица открыта в браузере, папка с отчётом — в проводнике (на Mac — в Finder).")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nОстановлено.")
