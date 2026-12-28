"""Загрузка и проверка входных CSV.

Плохие данные опаснее плохого кода: если в таблице пропала строка или затесался минус,
сводка уверенно соврет. Поэтому все проблемы с данными собираются в список предупреждений
и попадают в конец сводки, а совсем сломанный файл останавливает запуск с понятной ошибкой.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path

SALES_COLUMNS = ["date", "sku", "orders", "revenue", "ad_spend", "stock"]
PRODUCT_COLUMNS = ["sku", "name", "category", "unit_cost"]


class DataError(Exception):
    """Данные нельзя разобрать, продолжать бессмысленно."""


@dataclass(frozen=True)
class DayRow:
    day: date
    sku: str
    orders: int
    revenue: float
    ad_spend: float
    stock: int


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    category: str
    unit_cost: float


def _read(path: Path, required: list[str]) -> list[dict]:
    if not path.exists():
        raise DataError(f"Не найден файл {path}")
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in required if c not in (reader.fieldnames or [])]
        if missing:
            raise DataError(f"В {path.name} нет колонок: {', '.join(missing)}")
        return list(reader)


def _num(value: str, field: str, line: int, file: str) -> float:
    try:
        return float(str(value).replace(" ", "").replace(",", "."))
    except ValueError:
        raise DataError(f"{file}, строка {line}: в поле {field} не число: {value!r}")


def load_products(path: Path) -> dict[str, Product]:
    products: dict[str, Product] = {}
    for i, r in enumerate(_read(path, PRODUCT_COLUMNS), start=2):
        sku = r["sku"].strip()
        products[sku] = Product(sku, r["name"].strip(), r["category"].strip(),
                                _num(r["unit_cost"], "unit_cost", i, path.name))
    return products


def load_sales(path: Path) -> tuple[list[DayRow], list[str]]:
    rows: list[DayRow] = []
    warnings: list[str] = []
    seen: set[tuple[date, str]] = set()
    for i, r in enumerate(_read(path, SALES_COLUMNS), start=2):
        try:
            d = date.fromisoformat(r["date"].strip())
        except ValueError:
            raise DataError(f"{path.name}, строка {i}: дата не в формате ГГГГ-ММ-ДД: {r['date']!r}")
        sku = r["sku"].strip()
        orders = _num(r["orders"], "orders", i, path.name)
        revenue = _num(r["revenue"], "revenue", i, path.name)
        ad = _num(r["ad_spend"], "ad_spend", i, path.name)
        stock = _num(r["stock"], "stock", i, path.name)
        if min(orders, revenue, ad, stock) < 0:
            warnings.append(f"{sku} {d:%d.%m}: отрицательное значение, строка пропущена")
            continue
        if (d, sku) in seen:
            warnings.append(f"{sku} {d:%d.%m}: дубль строки, взята первая")
            continue
        seen.add((d, sku))
        rows.append(DayRow(d, sku, int(orders), revenue, ad, int(stock)))
    if not rows:
        raise DataError(f"В {path.name} нет ни одной строки с данными")
    return rows, warnings
