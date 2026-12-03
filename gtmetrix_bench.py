#!/usr/bin/env python3
"""
Замер производительности страницы через GTmetrix REST API v2.

Для каждой ссылки: 2 устройства x (без авторизации / с авторизацией) x N прогонов.
Результат: среднее по каждой метрике, HTML-таблица (копируется с сохранением формата),
CSV, сырые данные и скриншоты каждого прогона.

Только стандартная библиотека Python 3.8+. Никаких внешних пакетов.

Команды:
  python3 gtmetrix_bench.py status                 кредиты и тариф
  python3 gtmetrix_bench.py locations              список локаций
  python3 gtmetrix_bench.py devices                список эмулируемых устройств
  python3 gtmetrix_bench.py run URL [URL ...]      полный замер
      --cookie "имя=значение"   кука для авторизованных прогонов (можно несколько раз);
                                без неё авторизованные прогоны пропускаются
      --release v1.2.3          версия релиза для отчёта
      --dry-run   показать, что будет запущено, ничего не тратя
      --runs N    прогонов вместо значения из config.py (например 1 для проверки)
      --open      открыть HTML-таблицу в браузере по завершении
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures as cf
import csv
import datetime as dt
import html
import json
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from urllib.parse import urlparse
from pathlib import Path

try:
    import config as cfg
except ImportError:
    sys.exit("Не найден config.py рядом со скриптом.")

BASE = os.environ.get("GTMETRIX_API_BASE", "https://gtmetrix.com/api/2.0").rstrip("/")
POLL_SECONDS = float(os.environ.get("GTMETRIX_POLL_SECONDS", "3"))
JOB_TIMEOUT = 15 * 60
# GTMETRIX_MOCK=1 - подделка ответов GTmetrix: без сети и кредитов, метрики псевдослучайные
MOCK = os.environ.get("GTMETRIX_MOCK") == "1"
if MOCK:
    POLL_SECONDS = 0

# (поле отчёта, заголовок колонки, тип форматирования)
METRICS = [
    ("performance_score", "PERF (%)", "pct"),
    ("largest_contentful_paint", "LCP", "time"),
    ("total_blocking_time", "TBT", "time"),
    ("cumulative_layout_shift", "CLS", "cls"),
    ("first_contentful_paint", "FCP", "time"),
    ("speed_index", "Speed Index", "time"),
    ("time_to_interactive", "TTI", "time"),
]

_print_lock = threading.Lock()
_credits_left = None


def log(msg: str) -> None:
    with _print_lock:
        print(msg, flush=True)


# --------------------------------------------------------------------------- API

class ApiError(Exception):
    def __init__(self, status, payload):
        self.status = status
        self.payload = payload
        errs = (payload or {}).get("errors") or [{}]
        self.code = errs[0].get("code", "")
        self.msg = errs[0].get("title") or (payload or {}).get("title") or str(payload)[:200]
        detail = errs[0].get("detail")
        if detail:
            self.msg += f" | detail: {detail}"
        if status == 403 and "1010" in str(payload):
            self.msg += " (Cloudflare заблокировал сигнатуру клиента; задайте другой GTMETRIX_USER_AGENT)"
        super().__init__(f"HTTP {status} {self.code} {self.msg}")


def _auth_header() -> str:
    return "Basic " + base64.b64encode((cfg.API_KEY + ":").encode()).decode()


_mock_lock = threading.Lock()
_mock_tests: dict = {}
_mock_credits = 1000.0

# минимальный валидный JPEG 1x1
_MOCK_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP////////////////////////////////////////////////////////////"
    "//////////////////////////2wBDAf//////////////////////////////////////////////////////////////"
    "////////////////////////wAARCAABAAEDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAP/xAAUEAEAAAAAAAAAAAAA"
    "AAAAAAAA/8QAFQEBAQAAAAAAAAAAAAAAAAAAAAX/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEAPwCdABmX/9k=")


def mock_api(method, path, body=None, binary=False):
    global _mock_credits
    path = path.replace(BASE, "")
    if path == "/status":
        return 200, {"data": {"type": "user", "id": "mock", "attributes": {"api_credits": _mock_credits}}}
    if path == "/locations":
        return 200, {"data": [{"id": "15", "type": "location", "attributes": {"name": "Frankfurt, Germany"}}]}
    if path == "/simulated-devices":
        return 200, {"data": [
            {"id": "iphone_xs_max", "type": "simulated-device", "attributes": {"name": "iPhone 13 Pro Max/14"}},
            {"id": "galaxy_a56", "type": "simulated-device", "attributes": {"name": "Galaxy A36/A56"}},
        ]}
    if method == "POST" and path == "/tests":
        url = (body or {}).get("data", {}).get("attributes", {}).get("url", "")
        if not urlparse(url).hostname:
            raise ApiError(400, {"errors": [{"code": "E40004", "title": "Invalid parameter",
                                             "detail": "Invalid URL: Invalid hostname url"}]})
        with _mock_lock:
            test_id = f"mock{len(_mock_tests) + 1:04d}"
            _mock_tests[test_id] = url
            _mock_credits -= 1
            left = _mock_credits
        return 202, {"data": {"type": "test", "id": test_id, "attributes": {"state": "queued"}},
                     "meta": {"credits_left": left}}
    if path.startswith("/tests/"):
        test_id = path.split("/")[2]
        url = _mock_tests.get(test_id, "https://mock/")
        rnd = random.Random(test_id)
        return 200, {"data": {"type": "report", "id": "R" + test_id, "links": {
            "report_url": f"https://gtmetrix.com/reports/{urlparse(url).netloc}/R{test_id}/"},
            "attributes": {
                "performance_score": rnd.randint(30, 95),
                "largest_contentful_paint": rnd.randint(800, 4000),
                "total_blocking_time": rnd.randint(50, 1500),
                "cumulative_layout_shift": round(rnd.uniform(0, 0.3), 3),
                "first_contentful_paint": rnd.randint(500, 2500),
                "speed_index": rnd.randint(1000, 5000),
                "time_to_interactive": rnd.randint(2000, 25000),
                "gtmetrix_grade": rnd.choice("ABCDE"),
                "structure_score": rnd.randint(50, 100),
                "time_to_first_byte": rnd.randint(100, 900),
                "onload_time": rnd.randint(1000, 6000),
                "fully_loaded_time": rnd.randint(2000, 12000),
                "page_bytes": rnd.randint(500_000, 5_000_000),
                "page_requests": rnd.randint(30, 200),
            }}}
    if path.startswith("/reports/") and binary:
        return 200, _MOCK_JPEG
    raise ApiError(404, {"errors": [{"code": "E40400", "title": f"mock: нет обработчика {method} {path}"}]})


def api(method, path, body=None, binary=False):
    if MOCK:
        return mock_api(method, path, body, binary)
    url = path if path.startswith("http") else BASE + path
    headers = {
        "Authorization": _auth_header(),
        "Accept": "application/vnd.api+json",
        # Cloudflare (error 1010) режет дефолтный "Python-urllib/3.x", поэтому представляемся явно.
        "User-Agent": os.environ.get("GTMETRIX_USER_AGENT", "gtmetrix-bench/1.0 (+curl-compatible)"),
    }
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/vnd.api+json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
            return resp.status, (raw if binary else json.loads(raw or b"{}"))
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"raw": raw[:300].decode("utf-8", "replace")}
        raise ApiError(e.code, payload) from None


def api_retry(method, path, body=None, binary=False, tries=6):
    """Повторяет запрос при лимитах (429) и временных сбоях (502/503, сеть)."""
    for i in range(1, tries + 1):
        try:
            return api(method, path, body, binary)
        except ApiError as e:
            if e.status in (429, 502, 503) and i < tries:
                time.sleep(min(10 * i, 45))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i < tries:
                time.sleep(5 * i)
                continue
            raise


# ----------------------------------------------------------------- resolving

def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def resolve_location():
    if cfg.LOCATION_ID:
        return str(cfg.LOCATION_ID), f"id={cfg.LOCATION_ID}"
    _, doc = api_retry("GET", "/locations")
    items = doc.get("data", [])
    needle = _norm(cfg.LOCATION_NAME)
    for it in items:
        hay = _norm(it.get("id", "") + json.dumps(it.get("attributes", {}), ensure_ascii=False))
        if needle in hay:
            name = it.get("attributes", {}).get("name", it["id"])
            return str(it["id"]), name
    names = ", ".join(f'{i["id"]}={i.get("attributes", {}).get("name", "?")}' for i in items)
    sys.exit(f'Локация "{cfg.LOCATION_NAME}" не найдена. Доступные: {names}\n'
             f"Впишите нужный ID в LOCATION_ID в config.py.")


def resolve_devices():
    _, doc = api_retry("GET", "/simulated-devices")
    items = doc.get("data", [])
    index = []
    for it in items:
        name = it.get("attributes", {}).get("name", "")
        index.append((it["id"], name, _norm(name) or _norm(it["id"]), _norm(it["id"])))
    resolved = []
    for dev in cfg.DEVICES:
        d = dict(dev)
        d["resolved_id"] = None
        d["resolved_name"] = None
        if dev.get("simulate_device"):
            d["resolved_id"] = dev["simulate_device"]
            d["resolved_name"] = next((n for i, n, _, _ in index if i == dev["simulate_device"]), "?")
        else:
            for cand in dev.get("match", []):
                c = _norm(cand)
                exact = [x for x in index if x[2] == c or x[3] == c]
                part = sorted((x for x in index if c in x[2] or c in x[3]), key=lambda x: len(x[2]))
                pick = (exact or part or [None])[0]
                if pick:
                    d["resolved_id"], d["resolved_name"] = pick[0], pick[1]
                    break
        resolved.append(d)
    return resolved


def device_params(dev: dict) -> dict:
    if dev["resolved_id"]:
        return {"simulate_device": dev["resolved_id"]}
    c = dev.get("custom")
    if not c:
        sys.exit(f'Устройство "{dev["label"]}" не найдено в GTmetrix и нет "custom" в config.py.')
    return dict(c)


# --------------------------------------------------------------------- jobs

# Задаются из командной строки в cmd_run.
AUTH_COOKIES: list = []
AUTH_MODES: tuple = (False,)
RELEASE = ""


def build_attrs(job: dict, loc_id: str) -> dict:
    attrs = {
        "url": job["url"],
        "location": loc_id,
        "report": "lighthouse",
        "retention": cfg.RETENTION,
    }
    if cfg.THROTTLE:
        attrs["throttle"] = cfg.THROTTLE
    if cfg.BROWSER_ID:
        attrs["browser"] = str(cfg.BROWSER_ID)
    attrs.update(device_params(job["dev"]))
    if job["auth"]:
        attrs["cookies"] = list(AUTH_COOKIES)
    return attrs


def redact(attrs: dict) -> dict:
    a = dict(attrs)
    if "cookies" in a:
        a["cookies"] = f"<скрыто: {len(a['cookies'])} шт.>"
    return a


def run_once(job: dict, loc_id: str, out_dir: Path, take_screens: bool) -> dict:
    global _credits_left
    attrs = build_attrs(job, loc_id)
    _, doc = api_retry(
        "POST", "/tests",
        {"data": {"type": "test", "attributes": attrs}},
        tries=30,
    )
    meta = doc.get("meta", {})
    if "credits_left" in meta:
        _credits_left = meta["credits_left"]
    test_id = doc["data"]["id"]

    deadline = time.time() + JOB_TIMEOUT
    while True:
        _, doc = api_retry("GET", f"/tests/{test_id}")
        d = doc["data"]
        if d.get("type") == "report":  # 303 -> отчёт готов
            report = d
            break
        st = d.get("attributes", {}).get("state")
        if st == "error":
            raise RuntimeError(d["attributes"].get("error", "ошибка теста"))
        if time.time() > deadline:
            raise RuntimeError("таймаут ожидания теста")
        time.sleep(POLL_SECONDS)

    a = report["attributes"]
    result = {
        "report_id": report["id"],
        "report_url": report.get("links", {}).get("report_url"),
        "test_id": test_id,
        "metrics": {k: a.get(k) for k, _, _ in METRICS},
        "extra": {k: a.get(k) for k in (
            "gtmetrix_grade", "structure_score", "time_to_first_byte",
            "onload_time", "fully_loaded_time", "page_bytes", "page_requests")},
    }
    if take_screens:
        try:
            _, img = api_retry("GET", f"/reports/{report['id']}/resources/screenshot.jpg", binary=True)
            # путь страницы в имени, чтобы скриншоты разных страниц одного домена не затирали друг друга
            u = urlparse(job["url"])
            page = (u.path.strip("/") + ("-" + u.query if u.query else "")) or ""
            slug = re.sub(r"[^a-z0-9]+", "-", f'{page}-{"auth" if job["auth"] else "noauth"}-{job["dev"]["label"]}'.lower()).strip("-")
            path = out_dir / "screenshots" / f'{slug}-run{job["n"]}.jpg'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(img)
            result["screenshot"] = str(path.relative_to(out_dir))
        except Exception as e:  # скриншот не критичен
            result["screenshot_error"] = str(e)
    return result


def run_job(job: dict, loc_id: str, out_dir: Path, take_screens: bool) -> dict:
    last = None
    for attempt in range(1, cfg.JOB_RETRIES + 2):
        try:
            res = run_once(job, loc_id, out_dir, take_screens)
            res["attempts"] = attempt
            return res
        except ApiError as e:
            if e.status == 402:  # кредиты кончились, повтор бессмысленен
                raise
            last = e
        except Exception as e:
            last = e
        log(f"   ! {job['dev']['label']} / {'auth' if job['auth'] else 'noauth'} / run {job['n']}: {last}")
    raise RuntimeError(str(last))


# --------------------------------------------------------------- aggregation

def fmt(kind: str, v) -> str:
    if v is None:
        return "—"
    if kind == "pct":
        return f"{round(v)}%"
    if kind == "cls":
        return f"{v:.2f}"
    return f"{round(v)}ms" if v < 1000 else f"{v / 1000:.1f}s"


def aggregate(runs: list) -> dict:
    out = {}
    for key, _, _ in METRICS:
        vals = [r["metrics"][key] for r in runs if r["metrics"].get(key) is not None]
        out[key] = sum(vals) / len(vals) if vals else None
    return out


def median_run(runs: list) -> dict:
    ordered = sorted(runs, key=lambda r: (r["metrics"].get("performance_score") is None,
                                          r["metrics"].get("performance_score") or 0))
    return ordered[len(ordered) // 2]


def build_rows(url: str, results: dict, runs_expected: int, today: str) -> list:
    rows = []
    for auth in AUTH_MODES:
        for dev in cfg.DEVICES:
            runs = results.get((url, auth, dev["label"]), [])
            if not runs:
                rows.append({"auth": auth, "dev": dev["label"], "empty": True})
                continue
            avg = aggregate(runs)
            rows.append({
                "date": today,
                "release": RELEASE,
                "auth": auth,
                "auth_label": "Authorized" if auth else "Non Authorized",
                "dev": dev["label"],
                "avg": avg,
                "n": len(runs),
                "expected": runs_expected,
                "report_url": median_run(runs).get("report_url"),
                "empty": False,
            })
    return rows


# ----------------------------------------------------------------- rendering

TH = "border:1px solid #d9dbe0;padding:8px 10px;background:#f0f1f3;text-align:left;font-weight:700;"
TD = "border:1px solid #d9dbe0;padding:8px 10px;text-align:left;"


def render_html(blocks: list, meta_line: str) -> str:
    parts = [
        '<!doctype html><html><head><meta charset="utf-8"><title>GTmetrix results</title></head>',
        '<body style="font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;font-size:14px;color:#1c1e21;">',
        f'<p style="color:#666;">{html.escape(meta_line)}</p>',
    ]
    for url, rows, expected in blocks:
        parts.append(f'<h3 style="margin:24px 0 8px;">{html.escape(url)}</h3>')
        parts.append('<table style="border-collapse:collapse;">')
        head = ["Date", "Release", "Auth Status", "Device"] + [m[1] for m in METRICS] + ["Report"]
        parts.append("<tr>" + "".join(f'<th style="{TH}">{html.escape(h)}</th>' for h in head) + "</tr>")
        partial = False
        for r in rows:
            if r.get("empty"):
                continue
            cells = [r["date"], r["release"], r["auth_label"], r["dev"]]
            tds = "".join(f'<td style="{TD}">{html.escape(c)}</td>' for c in cells)
            for key, _, kind in METRICS:
                text = fmt(kind, r["avg"][key])
                if r["n"] < r["expected"] and key == "performance_score":
                    text += " *"
                    partial = True
                style = TD + ("font-weight:700;" if kind == "pct" else "")
                tds += f'<td style="{style}">{html.escape(text)}</td>'
            if r["report_url"]:
                link = f'<a href="{html.escape(r["report_url"])}">Report</a>'
            else:
                link = "—"
            tds += f'<td style="{TD}">{link}</td>'
            parts.append(f"<tr>{tds}</tr>")
        parts.append("</table>")
        if partial:
            parts.append(f'<p style="color:#b45309;">* среднее по меньшему числу прогонов, чем {expected}: часть тестов упала.</p>')
    parts.append("</body></html>")
    return "\n".join(parts)


def render_text(rows: list) -> str:
    head = ["Auth Status", "Device"] + [m[1] for m in METRICS] + ["n"]
    table = [head]
    for r in rows:
        if r.get("empty"):
            table.append([("Authorized" if r["auth"] else "Non Authorized"), r["dev"]] + ["FAILED"] * len(METRICS) + ["0"])
            continue
        table.append([r["auth_label"], r["dev"]] + [fmt(k, r["avg"][key]) for key, _, k in METRICS] + [f'{r["n"]}/{r["expected"]}'])
    widths = [max(len(str(row[i])) for row in table) for i in range(len(head))]
    return "\n".join("  ".join(str(c).ljust(widths[i]) for i, c in enumerate(row)) for row in table)


# ------------------------------------------------------------------ commands

def need_key():
    if MOCK:
        log("MOCK: ответы GTmetrix подделаны, сеть и кредиты не используются.")
        return
    if not cfg.API_KEY:
        sys.exit("Нет API-ключа. Впишите его в файл .env (образец: .env.example) или выполните: export GTMETRIX_API_KEY=...")


def cmd_status(_args):
    need_key()
    _, doc = api_retry("GET", "/status")
    print(json.dumps(doc.get("data", doc), indent=2, ensure_ascii=False))


def cmd_locations(_args):
    need_key()
    _, doc = api_retry("GET", "/locations")
    for it in doc.get("data", []):
        print(it["id"], "-", json.dumps(it.get("attributes", {}), ensure_ascii=False)[:160])


def cmd_devices(_args):
    need_key()
    _, doc = api_retry("GET", "/simulated-devices")
    for it in doc.get("data", []):
        a = it.get("attributes", {})
        print(f'{it["id"]:<30} {a.get("name", ""):<32} {a.get("width", "")}x{a.get("height", "")} @{a.get("dppx", "")}')


def find_credits(doc) -> float | None:
    attrs = (doc.get("data") or {}).get("attributes", {})
    for k, v in attrs.items():
        if "credit" in k and isinstance(v, (int, float)):
            return float(v)
    return None


def cmd_run(args):
    global AUTH_COOKIES, AUTH_MODES, RELEASE
    need_key()
    runs_n = args.runs or cfg.RUNS
    bad = [u for u in args.urls if urlparse(u).scheme not in ("http", "https") or not urlparse(u).netloc]
    if bad:
        sys.exit(f"Не похоже на ссылку: {', '.join(bad)}. Нужен полный адрес, например https://site.com/")
    AUTH_COOKIES = [c.strip() for c in (args.cookie or []) if c.strip()]
    bad = [c for c in AUTH_COOKIES if "=" not in c]
    if bad:
        sys.exit(f'Кука должна быть в формате имя=значение, например --cookie "token=abc123". Получено: {bad[0][:20]}...')
    AUTH_MODES = (False, True) if AUTH_COOKIES else (False,)
    RELEASE = args.release

    loc_id, loc_name = resolve_location()
    devices = resolve_devices()
    log(f"Локация: {loc_name} (id {loc_id}) | Throttle: {cfg.THROTTLE} | Прогонов: {runs_n}")
    if not AUTH_COOKIES:
        log("Кука не передана (--cookie): авторизованные прогоны пропущены, только без авторизации.")
    for d in devices:
        if d["resolved_id"]:
            log(f'Устройство "{d["label"]}" -> {d["resolved_name"]} ({d["resolved_id"]})')
        else:
            log(f'Устройство "{d["label"]}" -> НЕ НАЙДЕНО в списке GTmetrix, ручная эмуляция: {d.get("custom")}')

    jobs = []
    for url in args.urls:
        for auth in AUTH_MODES:
            for dev in devices:
                for n in range(1, runs_n + 1):
                    jobs.append({"url": url, "auth": auth, "dev": dev, "n": n})
    need = len(jobs) * 1.0
    log(f"Тестов: {len(jobs)} (~{need:g} кредитов при Lighthouse-отчёте)")

    if args.dry_run:
        for j in jobs:
            log(f'  {j["url"]} | {"auth" if j["auth"] else "noauth"} | {j["dev"]["label"]} | run {j["n"]}: '
                f'{json.dumps(redact(build_attrs(j, loc_id)), ensure_ascii=False)}')
        log("Dry-run: ничего не запускалось.")
        return

    try:
        _, st = api_retry("GET", "/status")
        have = find_credits(st)
        if have is not None:
            log(f"Кредитов на счёте: {have:g}")
            if have < need:
                sys.exit(f"Не хватает кредитов: нужно ~{need:g}, есть {have:g}. Уменьшите --runs или подождите пополнения.")
    except ApiError as e:
        sys.exit(f"Проверка ключа не прошла: {e}")

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    root = Path(__file__).resolve().parent / "results"
    # results/<домен>/<дата-время>/ - ссылки с разных доменов раскладываются по своим папкам
    # двоеточие (порт) запрещено в именах папок Windows
    hosts = {url: urlparse(url).netloc.replace(":", "_") for url in args.urls}
    out_dirs = {h: root / h / stamp for h in set(hosts.values())}
    for d in out_dirs.values():
        d.mkdir(parents=True, exist_ok=True)

    results: dict = {}
    failures = []
    done = 0
    raw_runs = []
    with cf.ThreadPoolExecutor(max_workers=cfg.MAX_CONCURRENT) as ex:
        futs = {ex.submit(run_job, j, loc_id, out_dirs[hosts[j["url"]]], not args.no_screenshots): j for j in jobs}
        try:
            for fut in cf.as_completed(futs):
                j = futs[fut]
                done += 1
                tag = f'{"auth" if j["auth"] else "noauth"} | {j["dev"]["label"]} | run {j["n"]}'
                try:
                    res = fut.result()
                except ApiError as e:
                    if e.status == 402:
                        for f in futs:
                            f.cancel()
                        sys.exit("Закончились API-кредиты. Остановлено.")
                    failures.append((j["url"], tag, str(e)))
                    log(f"[{done}/{len(jobs)}] FAIL {tag}: {e}")
                    continue
                except Exception as e:
                    failures.append((j["url"], tag, str(e)))
                    log(f"[{done}/{len(jobs)}] FAIL {tag}: {e}")
                    continue
                m = res["metrics"]
                log(f'[{done}/{len(jobs)}] {tag}: PERF {fmt("pct", m["performance_score"])}  '
                    f'LCP {fmt("time", m["largest_contentful_paint"])}  TBT {fmt("time", m["total_blocking_time"])}')
                results.setdefault((j["url"], j["auth"], j["dev"]["label"]), []).append(res)
                raw_runs.append({"url": j["url"], "auth": j["auth"], "device": j["dev"]["label"],
                                 "device_resolved": j["dev"]["resolved_name"], "run": j["n"], **res})
        except KeyboardInterrupt:
            for f in futs:
                f.cancel()
            log("Прервано. Уже запущенные на стороне GTmetrix тесты дойдут до конца и спишут кредиты.")
            raise

    today = dt.datetime.now().strftime("%d.%m.%Y")
    meta_line = f"{loc_name} | {cfg.THROTTLE} (Kbps down/up/latency ms) | среднее по {runs_n} прогонам | ссылка Report - прогон с медианным PERF"
    html_paths = []
    for host, out_dir in sorted(out_dirs.items()):
        host_urls = [u for u in args.urls if hosts[u] == host]
        blocks = []
        csv_rows = []
        for url in host_urls:
            rows = build_rows(url, results, runs_n, today)
            blocks.append((url, rows, runs_n))
            log("\n" + url + "\n" + render_text(rows))
            for r in rows:
                if r.get("empty"):
                    continue
                csv_rows.append([url, r["date"], r["release"], r["auth_label"], r["dev"]] +
                                [fmt(k, r["avg"][key]) for key, _, k in METRICS] + [r["report_url"] or "", f'{r["n"]}/{r["expected"]}'])

        html_path = out_dir / "table.html"
        html_path.write_text(render_html(blocks, meta_line), encoding="utf-8")
        html_paths.append(html_path)

        with open(out_dir / "table.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["URL", "Date", "Release", "Auth Status", "Device"] + [m[1] for m in METRICS] + ["Report", "Runs ok"])
            w.writerows(csv_rows)

        safe_raw = {
            "generated": dt.datetime.now().isoformat(timespec="seconds"),
            "release": RELEASE,
            "location": {"id": loc_id, "name": loc_name},
            "throttle": cfg.THROTTLE,
            "runs": [r for r in raw_runs if hosts[r["url"]] == host],
            "failures": [(tag, err) for url, tag, err in failures if hosts[url] == host],
        }
        (out_dir / "raw.json").write_text(json.dumps(safe_raw, indent=2, ensure_ascii=False), encoding="utf-8")

    log("\nГотово:\n" + "\n".join(f"  {p}" for p in html_paths))
    if _credits_left is not None:
        log(f"Кредитов осталось: {_credits_left}")
    if failures:
        log(f"Упавших прогонов: {len(failures)} (подробности в raw.json). Среднее посчитано по успешным.")
    if not args.no_screenshots:
        log("Скриншоты каждого прогона: папка screenshots/ - проверьте на авторизованных, что страница реально залогинена.")
    if args.open:
        for html_path in html_paths:
            webbrowser.open(html_path.resolve().as_uri())  # macOS, Windows и Linux


def main():
    # Windows: при выводе в файл (> out.txt) по умолчанию cp1251, где нет части символов
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="GTmetrix benchmark")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("locations").set_defaults(fn=cmd_locations)
    sub.add_parser("devices").set_defaults(fn=cmd_devices)
    r = sub.add_parser("run")
    r.add_argument("urls", nargs="+")
    r.add_argument("--runs", type=int)
    r.add_argument("--cookie", action="append", metavar="ИМЯ=ЗНАЧЕНИЕ",
                   help="кука для авторизованных прогонов; можно указать несколько раз")
    r.add_argument("--release", default=cfg.RELEASE, help="версия релиза для отчёта")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--no-screenshots", action="store_true")
    r.add_argument("--open", action="store_true")
    r.set_defaults(fn=cmd_run)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
