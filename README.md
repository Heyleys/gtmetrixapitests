# GTmetrix bench

Локальные скрипты, без внешних зависимостей (Python 3.8+). LLM не участвует.

## Запуск без программирования (двойной клик)

1. На этой странице GitHub нажмите зелёную кнопку **Code → Download ZIP** и распакуйте архив в любую папку.
2. Запустите двойным кликом:
   - **Windows:** `run.bat`. Если Python не установлен, окно предложит поставить его через winget — подтвердите и запустите `run.bat` ещё раз.
   - **Mac:** `run.command`. В первый раз: правая кнопка мыши → «Открыть» → «Открыть» (macOS спрашивает разрешение для файлов из интернета).
     Если пишет, что нет прав, один раз выполните в Терминале в этой папке: `chmod +x run.command`.
3. Ответьте на вопросы в окне:
   - API-ключ GTmetrix (только при первом запуске, сохраняется в `.env`; взять на https://gtmetrix.com/api/);
   - ссылка на сайт, версия релиза;
   - кука авторизации (по желанию; сохраняется, при следующих запусках: Enter — старая, 2 — ввести новую, 3 — без авторизации).
4. В конце таблица откроется в браузере, папка с отчётом — в проводнике/Finder, а **блок для графика** будет напечатан в окне и уже скопирован в буфер обмена (Ctrl+V / Cmd+V).

## Настройка
1. `cp .env.example .env` и впишите в `.env` свой `GTMETRIX_API_KEY`.
   `.env` в `.gitignore` и в git не попадает. Переменная окружения, заданная в терминале, приоритетнее `.env`.
2. Ссылки, кука авторизации и версия релиза передаются в команде, в коде их нет.
3. Если Cloudflare отвечает `403 Error 1010`, задайте другой User-Agent: `export GTMETRIX_USER_AGENT="Mozilla/5.0"`.

## Windows
Работает так же, как на macOS и Linux. Отличия только в командах:

| macOS / Linux | Windows (PowerShell) |
|---|---|
| `python3 gtmetrix_bench.py ...` | `python gtmetrix_bench.py ...` (или `py gtmetrix_bench.py ...`) |
| `cp .env.example .env` | `copy .env.example .env` |
| `export GTMETRIX_USER_AGENT="Mozilla/5.0"` | `$env:GTMETRIX_USER_AGENT="Mozilla/5.0"` |
| `GTMETRIX_MOCK=1 python3 gtmetrix_bench.py ...` | `$env:GTMETRIX_MOCK=1; python gtmetrix_bench.py ...` (выключить: `Remove-Item Env:GTMETRIX_MOCK`) |

При установке Python с python.org отметьте галочку **Add python.exe to PATH**.

## Быстрый старт
    python3 gtmetrix_bench.py status                                        # проверить ключ и кредиты
    python3 gtmetrix_bench.py run https://site.com/ --runs 1 --open         # пробный замер без авторизации
    python3 gtmetrix_bench.py run https://site.com/ --cookie "token=abc123" --release v1.2.3 --open
                                                                            # полный замер

### Параметры команды run
| Параметр | Обязательный | Что это |
|---|---|---|
| `URL [URL ...]` | да | одна или несколько ссылок через пробел, полностью, с `https://` |
| `--cookie "имя=значение"` | нет | кука авторизации для замеров «как залогиненный пользователь». Без неё выполняются только замеры без авторизации. Несколько кук: повторите параметр (`--cookie "a=1" --cookie "b=2"`) |
| `--release v1.2.3` | нет | версия релиза; попадает в колонку Release таблицы и в сравнение релизов |
| `--runs N` | нет | прогонов на каждую комбинацию устройство × авторизация (по умолчанию 3, см. `config.py`) |
| `--dry-run` | нет | показать, что будет запущено, без трат кредитов |
| `--open` | нет | открыть таблицу в браузере по завершении |
| `--no-screenshots` | нет | не скачивать скриншоты |

**Где взять куку:** откройте сайт в Chrome и войдите в аккаунт → DevTools (`Cmd + Option + I` / `F12`) →
вкладка **Application** → **Cookies** → выберите сайт → найдите куку авторизации → скопируйте её имя и значение
(колонки Name и Value) в формате `имя=значение`. Значение — это секрет: не публикуйте его и не коммитьте.
Обязательно берите куку в кавычки. Когда она устареет, на скриншотах `auth-*` страница будет незалогиненной.

**Стоимость:** 1 тест = 1 кредит. На одну ссылку: 2 устройства × 3 прогона = 6 кредитов без `--cookie`, 12 с `--cookie`.

## Все команды: gtmetrix_bench.py
    python3 gtmetrix_bench.py status                 # тариф и кредиты
    python3 gtmetrix_bench.py devices                # список эмулируемых устройств
    python3 gtmetrix_bench.py locations              # список локаций
    python3 gtmetrix_bench.py run URL [URL ...]      # замер без авторизации: 6 тестов на ссылку, ~6 кредитов
    python3 gtmetrix_bench.py run URL --cookie "имя=значение" --release v1.2.3
                                                     # полный замер (с авторизацией и без): 12 тестов, ~12 кредитов
    python3 gtmetrix_bench.py run URL --dry-run      # что будет запущено, кредиты не тратятся
    python3 gtmetrix_bench.py run URL --runs 1       # пробный запуск: 2 кредита (4 с --cookie)
    python3 gtmetrix_bench.py run URL --open         # открыть таблицу в браузере по завершении
    python3 gtmetrix_bench.py run URL --no-screenshots

### Мок (без сети и кредитов)
    GTMETRIX_MOCK=1 python3 gtmetrix_bench.py run URL --runs 1

Подменяет только ответы API (подделка GTmetrix с псевдослучайными метриками). Всё остальное работает как обычно,
отчёты пишутся в тот же `results/` и ничем не помечаются. Мок-отчёты после проверки удаляйте вручную.

### Где результаты
`results/<домен>/<дата-время>/`: `table.html` (копировать в Confluence/Notion/Docs с сохранением формата),
`table.csv`, `raw.json` (все прогоны), `screenshots/` (проверьте, что в auth-прогонах страница реально залогинена).
Ссылки с разных доменов в одном запуске раскладываются по своим папкам. `www.site` и `site` считаются разными доменами.
Ссылка Report в таблице ведёт на прогон с медианным PERF.

## Блок для HTML-странички: export_block.py
Читает готовый отчёт, GTmetrix не вызывает. Печатает строки `{ date: ..., perf: ..., ... }`.

    python3 export_block.py                                          # самый свежий отчёт среди всех доменов
    python3 export_block.py --domain site                            # последний отчёт домена
    python3 export_block.py results/site/20261021-114623             # конкретный отчёт
    python3 export_block.py results/site/20261021-114623 --url URL   # если в отчёте несколько ссылок
    python3 export_block.py ... > block.txt                          # в файл (служебная строка идёт в stderr)

TBT до секунды выводится в мс, дальше в секундах; остальные метрики в секундах.

## Сравнение релизов для Slack: compare_reports.py
Сравнивает два готовых отчёта (новый, затем старый) в формате «старое → новое (±%)» с зелёным/красным значком
и абзацем «Загальна динаміка». GTmetrix не вызывает.

    python3 compare_reports.py results/site/<новый> results/site/<старый>
    python3 compare_reports.py NEW OLD --url URL                     # если в отчёте несколько ссылок

Домены отчётов должны совпадать. Абзац общей динамики собирается по шаблону: перед отправкой его стоит вычитать.
