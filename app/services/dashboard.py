"""Consultas agregadas para o painel."""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import KIND_EXPENSE, KIND_INCOME, Category, Transaction
from app.services import recurrences
from app.services.dates import add_months, month_bounds

ZERO = Decimal("0.00")


def month_totals(session: Session, year: int, month: int) -> dict[str, Decimal]:
    start, end = month_bounds(year, month)
    rows = session.execute(
        select(Transaction.kind, func.sum(Transaction.amount))
        .where(Transaction.date >= start, Transaction.date < end)
        .group_by(Transaction.kind)
    ).all()
    totals = {kind: Decimal(total or 0) for kind, total in rows}
    income = totals.get(KIND_INCOME, ZERO)
    expense = totals.get(KIND_EXPENSE, ZERO)
    return {"income": income, "expense": expense, "balance": income - expense}


def expenses_by_category(session: Session, year: int, month: int) -> list[dict]:
    start, end = month_bounds(year, month)
    rows = session.execute(
        select(Category.name, Category.color, func.sum(Transaction.amount).label("total"))
        .join(Category, Transaction.category_id == Category.id)
        .where(
            Transaction.kind == KIND_EXPENSE,
            Transaction.date >= start,
            Transaction.date < end,
        )
        .group_by(Category.name, Category.color)
        .order_by(func.sum(Transaction.amount).desc())
    ).all()
    return [{"category": n, "color": c, "total": Decimal(t)} for n, c, t in rows]


def monthly_series(session: Session, year: int, month: int, months: int = 12) -> list[dict]:
    """Receitas e despesas dos `months` meses que terminam em (year, month)."""
    last_start, end = month_bounds(year, month)
    first = add_months(last_start, -(months - 1))
    rows = session.execute(
        select(Transaction.date, Transaction.kind, Transaction.amount).where(
            Transaction.date >= first, Transaction.date < end
        )
    ).all()
    acc: dict[tuple[int, int], dict[str, Decimal]] = defaultdict(lambda: {KIND_INCOME: ZERO, KIND_EXPENSE: ZERO})
    for d, kind, amount in rows:
        acc[(d.year, d.month)][kind] += amount
    series = []
    for i in range(months):
        m = add_months(first, i)
        v = acc[(m.year, m.month)]
        series.append(
            {
                "year": m.year,
                "month": m.month,
                "income": v[KIND_INCOME],
                "expense": v[KIND_EXPENSE],
                "balance": v[KIND_INCOME] - v[KIND_EXPENSE],
            }
        )
    return series


def upcoming(session: Session, start: dt.date, end: dt.date) -> list[dict]:
    """Lançamentos já registrados (ex.: parcelas) + recorrências previstas em [start, end)."""
    items = [
        {
            "date": t.date,
            "kind": t.kind,
            "description": t.description
            + (f" ({t.installment_number}/{t.installment_total})" if t.installment_group else ""),
            "category": t.category.name,
            "amount": t.amount,
            "source": "Parcela" if t.installment_group else ("Recorrente" if t.recurrence_id else "Lançado"),
        }
        for t in session.scalars(
            select(Transaction)
            .options(joinedload(Transaction.category))
            .where(Transaction.date >= start, Transaction.date < end)
        )
    ]
    items += [
        {
            "date": p.date,
            "kind": p.kind,
            "description": p.description,
            "category": p.category,
            "amount": p.amount,
            "source": "Recorrente (previsto)",
        }
        for p in recurrences.projected(session, start, end)
    ]
    return sorted(items, key=lambda i: i["date"])
