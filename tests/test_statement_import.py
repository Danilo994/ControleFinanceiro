import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.importers import ParsedStatement, StatementLine
from app.models import KIND_EXPENSE, KIND_INCOME, Category, Investment, StatementImport, Transaction
from app.seed import seed
from app.services import investments as inv_service
from app.services import statement_import as imp
from app.services import transactions as tx_service

D = Decimal
NOV = lambda day: dt.date(2026, 11, day)  # noqa: E731


@pytest.fixture
def seeded(session):
    seed(session, None, None)
    return {(c.kind, c.name): c.id for c in session.scalars(select(Category))}


def _stmt(bank, lines, opening, summary_yield=D("0")):
    closing = opening + sum((ln.amount for ln in lines), D("0")) + summary_yield
    st = ParsedStatement(
        bank=bank, bank_name="Itaú" if bank == "itau" else "Nubank", holder="FULANO DE TAL SILVA",
        account="0320/11111-1" if bank == "itau" else "12345678-9",
        period_start=NOV(1), period_end=NOV(30), opening_balance=opening, closing_balance=closing,
        lines=lines, summary_yield=summary_yield,
    )
    st.check()
    return st


def _add(session, cats, kind, desc, amount, day, cat="Outros"):
    return tx_service.create_transaction(session, kind=kind, description=desc, amount=amount, date=NOV(day),
                                         category_id=cats[(kind, cat)])[0]


def _by_desc(plan):
    return {it.description: it for it in plan.items}


def test_itau_plan_and_apply(session, seeded):
    padaria = _add(session, seeded, KIND_EXPENSE, "Padaria Central", 35, 30, "Alimentação fora")
    loja = _add(session, seeded, KIND_EXPENSE, "Loja Exemplo Instituicao de Pagamento", "465.49", 27)
    rend = _add(session, seeded, KIND_INCOME, "Rend Pago Aplic Aut Mais", "0.42", 4, "Rendimentos")
    _add(session, seeded, KIND_EXPENSE, "Lanchonete Boa", 28, 29, "Alimentação fora")

    stmt = _stmt("itau", [
        StatementLine(NOV(29), "PAGAMENTO DE PIX QR CODE", "LANCHONETE BOA", D("-28.00")),
        StatementLine(NOV(28), "COMPRA DÉBITO", "PADARIA CENTRAL", D("-35.00")),
        StatementLine(NOV(28), "SALÁRIO", "EMPRESA X LTDA.", D("2120.05")),
        StatementLine(NOV(27), "PAGAMENTO DE PIX QR CODE", "LOJA EXEMPLO INSTITUICAO DE PAGAMENTO LTDA", D("-464.49")),
        StatementLine(NOV(20), "COMPRA DÉBITO", "POSTO CENTRAL", D("-40.00")),
        StatementLine(NOV(4), "RENDIMENTOS", "REND PAGO APLIC AUT MAIS", D("0.42")),
        StatementLine(NOV(4), "PIX ENVIADO", "FULANO DE TAL SILVA", D("-1000.00")),
    ], opening=D("6000.00"))

    plan = imp.build_plan(session, stmt, "sha-itau")
    items = _by_desc(plan)
    assert items["Lanchonete Boa"].action == imp.ACTION_EXISTS and not items["Lanchonete Boa"].include
    assert items["Padaria Central"].action == imp.ACTION_FIX and "data 30/11 → 28/11" in items["Padaria Central"].status
    assert items["Loja Exemplo Instituicao de Pagamento Ltda"].action == imp.ACTION_FIX
    assert "valor" in items["Loja Exemplo Instituicao de Pagamento Ltda"].status
    assert items["Rend Pago Aplic Aut Mais"].action == imp.ACTION_YIELD and items["Rend Pago Aplic Aut Mais"].include
    assert items["Fulano de Tal Silva"].action == imp.ACTION_TRANSFER and not items["Fulano de Tal Silva"].include
    posto = items["Posto Central"]
    assert posto.action == imp.ACTION_NEW and posto.category_id == seeded[(KIND_EXPENSE, "Transporte")]
    salario = items["Empresa X Ltda"]
    assert salario.kind == KIND_INCOME and salario.category_id == seeded[(KIND_INCOME, "Salário")]
    assert plan.account_yield == D("0.42")

    counts = imp.apply_plan(session, plan, plan.items)
    assert counts == {"lancamentos": 2, "corrigidos": 2, "removidos": 1, "conta": 1}
    session.expire_all()
    assert session.get(Transaction, padaria.id).date == NOV(28)
    assert session.get(Transaction, loja.id).amount == D("464.49")
    assert session.get(Transaction, rend.id) is None
    assert not session.scalar(select(Transaction).where(Transaction.description.like("Fulano%")))

    [conta] = [p for p in inv_service.positions(session) if p.name == "Conta Itaú"]
    assert conta.balance == stmt.closing_balance
    assert conta.gain == D("0.42")  # rendimento da conta = rendimentos do extrato

    # mesmo extrato de novo: bloqueado
    again = imp.build_plan(session, stmt, "sha-itau")
    assert again.conflict is not None
    with pytest.raises(ValueError):
        imp.apply_plan(session, again, again.items)

    # desfazer: some o que foi criado; a correção feita antes permanece
    [rec] = imp.list_imports(session)
    imp.undo_import(session, rec.id)
    session.expire_all()
    assert session.scalar(select(StatementImport)) is None
    assert not session.scalar(select(Transaction).where(Transaction.description == "Posto Central"))
    assert session.get(Transaction, padaria.id).date == NOV(28)
    assert not [p for p in inv_service.positions(session) if p.name == "Conta Itaú"]  # removida (ficou vazia)


