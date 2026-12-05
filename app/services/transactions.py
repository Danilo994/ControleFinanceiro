"""Lançamentos (despesas e receitas), incluindo compras parceladas."""
from __future__ import annotations

import datetime as dt
import uuid
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.models import KIND_EXPENSE, KINDS, Transaction
from app.services.dates import add_months

CENT = Decimal("0.01")


def to_money(value: Decimal | float | int | str) -> Decimal:
    return Decimal(str(value)).quantize(CENT)


def split_installments(total: Decimal | float, n: int) -> list[Decimal]:
    """Divide o total em n parcelas; os centavos que sobram vão na última."""
    if n < 1:
        raise ValueError("Número de parcelas deve ser >= 1.")
    total = to_money(total)
    base = (total / n).quantize(CENT, rounding=ROUND_DOWN)
    return [base] * (n - 1) + [total - base * (n - 1)]


def _validate(kind: str, description: str, amount: Decimal) -> None:
    if kind not in KINDS:
        raise ValueError("Tipo inválido.")
    if not description.strip():
        raise ValueError("Informe a descrição.")
    if amount <= 0:
        raise ValueError("O valor deve ser maior que zero.")


def create_transaction(
    session: Session,
    *,
    kind: str,
    description: str,
    amount: Decimal | float,
    date: dt.date,
    category_id: int,
    payment_method_id: int | None = None,
    installments: int = 1,
    notes: str | None = None,
) -> list[Transaction]:
    """Cria um lançamento, ou N lançamentos mensais se `installments` > 1."""
    amount = to_money(amount)
    _validate(kind, description, amount)
    if installments > 1 and kind != KIND_EXPENSE:
        raise ValueError("Parcelamento só se aplica a despesas.")

    common = dict(
        kind=kind,
        description=description.strip(),
        category_id=category_id,
        payment_method_id=payment_method_id,
        notes=(notes or "").strip() or None,
    )
    if installments <= 1:
        txs = [Transaction(amount=amount, date=date, **common)]
    else:
        group = str(uuid.uuid4())
        txs = [
            Transaction(
                amount=part,
                date=add_months(date, i),
                installment_group=group,
                installment_number=i + 1,
                installment_total=installments,
                **common,
            )
            for i, part in enumerate(split_installments(amount, installments))
        ]
    session.add_all(txs)
    session.flush()
    return txs


def list_transactions(
    session: Session,
    start: dt.date,
    end: dt.date,
    *,
    kind: str | None = None,
    category_id: int | None = None,
) -> list[Transaction]:
    """Lançamentos com data em [start, end)."""
    q = (
        select(Transaction)
        .options(joinedload(Transaction.category), joinedload(Transaction.payment_method))
        .where(Transaction.date >= start, Transaction.date < end)
        .order_by(Transaction.date.desc(), Transaction.id.desc())
    )
    if kind:
        q = q.where(Transaction.kind == kind)
    if category_id:
        q = q.where(Transaction.category_id == category_id)
    return list(session.scalars(q))


def update_transaction(
    session: Session,
    tx_id: int,
    *,
    description: str,
    amount: Decimal | float,
    date: dt.date,
    category_id: int,
    payment_method_id: int | None,
    notes: str | None,
    apply_to_group: bool = False,
) -> None:
    """Atualiza um lançamento. Com `apply_to_group`, descrição/categoria/pagamento/
    observações são copiados para todas as parcelas (valor e data só desta)."""
    tx = session.get(Transaction, tx_id)
    if tx is None:
        raise ValueError("Lançamento não encontrado.")
    amount = to_money(amount)
    _validate(tx.kind, description, amount)

    tx.amount, tx.date = amount, date
    targets = [tx]
    if apply_to_group and tx.installment_group:
        targets = list(
            session.scalars(select(Transaction).where(Transaction.installment_group == tx.installment_group))
        )
    for t in targets:
        t.description = description.strip()
        t.category_id = category_id
        t.payment_method_id = payment_method_id
        t.notes = (notes or "").strip() or None
    session.flush()


def delete_transaction(session: Session, tx_id: int, whole_group: bool = False) -> int:
    """Exclui o lançamento (ou todas as parcelas da compra). Retorna quantos foram excluídos."""
    tx = session.get(Transaction, tx_id)
    if tx is None:
        return 0
    if whole_group and tx.installment_group:
        result = session.execute(
            delete(Transaction).where(Transaction.installment_group == tx.installment_group)
        )
        return result.rowcount
    session.delete(tx)
    session.flush()
    return 1
