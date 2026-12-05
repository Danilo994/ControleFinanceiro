"""Formatação no padrão brasileiro."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

MONTHS_PT = [
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
]
MONTHS_SHORT_PT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def brl(value: Decimal | float | int | None) -> str:
    """1234.5 -> 'R$ 1.234,50' (negativos: '-R$ 1.234,50')."""
    if value is None:
        return "—"
    v = Decimal(str(value))
    sign = "-" if v < 0 else ""
    s = f"{abs(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{sign}R$ {s}"


def pct(value: float | Decimal | None) -> str:
    if value is None:
        return "—"
    return f"{float(value) * 100:.2f}%".replace(".", ",")


def fmt_date(d: dt.date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else "—"


def month_label(year: int, month: int, short: bool = False) -> str:
    if short:
        return f"{MONTHS_SHORT_PT[month - 1]}/{str(year)[2:]}"
    return f"{MONTHS_PT[month - 1]} de {year}"
