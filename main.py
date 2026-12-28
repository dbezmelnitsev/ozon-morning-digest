"""Утренняя сводка по магазину: CSV → правила → (LLM → проверка) → Telegram.

Примеры:
  python main.py --dry-run            показать сводку в консоли, ничего не отправлять
  python main.py --dry-run --no-llm   то же, но без нейросети (шаблон)
  python main.py                      собрать и отправить в Telegram
  python main.py --chat-id            узнать chat_id после того, как написали боту
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 и ниже
    import tomli as tomllib

from dotenv import load_dotenv

from digest.analyze import build_stats, find_signals, shop_totals
from digest.data import DataError, load_products, load_sales
from digest.llm import LLMError, build_messages, build_payload, call_llm
from digest.render import render_template
from digest.telegram import TelegramError, find_chat_id, send
from digest.verify import check

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / "logs"


def log(entry: dict) -> None:
    """Каждый запуск оставляет след: что ушло в модель, что вернулось, прошла ли проверка.
    Без этого невозможно разобраться, почему однажды утром сводка была странной."""
    LOGS.mkdir(exist_ok=True)
    name = datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + ".json"
    (LOGS / name).write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")


def build_digest(sales: Path, products: Path, cfg: dict, use_llm: bool) -> tuple[str, dict]:
    rows, warnings = load_sales(sales)
    prods = load_products(products)
    day, stats, w2 = build_stats(rows, prods, cfg["shop"]["marketplace_fee"])
    warnings += w2
    signals = find_signals(stats, cfg)
    totals = shop_totals(rows, day)
    shop = cfg["shop"]["name"]
    template = render_template(day, shop, totals, signals, len(stats), warnings)

    entry: dict = {"date": day.isoformat(), "signals": len(signals), "mode": "template"}
    if not use_llm:
        return template, entry

    payload = build_payload(day, shop, totals, signals, len(stats), warnings)
    entry["payload"] = payload
    try:
        text, usage = call_llm(build_messages(payload), cfg["llm"])
    except LLMError as e:
        entry["llm_error"] = str(e)
        print(f"[!] LLM недоступна ({e}), отправляю шаблонную сводку", file=sys.stderr)
        return template, entry

    problems = check(text, payload, signals)
    entry.update({"llm_text": text, "usage": usage, "check": problems or "ok"})
    if problems:
        print("[!] Текст от LLM не прошел проверку, отправляю шаблон:\n  - " + "\n  - ".join(problems),
              file=sys.stderr)
        return template, entry
    entry["mode"] = "llm"
    return text, entry


def main() -> int:
    p = argparse.ArgumentParser(description="Утренняя сводка по магазину на маркетплейсе")
    p.add_argument("--sales", default=ROOT / "data" / "sales.csv", type=Path)
    p.add_argument("--products", default=ROOT / "data" / "products.csv", type=Path)
    p.add_argument("--config", default=ROOT / "config.toml", type=Path)
    p.add_argument("--dry-run", action="store_true", help="не отправлять, только показать")
    p.add_argument("--no-llm", action="store_true", help="без нейросети, шаблон")
    p.add_argument("--chat-id", action="store_true", help="показать chat_id из последних сообщений боту")
    args = p.parse_args()

    load_dotenv(ROOT / ".env")
    if args.chat_id:
        print(find_chat_id())
        return 0

    cfg = tomllib.loads(args.config.read_text(encoding="utf-8"))
    use_llm = cfg["llm"]["enabled"] and not args.no_llm
    try:
        text, entry = build_digest(args.sales, args.products, cfg, use_llm)
    except DataError as e:
        print(f"[x] Ошибка в данных: {e}", file=sys.stderr)
        return 1

    print(text)
    print(f"\n[i] режим: {entry['mode']}, сигналов: {entry['signals']}", file=sys.stderr)
    if not args.dry_run:
        try:
            send(text)
            entry["sent"] = True
            print("[✓] Отправлено в Telegram", file=sys.stderr)
        except TelegramError as e:
            entry["send_error"] = str(e)
            print(f"[x] {e}", file=sys.stderr)
            log(entry)
            return 2
    log(entry)
    return 0


if __name__ == "__main__":
    sys.exit(main())
