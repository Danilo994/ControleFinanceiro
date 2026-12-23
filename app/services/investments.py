"""Investimentos com atualização manual: aportes, resgates e saldo informado."""
from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select, true
from sqlalchemy.orm import Session, selectinload

from app.models import (
    MOV_DEPOSIT,
    MOV_WITHDRAW,
    MOVEMENT_KINDS,
    Investment,
    InvestmentMovement,
    InvestmentSnapshot,
)
from app.services.dates import add_months, end_of_month
from app.services.transactions import to_money

INVESTMENT_TYPES = [
    "Renda fixa (CDB, LCI, LCA)",
    "Tesouro Direto",
    "Ações",
    "FII",
    "ETF",
    "Fundos",
    "Cripto",
    "Previdência",
    "Poupança / conta",
    "Reserva de emergência",
    "Outro",
]

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class Position:
    investment_id: int
    name: str
    type: str
    institution: str | None
    active: bool
    invested: Decimal          # aportes - resgates
    balance: Decimal           # saldo atual estimado
    last_update: dt.date | None  # data do último saldo informado

    @property
    def gain(self) -> Decimal:
        return self.balance - self.invested

    @property
    def gain_pct(self) -> float | None:
        return float(self.gain / self.invested) if self.invested > 0 else None


def compute_position(
    movements: Iterable[tuple[dt.date, str, Decimal]],
    snapshots: Iterable[tuple[dt.date, Decimal]],
    as_of: dt.date | None = None,
) -> tuple[Decimal, Decimal, dt.date | None]:
    """Retorna (investido, saldo, data do último saldo informado) na data `as_of`.

    Saldo = último saldo informado + aportes - resgates feitos DEPOIS dele.
    Sem saldo informado, o saldo é o próprio valor investido.
    """
    movs = [m for m in movements if as_of is None or m[0] <= as_of]
    snaps = sorted((s for s in snapshots if as_of is None or s[0] <= as_of), key=lambda s: s[0])

    def signed(kind: str, amount: Decimal) -> Decimal:
        return amount if kind == MOV_DEPOSIT else -amount

    invested = sum((signed(k, a) for _, k, a in movs), ZERO)
    if not snaps:
        return invested, invested, None
    last_date, last_balance = snaps[-1]
    after = sum((signed(k, a) for d, k, a in movs if d > last_date), ZERO)
    return invested, last_balance + after, last_date


def _raw(inv: Investment):
    return (
        [(m.date, m.kind, m.amount) for m in inv.movements],
        [(s.date, s.balance) for s in inv.snapshots],
    )


def _load(session: Session, include_inactive: bool) -> list[Investment]:
    q = (
        select(Investment)
        .options(selectinload(Investment.movements), selectinload(Investment.snapshots))
        .order_by(Investment.active.desc(), Investment.type, Investment.name)
    )
    if not include_inactive:
        q = q.where(Investment.active == true())
    return list(session.scalars(q))


def positions(session: Session, include_inactive: bool = False) -> list[Position]:
    result = []
    for inv in _load(session, include_inactive):
        invested, balance, last = compute_position(*_raw(inv))
        result.append(
            Position(inv.id, inv.name, inv.type, inv.institution, inv.active, invested, balance, last)
        )
    return result


def history(session: Session, months: int = 12, today: dt.date | None = None) -> list[dict]:
    """Patrimônio total e valor investido no fim de cada um dos últimos `months` meses."""
    today = today or dt.date.today()
    invs = _load(session, include_inactive=True)
    raws = [_raw(i) for i in invs]
    rows = []
    for i in range(months - 1, -1, -1):
        month_start = add_months(today.replace(day=1), -i)
        as_of = min(end_of_month(month_start), today)
        invested = balance = ZERO
        for movs, snaps in raws:
            inv_i, bal_i, _ = compute_position(movs, snaps, as_of)
            invested += inv_i
            balance += bal_i
        rows.append({"date": as_of, "invested": invested, "balance": balance})
    return rows


def get_investment(session: Session, inv_id: int) -> Investment | None:
    return session.scalar(
        select(Investment)
        .options(selectinload(Investment.movements), selectinload(Investment.snapshots))
        .where(Investment.id == inv_id)
    )


def save_investment(
    session: Session,
    *,
    name: str,
    type: str,
    institution: str | None,
    notes: str | None = None,
    active: bool = True,
    investment_id: int | None = None,
) -> Investment:
    name = name.strip()
    if not name:
        raise ValueError("Informe o nome do investimento.")
    inv = session.get(Investment, investment_id) if investment_id else Investment()
    if inv is None:
        raise ValueError("Investimento não encontrado.")
    inv.name = name
    inv.type = type
    inv.institution = (institution or "").strip() or None
    inv.notes = (notes or "").strip() or None
    inv.active = active
    session.add(inv)
    session.flush()
    return inv


def delete_investment(session: Session, inv_id: int) -> None:
    inv = session.get(Investment, inv_id)
    if inv is not None:
        session.delete(inv)
        session.flush()


def add_movement(session: Session, inv_id: int, *, date: dt.date, kind: str,
                 amount: Decimal | float, notes: str | None = None,
                 import_id: int | None = None) -> InvestmentMovement:
    amount = to_money(amount)
    if kind not in MOVEMENT_KINDS:
        raise ValueError("Tipo de movimentação inválido.")
    if amount <= 0:
        raise ValueError("O valor deve ser maior que zero.")
    mov = InvestmentMovement(investment_id=inv_id, date=date, kind=kind, amount=amount,
                             notes=(notes or "").strip() or None, import_id=import_id)
    session.add(mov)
    session.flush()
    return mov


def set_balance(session: Session, inv_id: int, *, date: dt.date, balance: Decimal | float,
                import_id: int | None = None) -> InvestmentSnapshot:
    """Informa o saldo do investimento numa data (substitui se já houver um nessa data)."""
    balance = to_money(balance)
    if balance < 0:
        raise ValueError("O saldo não pode ser negativo.")
    snap = session.scalar(
        select(InvestmentSnapshot).where(
            InvestmentSnapshot.investment_id == inv_id, InvestmentSnapshot.date == date
        )
    )
    if snap is None:
        snap = InvestmentSnapshot(investment_id=inv_id, date=date)
        session.add(snap)
    snap.balance = balance
    if import_id is not None:
        snap.import_id = import_id
    session.flush()
    return snap


def delete_movement(session: Session, movement_id: int) -> None:
    mov = session.get(InvestmentMovement, movement_id)
    if mov is not None:
        session.delete(mov)
        session.flush()


def delete_snapshot(session: Session, snapshot_id: int) -> None:
    snap = session.get(InvestmentSnapshot, snapshot_id)
    if snap is not None:
        session.delete(snap)
        session.flush()


__all__ = ["MOV_DEPOSIT", "MOV_WITHDRAW", "INVESTMENT_TYPES"]
