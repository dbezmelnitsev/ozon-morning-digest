"""Проверка ответа LLM на примерах. Беру реальные сигналы из data/ и подсовываю верификатору
хороший текст и тексты с типичными ошибками модели. Каждая ошибка должна быть поймана."""
from pathlib import Path

import pytest

from digest.analyze import build_stats, find_signals, shop_totals
from digest.data import load_products, load_sales
from digest.llm import build_payload
from digest.render import render_template
from digest.verify import check

ROOT = Path(__file__).resolve().parent.parent
CFG = {"rules": {"ad_share_warn": 0.15, "stock_days_warn": 7, "stock_days_critical": 3,
                 "drop_share": 0.30, "drop_min_base_orders": 5, "growth_share": 0.40,
                 "zero_orders_min_ad": 500, "overstock_days": 60}}


@pytest.fixture(scope="module")
def ctx():
    rows, w = load_sales(ROOT / "data" / "sales.csv")
    day, stats, w2 = build_stats(rows, load_products(ROOT / "data" / "products.csv"), 0.2)
    signals = find_signals(stats, CFG)
    totals = shop_totals(rows, day)
    payload = build_payload(day, "Магазин", totals, signals, len(stats), w + w2)
    template = render_template(day, "Магазин", totals, signals, len(stats), w + w2)
    return payload, signals, template


GOOD = """<b>Утренняя сводка, 26 декабря</b>
Выручка 186 010 ₽, заказов 274 шт, ДРР 9%.

<b>🔴 Срочно</b>
• <b>Подушка ортопедическая</b> (PILLOW-07): остаток 19 шт, запас меньше суток → срочно заказать поставку
• <b>Ваза керамическая</b> (VASE-04): реклама 1 250 ₽ и 0 заказов → остановить рекламу, проверить карточку
• <b>Набор кружек 4 шт</b> (MUG-12): ДРР 26%, маржа за день -40 ₽ → снизить ставки сегодня

<b>🟡 Обратить внимание</b>
• <b>Набор ароматических свечей</b> (CANDLE-05): запас 4 дня → запланировать поставку
• <b>Коврик для ванной противоскользящий</b> (RUG-09): заказы 16 шт вместо 29 шт (-45%)

Остальные 4 товара в норме."""


def test_good_text_passes(ctx):
    payload, signals, _ = ctx
    assert check(GOOD, payload, signals) == []


def test_template_always_passes(ctx):
    """Запасной вариант обязан проходить ту же проверку, иначе фолбэк бессмысленен."""
    payload, signals, template = ctx
    assert check(template, payload, signals) == []


@pytest.mark.parametrize("bad, reason", [
    # модель "посчитала" сама и ошиблась
    (GOOD.replace("запас меньше суток", "запас на 2 дня"), "числа"),
    # переврала сумму
    (GOOD.replace("1 250 ₽", "1 520 ₽"), "числа"),
    # придумала процент, которого нет в данных
    (GOOD + "\nВыручка выросла на 13% за неделю.", "числа"),
    # перепутала артикул
    (GOOD.replace("PILLOW-07", "PILLOW-70"), "артикул"),
    # потеряла срочную проблему
    (GOOD.replace("• <b>Ваза керамическая</b> (VASE-04): реклама 1 250 ₽ и 0 заказов → остановить рекламу, проверить карточку\n", ""), "срочн"),
    # markdown вместо HTML и неподдерживаемый тег
    (GOOD.replace("<b>Утренняя сводка, 26 декабря</b>", "<h1>Утренняя сводка</h1>"), "разметк"),
    (GOOD.replace("</b>\nВыручка", "\nВыручка", 1), "незакрыт"),
    ("", "пуст"),
    (GOOD * 6, "длинно"),
])
def test_typical_llm_mistakes_are_caught(ctx, bad, reason):
    payload, signals, _ = ctx
    problems = check(bad, payload, signals)
    assert any(reason in p for p in problems), problems


def test_payload_has_no_raw_table(ctx):
    """Модель не видит сырых строк CSV: только готовые факты по сигналам."""
    payload, _, _ = ctx
    assert set(payload) == {"дата", "магазин", "итоги_магазина", "всего_товаров",
                            "товаров_без_сигналов", "сигналы", "проблемы_с_данными"}
