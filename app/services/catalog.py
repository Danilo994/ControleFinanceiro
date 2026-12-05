"""Categorias e formas de pagamento."""
from __future__ import annotations

import re

from sqlalchemy import select, true
from sqlalchemy.orm import Session

from app.models import KINDS, Category, PaymentMethod

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def list_categories(session: Session, kind: str | None = None, only_active: bool = False) -> list[Category]:
    q = select(Category).order_by(Category.kind, Category.name)
    if kind:
        q = q.where(Category.kind == kind)
    if only_active:
        q = q.where(Category.active == true())
    return list(session.scalars(q))


def category_options(session: Session, kind: str, include_id: int | None = None) -> dict[int, str]:
    """{id: nome} das categorias ativas do tipo (+ `include_id`, mesmo inativa)."""
    cats = list_categories(session, kind)
    return {c.id: c.name for c in cats if c.active or c.id == include_id}


def save_category(session: Session, *, kind: str, name: str, color: str, active: bool = True,
                  category_id: int | None = None) -> Category:
    name = name.strip()
    if not name:
        raise ValueError("Informe o nome da categoria.")
    if kind not in KINDS:
        raise ValueError("Tipo inválido.")
    if not _HEX.match(color):
        raise ValueError("Cor inválida.")
    cat = session.get(Category, category_id) if category_id else Category(kind=kind)
    if cat is None:
        raise ValueError("Categoria não encontrada.")
    cat.name, cat.color, cat.active = name, color, active
    session.add(cat)
    session.flush()
    return cat


def list_payment_methods(session: Session, only_active: bool = False) -> list[PaymentMethod]:
    q = select(PaymentMethod).order_by(PaymentMethod.name)
    if only_active:
        q = q.where(PaymentMethod.active == true())
    return list(session.scalars(q))


def payment_method_options(session: Session, include_id: int | None = None) -> dict[int, str]:
    return {p.id: p.name for p in list_payment_methods(session) if p.active or p.id == include_id}


def save_payment_method(session: Session, *, name: str, active: bool = True,
                        payment_method_id: int | None = None) -> PaymentMethod:
    name = name.strip()
    if not name:
        raise ValueError("Informe o nome.")
    pm = session.get(PaymentMethod, payment_method_id) if payment_method_id else PaymentMethod()
    if pm is None:
        raise ValueError("Forma de pagamento não encontrada.")
    pm.name, pm.active = name, active
    session.add(pm)
    session.flush()
    return pm
