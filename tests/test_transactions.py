import datetime as dt
from decimal import Decimal

import pytest

from app.models import KIND_EXPENSE, KIND_INCOME
from app.services import dashboard
from app.services import transactions as tx
from app.services.dates import add_months, month_bounds


def test_add_months_clamps_day():
    assert add_months(dt.date(2026, 1, 31), 1) == dt.date(2026, 2, 28)
    assert add_months(dt.date(2026, 11, 15), 3) == dt.date(2027, 2, 15)
    assert add_months(dt.date(2026, 3, 10), -3) == dt.date(2025, 12, 10)


def test_split_installments_rounding():
    parts = tx.split_installments(Decimal("100.00"), 3)
    assert parts == [Decimal("33.33"), Decimal("33.33"), Decimal("33.34")]
    assert sum(parts) == Decimal("100.00")


def test_installments_spread_over_months(session, cats):
    created = tx.create_transaction(
        session, kind=KIND_EXPENSE, description="TV", amount=1000, date=dt.date(2026, 1, 31),
        category_id=cats["food"].id, installments=3,
    )
    assert [t.date for t in created] == [dt.date(2026, 1, 31), dt.date(2026, 2, 28), dt.date(2026, 3, 31)]
    assert sum(t.amount for t in created) == Decimal("1000.00")
    assert len({t.installment_group for t in created}) == 1
    assert [t.installment_number for t in created] == [1, 2, 3]

    # excluir uma parcela só
    assert tx.delete_transaction(session, created[0].id) == 1
    # excluir o grupo inteiro
    assert tx.delete_transaction(session, created[1].id, whole_group=True) == 2


def test_income_cannot_be_installment(session, cats):
    with pytest.raises(ValueError):
        tx.create_transaction(session, kind=KIND_INCOME, description="x", amount=10,
                              date=dt.date(2026, 1, 1), category_id=cats["salary"].id, installments=2)


def test_update_group_fields(session, cats):
    created = tx.create_transaction(
        session, kind=KIND_EXPENSE, description="Sofá", amount=300, date=dt.date(2026, 5, 1),
        category_id=cats["food"].id, installments=3,
    )
    tx.update_transaction(
        session, created[0].id, description="Sofá sala", amount=Decimal("110"), date=dt.date(2026, 5, 2),
        category_id=cats["rent"].id, payment_method_id=cats["pix"].id, notes=None, apply_to_group=True,
    )
    session.expire_all()
    start, _ = month_bounds(2026, 5)
    rows = tx.list_transactions(session, start, dt.date(2026, 9, 1))
    assert {r.description for r in rows} == {"Sofá sala"}
    assert {r.category_id for r in rows} == {cats["rent"].id}
    assert sorted(r.amount for r in rows) == [Decimal("100.00"), Decimal("100.00"), Decimal("110.00")]


def test_month_totals_and_series(session, cats):
    tx.create_transaction(session, kind=KIND_INCOME, description="Salário", amount=5000,
                          date=dt.date(2026, 4, 5), category_id=cats["salary"].id)
    tx.create_transaction(session, kind=KIND_EXPENSE, description="Mercado", amount=800,
                          date=dt.date(2026, 4, 10), category_id=cats["food"].id)
    tx.create_transaction(session, kind=KIND_EXPENSE, description="Aluguel", amount=1500,
                          date=dt.date(2026, 4, 1), category_id=cats["rent"].id)

    totals = dashboard.month_totals(session, 2026, 4)
    assert totals == {"income": Decimal("5000.00"), "expense": Decimal("2300.00"), "balance": Decimal("2700.00")}

    by_cat = dashboard.expenses_by_category(session, 2026, 4)
    assert [c["category"] for c in by_cat] == ["Moradia", "Mercado"]

    series = dashboard.monthly_series(session, 2026, 4, months=3)
    assert [(s["month"], s["expense"]) for s in series] == [(2, 0), (3, 0), (4, Decimal("2300.00"))]
