"""Lançamentos recorrentes mensais (aluguel, assinaturas, salário...)."""
from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import delete, select, true
from sqlalchemy.orm import Session, joinedload

from app.models import KINDS, Recurrence, Transaction
from app.services.dates import add_months, day_in_month
from app.services.transactions import to_money


def occurrence_dates(
    start_date: dt.date,
    day_of_month: int,
    end_date: dt.date | None,
    after: dt.date | None,
    until: dt.date,
) -> Iterator[dt.date]:
    """Datas das ocorrências em (after, until], respeitando início e fim da recorrência."""
    cursor = start_date.replace(day=1)
    while cursor <= until:
        d = day_in_month(cursor.year, cursor.month, day_of_month)
        if (
            d >= start_date
            and d <= until
            and (after is None or d > after)
            and (end_date is None or d <= end_date)
        ):
            yield d
        cursor = add_months(cursor, 1)


def generate_until(session: Session, until: dt.date) -> int:
    """Cria os lançamentos que faltam até `until` (inclusive). Idempotente.
    Retorna quantos lançamentos foram criados."""
    created = 0
    for rec in session.scalars(select(Recurrence).where(Recurrence.active == true())):
        if rec.generated_until is not None and rec.generated_until >= until:
            continue
        for d in occurrence_dates(rec.start_date, rec.day_of_month, rec.end_date, rec.generated_until, until):
            session.add(
                Transaction(
                    kind=rec.kind,
                    description=rec.description,
                    amount=rec.amount,
                    date=d,
                    category_id=rec.category_id,
                    payment_method_id=rec.payment_method_id,
                    recurrence_id=rec.id,
                )
            )
            created += 1
        rec.generated_until = until
    session.flush()
    return created


@dataclass(frozen=True)
class Projection:
    date: dt.date
    kind: str
    description: str
    amount: Decimal
    category: str


def projected(session: Session, start: dt.date, end: dt.date) -> list[Projection]:
    """Ocorrências futuras (ainda não geradas) com data em [start, end)."""
    items: list[Projection] = []
    recs = session.scalars(
        select(Recurrence).options(joinedload(Recurrence.category)).where(Recurrence.active == true())
    )
    for rec in recs:
        after = max(filter(None, [rec.generated_until, start - dt.timedelta(days=1)]))
        for d in occurrence_dates(rec.start_date, rec.day_of_month, rec.end_date, after,
                                  end - dt.timedelta(days=1)):
            items.append(Projection(d, rec.kind, rec.description, rec.amount, rec.category.name))
    return sorted(items, key=lambda p: p.date)


def list_recurrences(session: Session) -> list[Recurrence]:
    return list(
        session.scalars(
            select(Recurrence)
            .options(joinedload(Recurrence.category), joinedload(Recurrence.payment_method))
            .order_by(Recurrence.active.desc(), Recurrence.kind, Recurrence.description)
        )
    )


def _validate(kind: str, description: str, amount: Decimal, day: int,
              start: dt.date, end: dt.date | None) -> None:
    if kind not in KINDS:
        raise ValueError("Tipo inválido.")
    if not description.strip():
        raise ValueError("Informe a descrição.")
    if amount <= 0:
        raise ValueError("O valor deve ser maior que zero.")
    if not 1 <= day <= 31:
        raise ValueError("Dia do mês deve estar entre 1 e 31.")
    if end is not None and end < start:
        raise ValueError("A data de término é anterior ao início.")


def create_recurrence(
    session: Session,
    *,
    kind: str,
    description: str,
    amount: Decimal | float,
    category_id: int,
    payment_method_id: int | None,
    day_of_month: int,
    start_date: dt.date,
    end_date: dt.date | None = None,
) -> Recurrence:
    amount = to_money(amount)
    _validate(kind, description, amount, day_of_month, start_date, end_date)
    rec = Recurrence(
        kind=kind,
        description=description.strip(),
        amount=amount,
        category_id=category_id,
        payment_method_id=payment_method_id,
        day_of_month=day_of_month,
        start_date=start_date,
        end_date=end_date,
        active=True,
    )
    session.add(rec)
    session.flush()
    return rec


def update_recurrence(
    session: Session,
    rec_id: int,
    *,
    description: str,
    amount: Decimal | float,
    category_id: int,
    payment_method_id: int | None,
    day_of_month: int,
    end_date: dt.date | None,
    active: bool,
) -> None:
    """Altera a recorrência. Lançamentos já gerados não mudam; os próximos usam os novos dados."""
    rec = session.get(Recurrence, rec_id)
    if rec is None:
        raise ValueError("Recorrência não encontrada.")
    amount = to_money(amount)
    _validate(rec.kind, description, amount, day_of_month, rec.start_date, end_date)
    rec.description = description.strip()
    rec.amount = amount
    rec.category_id = category_id
    rec.payment_method_id = payment_method_id
    rec.day_of_month = day_of_month
    rec.end_date = end_date
    if active and not rec.active:
        # Reativada: não cria lançamentos retroativos do período em que ficou pausada
        yesterday = dt.date.today() - dt.timedelta(days=1)
        rec.generated_until = max(rec.generated_until or yesterday, yesterday)
    rec.active = active
    session.flush()


def delete_recurrence(session: Session, rec_id: int, delete_from: dt.date | None = None) -> None:
    """Exclui a recorrência. Se `delete_from` for informado, apaga também os lançamentos
    gerados a partir dessa data; os anteriores ficam (sem vínculo)."""
    if delete_from is not None:
        session.execute(
            delete(Transaction).where(Transaction.recurrence_id == rec_id, Transaction.date >= delete_from)
        )
    # SQL Server aplica ON DELETE SET NULL; em outros bancos garantimos aqui
    session.execute(
        Transaction.__table__.update().where(Transaction.recurrence_id == rec_id).values(recurrence_id=None)
    )
    rec = session.get(Recurrence, rec_id)
    if rec is not None:
        session.delete(rec)
    session.flush()
