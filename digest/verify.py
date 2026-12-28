"""Проверка текста от LLM перед отправкой менеджеру.

Модель может ошибиться тремя способами, и каждый ловится кодом, а не "на глаз":
1. придумать цифру, которой нет в данных (или переврать существующую);
2. упомянуть товар, которого нет, или перепутать артикул;
3. пропустить срочную проблему.
Плюс технические вещи: разметка, которую не примет Telegram, и слишком длинный текст.
Если хоть что-то не так, отправляется шаблонная сводка, а причина пишется в лог.
"""
from __future__ import annotations

import re

from .analyze import CRITICAL, Signal

NUM_RE = re.compile(r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?")
SKU_RE = re.compile(r"\b[A-Z]{2,}-\d{1,3}\b")
TAG_RE = re.compile(r"</?([a-zA-Z]+)[^>]*>")
ALLOWED_TAGS = {"b", "i"}
MAX_LEN = 3000  # у Telegram лимит 4096; длиннее менеджер все равно не дочитает


def _norm(token: str) -> str:
    t = re.sub(r"[ \u00a0\u202f]", "", token).replace(",", ".")
    if "." in t:
        t = t.rstrip("0").rstrip(".")
    return t


def numbers_in(text: str) -> list[str]:
    return [_norm(m.group()) for m in NUM_RE.finditer(text)]


def allowed_numbers(payload: dict) -> set[str]:
    """Все числа, которые модель имеет право написать: они есть во входных данных."""
    chunks: list[str] = [payload["дата"], str(payload["всего_товаров"]),
                         str(payload["товаров_без_сигналов"]), str(len(payload["сигналы"]))]
    chunks += list(payload["итоги_магазина"].values())
    for s in payload["сигналы"]:
        chunks += list(s["факты"].values())
    chunks += payload.get("проблемы_с_данными", [])
    allowed = {n for c in chunks for n in numbers_in(c)}
    return allowed


def check(text: str, payload: dict, signals: list[Signal]) -> list[str]:
    problems: list[str] = []
    if not text.strip():
        return ["пустой ответ"]
    if len(text) > MAX_LEN:
        problems.append(f"слишком длинно: {len(text)} символов")

    # Цифры внутри названий и артикулов ("Набор кружек 4 шт", "MUG-12") не считаются фактами,
    # иначе модель могла бы "легализовать" выдуманные 12% через артикул MUG-12
    plain = text
    for s in sorted(payload["сигналы"], key=lambda x: -len(x["товар"])):
        plain = plain.replace(s["товар"], " ")
    plain = SKU_RE.sub(" ", plain)
    allowed = allowed_numbers(payload)
    invented = sorted({n for n in numbers_in(plain) if n not in allowed})
    if invented:
        problems.append("числа, которых нет в данных: " + ", ".join(invented))

    known_skus = {s["sku"] for s in payload["сигналы"]}
    unknown = sorted(set(SKU_RE.findall(text)) - known_skus)
    if unknown:
        problems.append("неизвестные артикулы: " + ", ".join(unknown))

    for s in signals:
        if s.severity == CRITICAL and s.sku not in text and s.name not in text:
            problems.append(f"пропущена срочная проблема: {s.sku} ({s.title})")

    tags = [t.lower() for t in TAG_RE.findall(text)]
    bad = sorted(set(tags) - ALLOWED_TAGS)
    if bad:
        problems.append("неподдерживаемая разметка: " + ", ".join(bad))
    for tag in ALLOWED_TAGS:
        if text.count(f"<{tag}>") != text.count(f"</{tag}>"):
            problems.append(f"незакрытый тег <{tag}>")
    return problems
