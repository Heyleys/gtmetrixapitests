#!/usr/bin/env python3
"""
Берёт данные готового отчёта (results/<время>/raw.json) и печатает блок строк
для HTML-странички. GTmetrix не вызывается, кредиты не тратятся.

  python3 export_block.py                     последний отчёт (results/<домен>/<время>/raw.json)
  python3 export_block.py --domain site.com
  python3 export_block.py results/site.com/20260101-120000
  python3 export_block.py --url https://site/  если в отчёте несколько ссылок
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORDER = [(False, "iPhone 13 Pro Max \\\\ 14"), (False, "Galaxy A36\\\\A56"),
         (True, "iPhone 13 Pro Max \\\\ 14"), (True, "Galaxy A36\\\\A56")]


def avg(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def sec(ms):
    return "null" if ms is None else f"{round(ms / 1000, 1):.1f}"


def tbt(ms):
    # как в вашем образце: до секунды - целые мс, дальше секунды с одним знаком
    if ms is None:
        return "null"
    return str(round(ms)) if ms < 1000 else f"{ms / 1000:.1f}"


def latest_dir(root, domain):
    pattern = f"{domain.replace(':', '_')}/*/raw.json" if domain else "*/*/raw.json"
    files = sorted(root.glob(pattern), key=lambda p: p.parent.name)
    if not files:
        sys.exit(f"Нет ни одного {root.name}/{pattern}")
    return files[-1].parent


def main():
    # Windows: при выводе в файл (> out.txt) по умолчанию cp1251, где нет части символов
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("dir", nargs="?")
    ap.add_argument("--url")
    ap.add_argument("--domain", help="взять последний отчёт этого домена")
    ap.add_argument("--root", default=str(HERE / "results"))
    args = ap.parse_args()

    d = Path(args.dir) if args.dir else latest_dir(Path(args.root), args.domain)
    raw = json.loads((d / "raw.json").read_text(encoding="utf-8"))
    runs = raw["runs"]
    urls = sorted({r["url"] for r in runs})
    if args.url:
        urls = [args.url]
    elif len(urls) > 1:
        sys.exit("В отчёте несколько ссылок, укажите --url: " + ", ".join(urls))
    runs = [r for r in runs if r["url"] == urls[0]]

    date = dt.datetime.fromisoformat(raw["generated"]).strftime("%d.%m.%Y")
    print(f"// {d.name} | {urls[0]} | {sum(1 for _ in runs)} прогонов", file=sys.stderr)

    lines = []
    for auth, label in ORDER:
        label_py = label.replace("\\\\", "\\")
        grp = [r for r in runs if r["auth"] == auth and r["device"] == label_py]
        if not grp:
            print(f"// нет данных: {'auth' if auth else 'noauth'} / {label_py}", file=sys.stderr)
            continue
        m = lambda k: avg([r["metrics"].get(k) for r in grp])
        perf = m("performance_score")
        cls = m("cumulative_layout_shift")
        lines.append(
            f'  {{ date: "{date}", release: "{raw["release"]}", '
            f'auth: "{"Authorized" if auth else "Non Authorized"}", device: "{label}", '
            f'perf: {round(perf) if perf is not None else "null"}, lcp: {sec(m("largest_contentful_paint"))}, '
            f'tbt: {tbt(m("total_blocking_time"))}, cls: {f"{cls:.2f}" if cls is not None else "null"}, '
            f'fcp: {sec(m("first_contentful_paint"))}, si: {sec(m("speed_index"))}, '
            f'tti: {sec(m("time_to_interactive"))} }}')
    print(",\n".join(lines))


if __name__ == "__main__":
    main()
