"""Вызов LLM через любой OpenAI-совместимый API (OpenAI, DeepSeek, OpenRouter).

Без SDK, одним HTTP-запросом: меньше зависимостей, проще поменять провайдера.
"""
from __future__ import annotations

import json
import os
import time
from datetime import date
from pathlib import Path

import requests

from .analyze import ShopTotals, Signal
from .render import human_date, totals_facts

PROMPTS = Path(__file__).resolve().parent.parent / "prompts"


class LLMError(Exception):
    pass


def build_payload(day: date, shop: str, totals: ShopTotals, signals: list[Signal], total_skus: int,
                  warnings: list[str]) -> dict:
    """То, что видит модель. Только готовые факты, никаких сырых таблиц."""
    return {
        "дата": human_date(day),
        "магазин": shop,
        "итоги_магазина": totals_facts(totals),
        "всего_товаров": total_skus,
        "товаров_без_сигналов": total_skus - len({s.sku for s in signals}),
        "сигналы": [
            {"важность": s.severity, "sku": s.sku, "товар": s.name, "проблема": s.title,
             "факты": s.facts, "рекомендация": s.action}
            for s in signals
        ],
        "проблемы_с_данными": warnings,
    }


def build_messages(payload: dict) -> list[dict]:
    system = (PROMPTS / "system.md").read_text(encoding="utf-8")
    user_tpl = (PROMPTS / "user.md").read_text(encoding="utf-8")
    user = user_tpl.replace("{{DATA}}", json.dumps(payload, ensure_ascii=False, indent=2))
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _pick_model(base: str, key: str) -> str:
    """Если модель не задана или устарела, берем самую быструю доступную у провайдера.
    Имена моделей меняются каждые несколько месяцев, а сводка должна приходить и через полгода."""
    try:
        r = requests.get(f"{base.rstrip('/')}/models", headers={"Authorization": f"Bearer {key}"}, timeout=30)
        ids = [m["id"].split("/")[-1] for m in r.json().get("data", [])]
    except (requests.RequestException, ValueError, KeyError) as e:
        raise LLMError(f"не удалось получить список моделей: {e}") from e
    for prefer in ("flash-lite", "flash", "mini", "chat"):
        cands = sorted([i for i in ids if prefer in i and "image" not in i and "tts" not in i
                        and "audio" not in i and "live" not in i and "embedding" not in i], reverse=True)
        if cands:
            return cands[0]
    if ids:
        return ids[0]
    raise LLMError("провайдер не вернул ни одной модели")


def _request(base: str, key: str, model: str, messages: list[dict], cfg: dict, timeout: int):
    body = {"model": model, "messages": messages,
            "temperature": cfg["temperature"], "max_tokens": cfg["max_tokens"]}
    if "generativelanguage" in base:
        body["reasoning_effort"] = "low"  # у Gemini думание включено всегда, для сводки хватает минимума
    try:
        return requests.post(f"{base.rstrip('/')}/chat/completions",
                             headers={"Authorization": f"Bearer {key}"}, json=body, timeout=timeout)
    except requests.RequestException as e:
        raise LLMError(f"сеть: {e}") from e


def call_llm(messages: list[dict], cfg: dict, timeout: int = 90) -> tuple[str, dict]:
    key = os.getenv("LLM_API_KEY")
    if not key:
        raise LLMError("нет LLM_API_KEY в .env")
    base = os.getenv("LLM_BASE_URL") or cfg["base_url"]
    model = os.getenv("LLM_MODEL") or cfg["model"]
    if model == "auto":
        model = _pick_model(base, key)
    resp = _request(base, key, model, messages, cfg, timeout)
    for wait in (5, 15, 30):  # 429/5xx у провайдера обычно временные
        if resp.status_code not in (429, 500, 502, 503, 504):
            break
        time.sleep(wait)
        resp = _request(base, key, model, messages, cfg, timeout)
    if resp.status_code in (400, 404) and "model" in resp.text.lower():
        model = _pick_model(base, key)
        resp = _request(base, key, model, messages, cfg, timeout)
    if resp.status_code != 200:
        raise LLMError(f"API ответил {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    text = (data["choices"][0]["message"].get("content") or "").strip()
    usage = data.get("usage", {})
    usage["model"] = model
    return text, usage
