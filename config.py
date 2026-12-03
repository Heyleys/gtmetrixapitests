"""Настройки для gtmetrix_bench.py. Правьте только этот файл."""
import os

# --- Доступ ---------------------------------------------------------------
# Секреты лежат в файле .env рядом (образец: .env.example), в git он не попадает.
def _load_env(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")):
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except FileNotFoundError:
        pass


_load_env()  # реальные переменные окружения имеют приоритет над .env

API_KEY = os.environ.get("GTMETRIX_API_KEY", "")

# --- Отчёт ----------------------------------------------------------------
# Версия релиза по умолчанию; обычно задаётся в команде: --release v1.2.3
RELEASE = ""

# Куки для авторизованных прогонов передаются только в команде: --cookie "имя=значение"

# --- Условия теста --------------------------------------------------------
# Локация: ищем по подстроке в названии (список локаций: python3 gtmetrix_bench.py locations).
LOCATION_NAME = "Frankfurt"
LOCATION_ID = None          # если знаете ID точно - впишите, тогда поиск по имени не нужен

BROWSER_ID = None           # None = браузер по умолчанию (Chrome). Должен поддерживать cookies.

# 4G: 9 Mbps вниз / 5 Mbps вверх / 125 ms. Формат "вниз/вверх/задержка", скорость в Kbps.
THROTTLE = "9000/5000/125"

RUNS = 3                    # прогонов на каждую комбинацию устройство x авторизация
MAX_CONCURRENT = 4          # одновременных тестов (на PRO-планах лимит 8)
JOB_RETRIES = 1             # сколько раз перезапустить упавший тест (каждый перезапуск = +1 кредит)
RETENTION = 1               # месяцев хранить отчёт: 1 (бесплатно), 6, 12, 24 (стоит доп. кредитов)

# --- Устройства -----------------------------------------------------------
# "match" - названия по порядку предпочтения. Скрипт ищет их в списке устройств GTmetrix
# (python3 gtmetrix_bench.py devices). Если ни одно не нашлось, берётся "custom" (ручная эмуляция).
# Чтобы зафиксировать точное устройство, впишите его ID в "simulate_device".
DEVICES = [
    {
        "label": "iPhone 13 Pro Max \\ 14",
        "match": ["iPhone 13 Pro Max", "iPhone 14 Pro Max", "iPhone 14"],
        "simulate_device": None,
        "custom": {
            "browser_width": 428,
            "browser_height": 926,
            "browser_dppx": 3,
            "user_agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
                "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
            ),
        },
    },
    {
        "label": "Galaxy A36\\A56",
        "match": ["Galaxy A56", "Galaxy A36"],
        "simulate_device": None,
        "custom": {
            "browser_width": 412,
            "browser_height": 915,
            "browser_dppx": 2.625,
            "user_agent": (
                "Mozilla/5.0 (Linux; Android 15; SM-A566B) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36"
            ),
        },
    },
]
