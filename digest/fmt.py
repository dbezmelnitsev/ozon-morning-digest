"""Единое форматирование чисел. Одни и те же строки уходят и в шаблон, и в LLM,
и в проверку ответа модели. Поэтому модель не нужно учить округлять: она просто переносит готовое."""


def money(x: float) -> str:
    sign = "-" if x < 0 else ""
    return f"{sign}{abs(round(x)):,}".replace(",", " ") + " ₽"


def pct(x: float, sign: bool = False) -> str:
    v = round(x * 100)
    return (f"+{v}%" if v > 0 else f"{v}%") if sign else f"{v}%"


def days(x: float) -> str:
    n = max(int(x), 0)  # округляю вниз: лучше перестраховаться с поставкой
    if n == 0:
        return "меньше суток"
    if n % 10 == 1 and n % 100 != 11:
        word = "день"
    elif n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        word = "дня"
    else:
        word = "дней"
    return f"{n} {word}"
