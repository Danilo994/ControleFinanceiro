import datetime as dt
from decimal import Decimal

from app.models import MOV_DEPOSIT, MOV_WITHDRAW
from app.services import investments as inv_service

D = Decimal


def test_compute_position_without_snapshot():
    movs = [(dt.date(2026, 1, 1), MOV_DEPOSIT, D("1000")), (dt.date(2026, 2, 1), MOV_WITHDRAW, D("200"))]
    assert inv_service.compute_position(movs, []) == (D("800"), D("800"), None)


def test_compute_position_with_snapshot_and_later_movements():
    movs = [
        (dt.date(2026, 1, 1), MOV_DEPOSIT, D("1000")),
        (dt.date(2026, 3, 1), MOV_DEPOSIT, D("500")),   # depois do saldo informado
    ]
    snaps = [(dt.date(2026, 1, 31), D("1010")), (dt.date(2026, 2, 28), D("1025"))]
    invested, balance, last = inv_service.compute_position(movs, snaps)
    assert invested == D("1500")
    assert balance == D("1525")
    assert last == dt.date(2026, 2, 28)

    # na data de 15/02 só vale o saldo de janeiro
    invested, balance, last = inv_service.compute_position(movs, snaps, as_of=dt.date(2026, 2, 15))
    assert (invested, balance, last) == (D("1000"), D("1010"), dt.date(2026, 1, 31))


def test_positions_and_history(session):
    cdb = inv_service.save_investment(session, name="CDB 110%", type="Renda fixa (CDB, LCI, LCA)",
                                      institution="Banco X")
    inv_service.add_movement(session, cdb.id, date=dt.date(2026, 1, 10), kind=MOV_DEPOSIT, amount=2000)
    inv_service.set_balance(session, cdb.id, date=dt.date(2026, 2, 28), balance=2030)
    inv_service.set_balance(session, cdb.id, date=dt.date(2026, 2, 28), balance=2040)  # substitui

    [pos] = inv_service.positions(session)
    assert pos.invested == D("2000.00")
    assert pos.balance == D("2040.00")
    assert pos.gain == D("40.00")
    assert round(pos.gain_pct, 4) == 0.02

    hist = inv_service.history(session, months=3, today=dt.date(2026, 3, 15))
    assert [(h["date"], h["balance"]) for h in hist] == [
        (dt.date(2026, 1, 31), D("2000.00")),
        (dt.date(2026, 2, 28), D("2040.00")),
        (dt.date(2026, 3, 15), D("2040.00")),
    ]


def test_delete_investment_cascades(session):
    inv = inv_service.save_investment(session, name="BTC", type="Cripto", institution=None)
    inv_service.add_movement(session, inv.id, date=dt.date(2026, 1, 1), kind=MOV_DEPOSIT, amount=100)
    inv_service.delete_investment(session, inv.id)
    assert inv_service.positions(session, include_inactive=True) == []
