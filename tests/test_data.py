import pytest

from digest.data import DataError, load_sales
from digest.fmt import days, money, pct


def write(tmp_path, text):
    p = tmp_path / "sales.csv"
    p.write_text(text, encoding="utf-8")
    return p


def test_missing_column(tmp_path):
    with pytest.raises(DataError, match="ad_spend"):
        load_sales(write(tmp_path, "date,sku,orders,revenue,stock\n2026-12-26,A-01,1,100,5\n"))


def test_bad_number_points_to_line(tmp_path):
    with pytest.raises(DataError, match="строка 3"):
        load_sales(write(tmp_path, "date,sku,orders,revenue,ad_spend,stock\n"
                                   "2026-12-26,A-01,1,100,0,5\n2026-12-26,B-01,много,100,0,5\n"))


def test_negative_and_duplicates_become_warnings(tmp_path):
    rows, warnings = load_sales(write(tmp_path, "date,sku,orders,revenue,ad_spend,stock\n"
                                                "2026-12-26,A-01,1,100,0,5\n"
                                                "2026-12-26,A-01,2,200,0,5\n"
                                                "2026-12-26,B-01,1,-100,0,5\n"))
    assert len(rows) == 1 and len(warnings) == 2


def test_excel_style_numbers(tmp_path):
    rows, _ = load_sales(write(tmp_path, "date,sku,orders,revenue,ad_spend,stock\n"
                                         '2026-12-26,A-01,1,"31 500","2 900,50",5\n'))
    assert rows[0].revenue == 31500 and rows[0].ad_spend == 2900.5


def test_formatting():
    assert money(31500) == "31 500 ₽"
    assert money(-40) == "-40 ₽"
    assert pct(-0.448, sign=True) == "-45%"
    assert [days(x) for x in (0.7, 1.2, 3.9, 5, 21, 104)] == \
           ["меньше суток", "1 день", "3 дня", "5 дней", "21 день", "104 дня"]