def test_nubank_investments_and_proventos(session, seeded):
    stmt = _stmt("nubank", [
        StatementLine(NOV(3), "Crédito em conta", "", D("1.19")),
        StatementLine(NOV(4), "Transferência recebida pelo Pix", "FULANO DE TAL SILVA - ITAÚ UNIBANCO", D("1000.00")),
        StatementLine(NOV(4), "Compra de Ações", "BBAS3", D("3.06")),
        StatementLine(NOV(4), "Compra de Ações", "BBAS3", D("-298.90")),
        StatementLine(NOV(6), "Compra de FII", "RZTR11", D("2.72")),
        StatementLine(NOV(6), "Compra de FII", "RZTR11", D("-273.21")),
    ], opening=D("144.87"), summary_yield=D("0.03"))

    plan = imp.build_plan(session, stmt, "sha-nu")
    items = _by_desc(plan)
    assert items["BBAS3"].action == imp.ACTION_INVEST and items["BBAS3"].amount == D("295.84")
    assert "sobra devolvida" in items["BBAS3"].status
    assert items["RZTR11"].amount == D("270.49") and items["RZTR11"].asset_type == "FII"
    credito = items["Crédito em Conta"]
    assert credito.kind == KIND_INCOME and credito.category_id == seeded[(KIND_INCOME, "Rendimentos")]
    assert items["Fulano de Tal Silva"].action == imp.ACTION_TRANSFER

    counts = imp.apply_plan(session, plan, plan.items)
    assert counts == {"investimentos": 2, "lancamentos": 1, "conta": 1}
    bbas3 = session.scalar(select(Investment).where(Investment.account_key == "ticker:BBAS3"))
    assert (bbas3.name, bbas3.type, bbas3.institution) == ("BBAS3", "Ações", "Nubank")
    pos = {p.name: p for p in inv_service.positions(session)}
    assert pos["BBAS3"].invested == D("295.84")
    assert pos["Conta Nubank"].balance == stmt.closing_balance and pos["Conta Nubank"].gain == D("0.03")


def test_next_month_continues_account_balance(session, seeded):
    nov = _stmt("itau", [StatementLine(NOV(5), "RENDIMENTOS", "REND PAGO", D("1.00"))], opening=D("100.00"))
    imp.apply_plan(session, imp.build_plan(session, nov, "a"), [])
    dec_lines = [StatementLine(dt.date(2026, 12, 5), "RENDIMENTOS", "REND PAGO", D("2.00")),
                 StatementLine(dt.date(2026, 12, 6), "COMPRA DÉBITO", "LOJA", D("-50.00"))]
    dec = ParsedStatement("itau", "Itaú", "FULANO DE TAL SILVA", "0320/11111-1", dt.date(2026, 12, 1),
                          dt.date(2026, 12, 31), D("101.00"), D("53.00"), dec_lines)
    plan = imp.build_plan(session, dec, "b")
    assert plan.conflict is None
    imp.apply_plan(session, plan, plan.items)
    [conta] = [p for p in inv_service.positions(session) if p.name == "Conta Itaú"]
    assert conta.balance == D("53.00")
    assert conta.gain == D("3.00")  # 1,00 de novembro + 2,00 de dezembro


def test_helpers():
    assert imp.pretty("TV RIO SUL LTDA.") == "Tv Rio Sul Ltda"
    assert imp.pretty("LOJA EXEMPLO INSTITUICAO DE PAGAMENTO") == "Loja Exemplo Instituicao de Pagamento"
    assert imp.is_own_transfer("Fulano de Tal Silva", "FULANO DE TAL SILVA - •••.000 - ITAÚ")
    assert not imp.is_own_transfer("Fulano de Tal Silva", "BELTRANA DE SOUZA")
    assert imp.similar("Lanchonete Boa", "LANCHONETE BOA LTDA")
    assert not imp.similar("Pizzaria Bella", "Posto Central")
