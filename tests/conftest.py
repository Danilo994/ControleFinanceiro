import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.models import KIND_EXPENSE, KIND_INCOME, Base, Category, PaymentMethod  # noqa: E402


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as s:
        yield s
    engine.dispose()


@pytest.fixture
def cats(session):
    food = Category(kind=KIND_EXPENSE, name="Mercado", color="#84cc16")
    rent = Category(kind=KIND_EXPENSE, name="Moradia", color="#6366f1")
    salary = Category(kind=KIND_INCOME, name="Salário", color="#16a34a")
    pix = PaymentMethod(name="Pix")
    session.add_all([food, rent, salary, pix])
    session.flush()
    return {"food": food, "rent": rent, "salary": salary, "pix": pix}
