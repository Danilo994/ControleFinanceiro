"""Funções de data usadas pelos services."""
from __future__ import annotations

import calendar
import datetime as dt


def add_months(d: dt.date, months: int) -> dt.date:
    """Soma meses mantendo o dia (limitado ao último dia do mês). 31/01 + 1 -> 28/02."""
    m = d.month - 1 + months
    year, month = d.year + m // 12, m % 12 + 1
    return dt.date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def month_bounds(year: int, month: int) -> tuple[dt.date, dt.date]:
    """(primeiro dia do mês, primeiro dia do mês seguinte) — fim exclusivo."""
    start = dt.date(year, month, 1)
    return start, add_months(start, 1)


def end_of_month(d: dt.date) -> dt.date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def day_in_month(year: int, month: int, day: int) -> dt.date:
    """Dia `day` do mês, limitado ao último dia (dia 31 em fevereiro -> 28/29)."""
    return dt.date(year, month, min(day, calendar.monthrange(year, month)[1]))
