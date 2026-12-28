"""Сводка без нейросети. Используется в двух случаях: когда LLM выключена
и когда текст от LLM не прошел проверку. Менеджер получит сводку в любом случае."""
from __future__ import annotations

from datetime import date
from html import escape

from .analyze import CRITICAL, GOOD, WARNING, ShopTotals, Signal
from .fmt import money, pct

MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря"]
HEADERS = {CRITICAL: "🔴 Срочно", WARNING: "🟡 Обратить внимание", GOOD: "🟢 Хорошие новости"}


def human_date(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]}"


def totals_facts(t: ShopTotals) -> dict[str, str]:
    facts = {"выручка": money(t.revenue), "заказы": f"{t.orders} шт"}
    if t.revenue_prev_avg:
        facts["выручка к среднему"] = pct(t.revenue / t.revenue_prev_avg - 1, sign=True)
    if t.ad_share is not None:
        facts["ДРР магазина"] = pct(t.ad_share)
    return facts


def group_by_sku(signals: list[Signal]) -> list[tuple[Signal, list[Signal]]]:
    """Один товар может дать несколько сигналов. В сводке это одна строка, иначе шумно."""
    groups: dict[str, list[Signal]] = {}
    for s in signals:
        groups.setdefault(s.sku, []).append(s)
    return [(items[0], items) for items in groups.values()]


def render_template(day: date, shop: str, totals: ShopTotals, signals: list[Signal],
                    total_skus: int, warnings: list[str]) -> str:
    tf = totals_facts(totals)
    lines = [f"<b>Утренняя сводка, {human_date(day)}</b>", escape(shop), ""]
    summary = f"Выручка {tf['выручка']}"
    if "выручка к среднему" in tf:
        summary += f" ({tf['выручка к среднему']} к среднему)"
    summary += f", заказов {tf['заказы']}"
    if "ДРР магазина" in tf:
        summary += f", ДРР {tf['ДРР магазина']}"
    lines += [summary, ""]

    groups = group_by_sku(signals)
    flagged = {g[0].sku for g in groups}
    for sev in (CRITICAL, WARNING, GOOD):
        part = [g for g in groups if g[0].severity == sev]
        if not part:
            continue
        lines.append(f"<b>{HEADERS[sev]}</b>")
        for main, items in part:
            problems = "; ".join(f"{i.title}: " + ", ".join(f"{k} {v}" for k, v in i.facts.items())
                                 for i in items)
            actions = "; ".join(dict.fromkeys(i.action for i in items))
            lines.append(f"• <b>{escape(main.name)}</b> ({main.sku})\n  {escape(problems)}\n  → {escape(actions)}")
        lines.append("")

    ok = total_skus - len(flagged)
    if not signals:
        lines.append("Все товары в норме, срочных дел нет.")
    elif ok > 0:
        lines.append(f"Остальные товары ({ok}) в норме.")
    if warnings:
        lines += ["", "<i>Проблемы с данными:</i>"] + [f"<i>• {escape(w)}</i>" for w in warnings]
    return "\n".join(lines).strip()
