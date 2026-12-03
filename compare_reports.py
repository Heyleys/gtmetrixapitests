#!/usr/bin/env python3
"""
Сравнение двух готовых отчётов (старый -> новый) в формате для Slack.
GTmetrix не вызывается, кредиты не тратятся.

  python3 compare_reports.py results/<домен>/<новый> results/<домен>/<старый>
  python3 compare_reports.py NEW OLD --url https://site/   если в отчёте несколько ссылок
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

from export_block import avg

GROUPS = [(False, "iPhone 13 Pro Max \\ 14", "iPhone 13 Pro Max/14"),
          (False, "Galaxy A36\\A56", "Galaxy A36/A56"),
          (True, "iPhone 13 Pro Max \\ 14", "iPhone 13 Pro Max/14"),
          (True, "Galaxy A36\\A56", "Galaxy A36/A56")]
# (поле, название, больше = лучше)
METRICS = [("performance_score", "PERF", True), ("largest_contentful_paint", "LCP", False),
           ("total_blocking_time", "TBT", False), ("cumulative_layout_shift", "CLS", False)]


def load(path, url):
    raw = json.loads((Path(path) / "raw.json").read_text(encoding="utf-8"))
    urls = sorted({r["url"] for r in raw["runs"]})
    if url:
        urls = [url]
    elif len(urls) > 1:
        sys.exit(f"В {path} несколько ссылок, укажите --url: " + ", ".join(urls))
    runs = [r for r in raw["runs"] if r["url"] == urls[0]]
    if not runs:
        sys.exit(f"В {path} нет данных для {urls[0]}")
    data = {}
    for auth, label, _ in GROUPS:
        grp = [r for r in runs if r["auth"] == auth and r["device"] == label.replace("\\\\", "\\")]
        if grp:
            data[(auth, label)] = {k: avg([r["metrics"].get(k) for r in grp]) for k, _, _ in METRICS}
    date = dt.datetime.fromisoformat(raw["generated"]).strftime("%d.%m.%Y")
    return {"release": raw["release"], "date": date, "url": urls[0], "data": data}


def fmt(key, v):
    if key == "performance_score":
        return f"{round(v)}%"
    if key == "cumulative_layout_shift":
        return f"{v:.2f}"
    return f"{round(v)}ms" if v < 1000 else f"{v / 1000:.1f}s"


def change(old, new):
    return None if not old else (new - old) / old * 100


def icon(pct, higher_better):
    if pct is None or round(pct, 1) == 0:
        return ":white_circle:"
    return ":large_green_circle:" if (pct > 0) == higher_better else ":red_circle:"


def rng(vals, suffix=""):
    lo, hi = min(vals), max(vals)
    return f"{lo:.0f}{suffix}" if round(lo) == round(hi) else f"{lo:.0f}…{hi:.0f}{suffix}"


def summary(rel, changes):
    """changes: {ключ метрики: [(old, new, pct), ...]} по всем срезам."""
    names = {k: n for k, n, _ in METRICS}
    better = {k: h for k, _, h in METRICS}
    improved, worsened, mixed = [], [], []
    for k, rows in changes.items():
        pcts = [p for _, _, p in rows if p is not None]
        if not pcts:
            continue
        good = [(p > 0) == better[k] and round(p, 1) != 0 for p in pcts]
        (improved if all(good) else worsened if not any(good) else mixed).append(k)

    def span(k):
        ps = [abs(p) for _, _, p in changes[k] if p is not None]
        return f"{rng(ps, '%')}"

    def signed(k):
        ps = [p for _, _, p in changes[k] if p is not None]
        return f"{rng(ps, '%')}" if all(p >= 0 for p in ps) else rng(ps, "%")

    n = len(next(iter(changes.values())))
    parts = []
    if improved:
        improved.sort(key=lambda k: -sum(abs(p) for _, _, p in changes[k] if p is not None))
        top = improved[0]
        olds = [o for o, _, _ in changes[top]]
        news = [x for _, x, _ in changes[top]]
        f = lambda vals: "–".join(sorted({fmt(top, v) for v in (min(vals), max(vals))}, key=lambda s: float(s.rstrip("%sm")))) \
            if top != "performance_score" else rng(vals, "%")
        parts.append(f"{names[top]} — найбільше покращення релізу {rel}: зміна з {f(olds)} до {f(news)} "
                     f"на всіх {n} зрізах ({signed(top)}).")
        others = improved[1:]
        if others:
            parts.append(" ".join(f"{names[k]} теж покращився ({signed(k)})." for k in others))
    if worsened:
        parts.append(("Погіршилась" if len(worsened) == 1 else "Погіршились") + " метрик" +
                     ("а" if len(worsened) == 1 else "и") + ": " +
                     ", ".join(f"{names[k]} ({signed(k)})" for k in worsened) + ".")
    if mixed:
        parts.append("Неоднозначна динаміка: " + ", ".join(names[k] for k in mixed) + ".")
    return " ".join(parts)


def main():
    # Windows: при выводе в файл (> out.txt) по умолчанию cp1251, где нет части символов
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("new")
    ap.add_argument("old")
    ap.add_argument("--url")
    args = ap.parse_args()

    new, old = load(args.new, args.url), load(args.old, args.url)
    if urlparse(new["url"]).netloc != urlparse(old["url"]).netloc:
        sys.exit(f'Разные домены: {new["url"]} и {old["url"]}')
    host = urlparse(new["url"]).netloc

    out = [f'Порівняння: {old["release"]} ({old["date"]}) → {new["release"]} ({new["date"]}) — {host}']
    changes = {k: [] for k, _, _ in METRICS}
    for auth, label, shown in GROUPS:
        key = (auth, label)
        if key not in new["data"] or key not in old["data"]:
            print(f'// пропущено: нет данных {"Auth" if auth else "Non-Auth"} / {shown}', file=sys.stderr)
            continue
        out.append("")
        out.append(f'{":closed_lock_with_key: Auth" if auth else ":bust_in_silhouette: Non-Auth"} — {shown}')
        for k, name, higher in METRICS:
            o, n = old["data"][key][k], new["data"][key][k]
            if o is None or n is None:
                out.append(f"• {name}: —")
                continue
            p = change(o, n)
            changes[k].append((o, n, p))
            ptxt = "n/a" if p is None else f"{p:+.1f}%"
            out.append(f"• {name}: {fmt(k, o)} → {fmt(k, n)} ({ptxt}) {icon(p, higher)}")
    if any(changes.values()):
        changes = {k: v for k, v in changes.items() if v}
        out += ["", ":chart_with_upwards_trend: Загальна динаміка", summary(new["release"], changes)]
    print("\n".join(out))


if __name__ == "__main__":
    main()
