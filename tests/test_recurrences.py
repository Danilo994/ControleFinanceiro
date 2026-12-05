import datetime as dt
from decimal import Decimal

from sqlalchemy import select

from app.models import KIND_EXPENSE, Transaction
from app.services import recurrences as rec_service


def _rent(session, cats, **kw):
    params = dict(
        kind=KIND_EXPENSE, description="Aluguel", amount=1500, category_id=cats["rent"].id,
        payment_method_id=None, day_of_month=31, start_date=dt.date(2026, 1, 10),
    )
    params.update(kw)
    return rec_service.create_recurrence(session, **params)


def _dates(session):
    return sorted(session.scalars(select(Transaction.date)))


def test_generation_is_idempotent(session, cats):
    _rent(session, cats)
    assert rec_service.generate_until(session, dt.date(2026, 3, 31)) == 3
    assert _dates(session) == [dt.date(2026, 1, 31), dt.date(2026, 2, 28), dt.date(2026, 3, 31)]
    # rodar de novo não duplica
    assert rec_service.generate_until(session, dt.date(2026, 3, 31)) == 0
    # avança um mês
    assert rec_service.generate_until(session, dt.date(2026, 4, 30)) == 1


def test_deleted_occurrence_is_not_recreated(session, cats):
    _rent(session, cats)
    rec_service.generate_until(session, dt.date(2026, 2, 28))
    first = session.scalar(select(Transaction).order_by(Transaction.date))
    session.delete(first)
    session.flush()
    rec_service.generate_until(session, dt.date(2026, 2, 28))
    assert _dates(session) == [dt.date(2026, 2, 28)]


def test_end_date_and_projection(session, cats):
    _rent(session, cats, day_of_month=5, end_date=dt.date(2026, 6, 30))
    rec_service.generate_until(session, dt.date(2026, 3, 31))
    proj = rec_service.projected(session, dt.date(2026, 4, 1), dt.date(2026, 8, 1))
    assert [p.date for p in proj] == [dt.date(2026, 4, 5), dt.date(2026, 5, 5), dt.date(2026, 6, 5)]
    assert all(p.amount == Decimal("1500.00") for p in proj)


def test_inactive_and_delete(session, cats):
    rec = _rent(session, cats)
    rec_service.generate_until(session, dt.date(2026, 2, 28))
    rec_service.delete_recurrence(session, rec.id, delete_from=dt.date(2026, 2, 1))
    remaining = list(session.scalars(select(Transaction)))
    assert [t.date for t in remaining] == [dt.date(2026, 1, 31)]
    assert remaining[0].recurrence_id is None
