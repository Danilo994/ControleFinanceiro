"""Tabelas do banco."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

KIND_EXPENSE = "despesa"
KIND_INCOME = "receita"
KINDS = (KIND_EXPENSE, KIND_INCOME)

MOV_DEPOSIT = "aporte"
MOV_WITHDRAW = "resgate"
MOVEMENT_KINDS = (MOV_DEPOSIT, MOV_WITHDRAW)

MONEY = Numeric(14, 2)

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("name", "kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(10))
    color: Mapped[str] = mapped_column(String(7), default="#9ca3af")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class PaymentMethod(Base):
    __tablename__ = "payment_methods"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Recurrence(Base):
    """Lançamento que se repete todo mês (aluguel, assinatura, salário...)."""

    __tablename__ = "recurrences"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))
    description: Mapped[str] = mapped_column(String(120))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    payment_method_id: Mapped[int | None] = mapped_column(ForeignKey("payment_methods.id"))
    day_of_month: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[dt.date] = mapped_column(Date)
    end_date: Mapped[dt.date | None] = mapped_column(Date)
    # Última data até a qual os lançamentos já foram gerados. Lançamentos
    # gerados e depois excluídos pelo usuário não são recriados.
    generated_until: Mapped[dt.date | None] = mapped_column(Date)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    category: Mapped[Category] = relationship()
    payment_method: Mapped[PaymentMethod | None] = relationship()


class StatementImport(Base):
    """Um extrato importado (para não importar o mesmo período duas vezes e poder desfazer)."""

    __tablename__ = "statement_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    bank: Mapped[str] = mapped_column(String(20))
    account: Mapped[str] = mapped_column(String(40))
    holder: Mapped[str] = mapped_column(String(120))
    period_start: Mapped[dt.date] = mapped_column(Date)
    period_end: Mapped[dt.date] = mapped_column(Date)
    opening_balance: Mapped[Decimal] = mapped_column(MONEY)
    closing_balance: Mapped[Decimal] = mapped_column(MONEY)
    file_sha256: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())


class Transaction(Base):
    """Uma despesa ou receita. Parcelas de uma compra compartilham `installment_group`."""

    __tablename__ = "transactions"
    __table_args__ = (
        # Uma ocorrência por data para cada recorrência (índice filtrado: ignora NULL)
        Index(
            "ux_transactions_recurrence_date",
            "recurrence_id",
            "date",
            unique=True,
            mssql_where=text("recurrence_id IS NOT NULL"),
            sqlite_where=text("recurrence_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))
    description: Mapped[str] = mapped_column(String(120))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    payment_method_id: Mapped[int | None] = mapped_column(ForeignKey("payment_methods.id"))
    recurrence_id: Mapped[int | None] = mapped_column(
        ForeignKey("recurrences.id", ondelete="SET NULL")
    )
    installment_group: Mapped[str | None] = mapped_column(String(36), index=True)
    installment_number: Mapped[int | None] = mapped_column(Integer)
    installment_total: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(String(500))
    import_id: Mapped[int | None] = mapped_column(ForeignKey("statement_imports.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    category: Mapped[Category] = relationship()
    payment_method: Mapped[PaymentMethod | None] = relationship()


class Investment(Base):
    __tablename__ = "investments"
    __table_args__ = (
        Index(
            "ux_investments_account_key",
            "account_key",
            unique=True,
            mssql_where=text("account_key IS NOT NULL"),
            sqlite_where=text("account_key IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    type: Mapped[str] = mapped_column(String(30))
    institution: Mapped[str | None] = mapped_column(String(60))
    notes: Mapped[str | None] = mapped_column(String(500))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Identifica investimentos criados pelo importador: "itau:0001/12345-6", "ticker:BBAS3"...
    account_key: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=func.now())

    movements: Mapped[list[InvestmentMovement]] = relationship(
        back_populates="investment", cascade="all, delete-orphan", passive_deletes=True
    )
    snapshots: Mapped[list[InvestmentSnapshot]] = relationship(
        back_populates="investment", cascade="all, delete-orphan", passive_deletes=True
    )


class InvestmentMovement(Base):
    """Aporte (dinheiro entrando no investimento) ou resgate (saindo)."""

    __tablename__ = "investment_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    investment_id: Mapped[int] = mapped_column(
        ForeignKey("investments.id", ondelete="CASCADE"), index=True
    )
    date: Mapped[dt.date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(10))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    notes: Mapped[str | None] = mapped_column(String(500))
    import_id: Mapped[int | None] = mapped_column(ForeignKey("statement_imports.id", ondelete="SET NULL"))

    investment: Mapped[Investment] = relationship(back_populates="movements")


class InvestmentSnapshot(Base):
    """Saldo informado manualmente em uma data (ex.: valor que aparece no app do banco)."""

    __tablename__ = "investment_snapshots"
    __table_args__ = (UniqueConstraint("investment_id", "date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    investment_id: Mapped[int] = mapped_column(ForeignKey("investments.id", ondelete="CASCADE"))
    date: Mapped[dt.date] = mapped_column(Date)
    balance: Mapped[Decimal] = mapped_column(MONEY)
    import_id: Mapped[int | None] = mapped_column(ForeignKey("statement_imports.id", ondelete="SET NULL"))

    investment: Mapped[Investment] = relationship(back_populates="snapshots")
