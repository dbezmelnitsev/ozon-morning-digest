"""Прогон LLM на нескольких сценариях: сколько раз из N модель пишет сводку, которая проходит проверку.

Запуск (нужен LLM_API_KEY в .env):
  python scripts/eval_llm.py --runs 5

Результаты: examples/llm_runs/<сценарий>_<номер>.txt и сводная таблица в консоли.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

from dotenv import load_dotenv

from digest.analyze import build_stats, find_signals, shop_totals
from digest.data import load_products, load_sales
from digest.llm import LLMError, build_messages, build_payload, call_llm
from digest.verify import check

SCENARIOS = {
    "main": ROOT / "data" / "sales.csv",                 # много разных проблем
    "quiet": ROOT / "data" / "scenarios" / "quiet.csv",   # почти все в норме: не должна паниковать
    "broken": ROOT / "data" / "scenarios" / "broken.csv",  # грязные данные: должна предупредить
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=5)
    args = ap.parse_args()
    load_dotenv(ROOT / ".env")
    cfg = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
    out_dir = ROOT / "examples" / "llm_runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    products = load_products(ROOT / "data" / "products.csv")

    total_ok = total = 0
    tokens = 0
    errors = 0
    for name, path in SCENARIOS.items():
        rows, w = load_sales(path)
        day, stats, w2 = build_stats(rows, products, cfg["shop"]["marketplace_fee"])
        signals = find_signals(stats, cfg)
        payload = build_payload(day, cfg["shop"]["name"], shop_totals(rows, day), signals, len(stats), w + w2)
        messages = build_messages(payload)
        ok = 0
        done = 0
        for i in range(1, args.runs + 1):
            try:
                text, usage = call_llm(messages, cfg["llm"])
            except LLMError as e:
                print(f"{name} #{i}: сбой API, не считается: {str(e)[:120]}")
                errors += 1
                continue
            tokens += usage.get("total_tokens", 0)
            problems = check(text, payload, signals)
            ok += not problems
            done += 1
            verdict = "OK" if not problems else "НЕ ПРОШЛО: " + "; ".join(problems)
            (out_dir / f"{name}_{i}.txt").write_text(f"{verdict}\n\n{text}\n", encoding="utf-8")
            print(f"{name} #{i}: {verdict}")
        print(f"== {name}: {ok}/{done} прошли проверку\n")
        total_ok += ok
        total += done
    pct = f"{total_ok / total:.0%}" if total else "-"
    print(f"ИТОГО: {total_ok}/{total} ({pct}), токенов: {tokens}, сбоев API: {errors}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
