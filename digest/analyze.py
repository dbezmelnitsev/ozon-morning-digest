"""Расчет показателей и сигналов. Здесь нет ни одного вызова нейросети.

Главное решение проекта: все цифры считает код, а LLM получает уже готовые факты.
Модель хорошо пишет текст и расставляет акценты, но плохо и непредсказуемо считает,
поэтому арифметику ей не доверяю.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .data import DayRow, Product
from .fmt import days, money, pct

# Порядок важности в сводке
CRITICAL, WARNING, GOOD = "critical", "warning", "good"
SEVERITY_ORDER = {CRITICAL: 0, WARNING: 1, GOOD: 2}


@dataclass
class SkuStats:
    sku: str
    name: str
    today: DayRow
    prev_avg_orders: float | None      # среднее заказов за предыдущие дни
    avg_orders: float                  # средние заказы за все дни окна, для запаса
    ad_share: float | None             # реклама / выручка за сегодня
    stock_days: float | None           # на сколько дней хватит остатка
    margin: float                      # маржа за день после комиссии, себестоимости и рекламы
    margin_before_ads: float


@dataclass
class Signal:
    sku: str
    name: str
    kind: str          # stock_out, ad_share, ad_no_orders, drop, growth, overstock
    severity: str
    title: str         # короткое имя проблемы для человека
    facts: dict[str, str]   # уже отформатированные цифры: только их можно упоминать в тексте
    action: str        # что предлагаю сделать
    score: float = 0.0  # для сортировки внутри одного уровня: чем больше, тем выше
    extra: dict = field(default_factory=dict)


def build_stats(rows: list[DayRow], products: dict[str, Product], fee: float) -> tuple[date, list[SkuStats], list[str]]:
    warnings: list[str] = []
    report_day = max(r.day for r in rows)
    by_sku: dict[str, list[DayRow]] = {}
    for r in rows:
        by_sku.setdefault(r.sku, []).append(r)

    stats: list[SkuStats] = []
    for sku, items in sorted(by_sku.items()):
        items.sort(key=lambda r: r.day)
        today = items[-1]
        if today.day != report_day:
            warnings.append(f"{sku}: нет данных за {report_day:%d.%m}, товар не разобран")
            continue
        product = products.get(sku)
        if product is None:
            warnings.append(f"{sku}: нет в справочнике товаров, маржа не посчитана")
            product = Product(sku, sku, "", 0.0)

        prev = items[:-1]
        prev_avg = sum(r.orders for r in prev) / len(prev) if prev else None
        avg = sum(r.orders for r in items) / len(items)
        ad_share = today.ad_spend / today.revenue if today.revenue else None
        stock_days = today.stock / avg if avg > 0 else None
        before_ads = today.revenue * (1 - fee) - product.unit_cost * today.orders
        stats.append(SkuStats(sku, product.name, today, prev_avg, avg, ad_share, stock_days,
                              before_ads - today.ad_spend, before_ads))
    return report_day, stats, warnings


def find_signals(stats: list[SkuStats], cfg: dict) -> list[Signal]:
    r = cfg["rules"]
    out: list[Signal] = []
    for s in stats:
        t = s.today

        # 1. Остаток скоро закончится. Самое дорогое: без товара карточка теряет позиции в выдаче
        if s.stock_days is not None and s.stock_days < r["stock_days_warn"]:
            crit = s.stock_days < r["stock_days_critical"]
            out.append(Signal(
                s.sku, s.name, "stock_out", CRITICAL if crit else WARNING,
                "заканчивается остаток",
                {"остаток": f"{t.stock} шт", "запас": days(s.stock_days),
                 "продажи в день": f"{s.avg_orders:.0f} шт"},
                "срочно заказать поставку и не разгонять рекламу, пока не приедет товар" if crit
                else "запланировать поставку на эту неделю",
                score=(100 if crit else 10) - s.stock_days))

        # 2. Реклама есть, заказов нет: деньги уходят впустую
        if t.orders == 0 and t.ad_spend >= r["zero_orders_min_ad"]:
            out.append(Signal(
                s.sku, s.name, "ad_no_orders", CRITICAL,
                "реклама без заказов",
                {"реклама": money(t.ad_spend), "заказы": "0"},
                "остановить рекламу и проверить карточку: цену, фото, отзывы, наличие",
                score=50 + t.ad_spend / 1000))
        # 3. Реклама съедает маржу
        elif s.ad_share is not None and s.ad_share > r["ad_share_warn"]:
            losing = s.margin < 0
            facts = {"ДРР": pct(s.ad_share), "реклама": money(t.ad_spend), "выручка": money(t.revenue)}
            if losing:
                facts["маржа за день"] = money(s.margin)
            out.append(Signal(
                s.sku, s.name, "ad_share", CRITICAL if losing else WARNING,
                "реклама съедает маржу" if not losing else "товар в минусе из-за рекламы",
                facts,
                "снизить ставки или отключить слабые кампании" if not losing
                else "снизить ставки сегодня: каждая продажа сейчас в убыток",
                score=(40 if losing else 0) + s.ad_share * 10))

        # 4. Заметное падение заказов
        if s.prev_avg_orders and s.prev_avg_orders >= r["drop_min_base_orders"]:
            change = t.orders / s.prev_avg_orders - 1
            if change <= -r["drop_share"]:
                out.append(Signal(
                    s.sku, s.name, "drop", WARNING, "просели заказы",
                    {"заказы сегодня": f"{t.orders} шт", "обычно": f"{s.prev_avg_orders:.0f} шт",
                     "изменение": pct(change, sign=True)},
                    "проверить цену конкурентов, позицию в поиске и не закончилась ли акция",
                    score=-change * 10))
            elif change >= r["growth_share"]:
                out.append(Signal(
                    s.sku, s.name, "growth", GOOD, "растут заказы",
                    {"заказы сегодня": f"{t.orders} шт", "обычно": f"{s.prev_avg_orders:.0f} шт",
                     "изменение": pct(change, sign=True),
                     "запас": days(s.stock_days) if s.stock_days else "нет данных"},
                    "понять причину роста и проверить, хватит ли остатка",
                    score=change))

        # 5. Затоваривание: деньги заморожены в товаре, а Ozon берет плату за хранение
        if s.stock_days is not None and s.stock_days > r["overstock_days"]:
            out.append(Signal(
                s.sku, s.name, "overstock", WARNING, "товар залежался",
                {"остаток": f"{t.stock} шт", "запас": days(s.stock_days)},
                "не дозаказывать, подумать про акцию или скидку",
                score=0.1))  # ниже других предупреждений: это не горит

    out.sort(key=lambda x: (SEVERITY_ORDER[x.severity], -x.score))
    return out


@dataclass
class ShopTotals:
    revenue: float
    revenue_prev_avg: float | None
    ad_spend: float
    ad_share: float | None
    orders: int


def shop_totals(rows: list[DayRow], report_day: date) -> ShopTotals:
    today = [r for r in rows if r.day == report_day]
    prev_days = sorted({r.day for r in rows if r.day < report_day})
    rev = sum(r.revenue for r in today)
    ad = sum(r.ad_spend for r in today)
    prev_avg = None
    if prev_days:
        prev_avg = sum(r.revenue for r in rows if r.day in prev_days) / len(prev_days)
    return ShopTotals(rev, prev_avg, ad, ad / rev if rev else None, sum(r.orders for r in today))
