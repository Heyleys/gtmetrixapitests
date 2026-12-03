# GTmetrix bench

Локальные скрипты, без внешних зависимостей (Python 3.8+). LLM не участвует.

## Настройка
1. `cp .env.example .env` и впишите в `.env` свой `GTMETRIX_API_KEY`.
   `.env` в `.gitignore` и в git не попадает. Переменная окружения, заданная в терминале, приоритетнее `.env`.
2. Ссылки, кука авторизации и версия релиза передаются в команде, в коде их нет.
3. Если Cloudflare отвечает `403 Error 1010`, задайте другой User-Agent: `export GTMETRIX_USER_AGENT="Mozilla/5.0"`.

## Замер: gtmetrix_bench.py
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
