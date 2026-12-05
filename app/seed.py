"""Dados iniciais: categorias, formas de pagamento e usuário admin."""
from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import auth
from app.models import KIND_EXPENSE, KIND_INCOME, Category, PaymentMethod

log = logging.getLogger(__name__)

DEFAULT_CATEGORIES = [
    (KIND_EXPENSE, "Moradia", "#6366f1"),
    (KIND_EXPENSE, "Contas (luz, água, internet)", "#64748b"),
    (KIND_EXPENSE, "Mercado", "#84cc16"),
    (KIND_EXPENSE, "Alimentação fora", "#f59e0b"),
    (KIND_EXPENSE, "Transporte", "#0ea5e9"),
    (KIND_EXPENSE, "Saúde", "#ef4444"),
    (KIND_EXPENSE, "Educação", "#8b5cf6"),
    (KIND_EXPENSE, "Lazer", "#ec4899"),
    (KIND_EXPENSE, "Assinaturas", "#14b8a6"),
    (KIND_EXPENSE, "Vestuário", "#a855f7"),
    (KIND_EXPENSE, "Impostos e taxas", "#78716c"),
    (KIND_EXPENSE, "Outros", "#9ca3af"),
    (KIND_INCOME, "Salário", "#16a34a"),
    (KIND_INCOME, "Freelance", "#10b981"),
    (KIND_INCOME, "Rendimentos", "#06b6d4"),
    (KIND_INCOME, "Outros", "#9ca3af"),
]

DEFAULT_PAYMENT_METHODS = ["Pix", "Cartão de crédito", "Cartão de débito", "Dinheiro", "Boleto"]


def seed(session: Session, admin_user: str | None, admin_password: str | None) -> None:
    if not session.scalar(select(func.count(Category.id))):
        session.add_all(Category(kind=k, name=n, color=c) for k, n, c in DEFAULT_CATEGORIES)
        log.info("Categorias padrão criadas.")

    if not session.scalar(select(func.count(PaymentMethod.id))):
        session.add_all(PaymentMethod(name=n) for n in DEFAULT_PAYMENT_METHODS)
        log.info("Formas de pagamento padrão criadas.")

    if not auth.has_users(session):
        if admin_user and admin_password:
            auth.create_user(session, admin_user, admin_password)
            log.info("Usuário inicial '%s' criado.", admin_user)
        else:
            log.warning("Nenhum usuário existe e APP_ADMIN_USER/APP_ADMIN_PASSWORD não foram definidos.")
