"""Проверяю каждое правило на маленьких искусственных примерах: срабатывает там, где должно,
и молчит там, где сигнал был бы шумом."""
from datetime import date

import pytest

from digest.analyze import CRITICAL, GOOD, WARNING, build_stats, find_signals
from digest.data import DayRow, Product

CFG = {"rules": {"ad_share_warn": 0.15, "stock_days_warn": 7, "stock_days_critical": 3,
                 "drop_share": 0.30, "drop_min_base_orders": 5, "growth_share": 0.40,
                 "zero_orders_min_ad": 500, "overstock_days": 60}}
D = [date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 26)]


def run(days, cost=100.0):
    """days: список (orders, revenue, ad, stock) по дням для одного SKU"""
    rows = [DayRow(D[i], "T-01", *v) for i, v in enumerate(days)]
    _, stats, _ = build_stats(rows, {"T-01": Product("T-01", "Тест", "", cost)}, fee=0.2)
    return find_signals(stats, CFG)


def kinds(signals):
    return {(s.kind, s.severity) for s in signals}


def test_normal_product_is_silent():
    assert run([(20, 10000, 800, 400)] * 3) == []


def test_stock_warning_and_critical():
    assert ("stock_out", WARNING) in kinds(run([(20, 10000, 500, 200), (20, 10000, 500, 180), (20, 10000, 500, 100)]))
    assert ("stock_out", CRITICAL) in kinds(run([(20, 10000, 500, 80), (20, 10000, 500, 60), (20, 10000, 500, 40)]))


def test_high_ad_share_warning_when_still_profitable():
    s = run([(20, 20000, 1000, 400), (20, 20000, 1000, 380), (20, 20000, 3600, 360)])
    assert ("ad_share", WARNING) in kinds(s)


def test_high_ad_share_critical_when_margin_negative():
    # выручка 10 000, после комиссии 8 000, себестоимость 20*300 = 6 000, реклама 2 500 → минус 500
    s = run([(20, 10000, 500, 400), (20, 10000, 500, 380), (20, 10000, 2500, 360)], cost=300)
    sig = next(x for x in s if x.kind == "ad_share")
    assert sig.severity == CRITICAL
    assert sig.facts["маржа за день"] == "-500 ₽"


def test_ad_without_orders():
    s = run([(3, 3000, 800, 100), (1, 1000, 900, 99), (0, 0, 1200, 99)])
    assert ("ad_no_orders", CRITICAL) in kinds(s)
    # при нулевой выручке ДРР не считается: деления на ноль и двойного сигнала нет
    assert not any(x.kind == "ad_share" for x in s)


def test_small_ad_without_orders_is_noise():
    assert not any(x.kind == "ad_no_orders" for x in run([(1, 1000, 100, 300), (1, 1000, 100, 300), (0, 0, 200, 300)]))


def test_drop_needs_enough_base_orders():
    assert ("drop", WARNING) in kinds(run([(30, 15000, 500, 900), (28, 14000, 500, 880), (16, 8000, 500, 860)]))
    # 3 заказа против 1: формально минус 67%, но это шум
    assert not any(x.kind == "drop" for x in run([(3, 3000, 0, 500), (3, 3000, 0, 500), (1, 1000, 0, 500)]))


def test_growth_is_good_news():
    assert ("growth", GOOD) in kinds(run([(10, 10000, 500, 400), (10, 10000, 500, 390), (17, 17000, 500, 380)]))


def test_overstock():
    assert ("overstock", WARNING) in kinds(run([(5, 6500, 0, 1150), (5, 6500, 0, 1145), (5, 6500, 0, 1140)]))


@pytest.mark.parametrize("threshold_hit", [True, False])
def test_ad_share_threshold_boundary(threshold_hit):
    ad = 1600 if threshold_hit else 1500  # 16% и ровно 15%
    s = run([(20, 10000, 500, 400), (20, 10000, 500, 380), (20, 10000, ad, 360)])
    assert any(x.kind == "ad_share" for x in s) is threshold_hit


def test_critical_goes_first():
    from digest.analyze import SEVERITY_ORDER
    rows = []
    prods = {}
    for sku, v in {"A-01": (20, 10000, 500, 30), "B-01": (10, 17000, 500, 400)}.items():
        prods[sku] = Product(sku, sku, "", 100)
        base = (20, 10000, 500, 60) if sku == "A-01" else (10, 10000, 500, 400)
        rows += [DayRow(D[0], sku, *base), DayRow(D[1], sku, *base), DayRow(D[2], sku, *v)]
    _, stats, _ = build_stats(rows, prods, 0.2)
    sev = [SEVERITY_ORDER[s.severity] for s in find_signals(stats, CFG)]
    assert sev == sorted(sev)


def test_missing_today_row_is_reported():
    rows = [DayRow(D[0], "A-01", 5, 500, 0, 100), DayRow(D[2], "B-01", 5, 500, 0, 100)]
    _, stats, warnings = build_stats(rows, {}, 0.2)
    assert [s.sku for s in stats] == ["B-01"]
    assert any("A-01" in w for w in warnings)
