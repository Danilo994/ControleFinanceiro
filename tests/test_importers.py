"""Leitores de extrato com páginas sintéticas (mesmas colunas dos PDFs reais, dados fictícios)."""
import datetime as dt
from decimal import Decimal

import pytest

from app.importers import StatementParseError, parse_pages
from app.importers.base import Word, join_text, parse_money
from app.importers.pdfwords import group_rows

D = Decimal


CHAR_W = 4.5  # largura média de caractere nos PDFs reais (~9pt)


def W(x0, text, x1=None):
    return Word(x0, x1 if x1 is not None else x0 + CHAR_W * len(text), text)


def words(x0, text, step=None):
    """Várias palavras a partir de x0, separadas."""
    out, x = [], x0
    for t in text.split():
        out.append(W(x, t))
        x += CHAR_W * len(t) + 2
    return out


# ------------------------------------------------------------------ Itaú

ITAU_HEADER = [W(40, "Data"), W(100, "Lançamentos"), W(256, "Descrição"), W(416, "Valor"),
               W(445, "(R$)", 467), W(500, "Saldo"), W(531, "(R$)", 552)]


def itau_pages(closing="1.365,10"):
    page1 = [
        words(441, "FULANO DE TAL SILVA"),
        words(340, "CPF: 000.000.000-00") + [W(429, "agência:"), W(465, "0320"), W(491, "conta:"), W(519, "11111-1")],
        words(40, "Extrato conta corrente"),
        words(40, "Período de visualização: 01/11/2026 até 30/11/2026"),
        ITAU_HEADER,
        [W(40, "30/11/2026"), W(513, closing, 552)],
        [W(40, "28/11/2026"), *words(100, "SALÁRIO"), *words(256, "EMPRESA X LTDA."), W(429, "500,00", 467)],
        [W(40, "27/11/2026"), *words(100, "COMPRA DÉBITO"), *words(256, "PAGAMENTOCONTA VIVO-"), W(436, "-35,00", 467)],
        words(256, "RJ"),
    ]
    page2 = [
        ITAU_HEADER,
        [W(40, "05/11/2026"), *words(100, "RENDIMENTOS"), *words(256, "REND PAGO APLIC AUT"), W(447, "0,10", 467)],
        words(256, "MAIS"),
        [W(40, "04/11/2026"), *words(100, "PIX ENVIADO"), *words(256, "FULANO DE TAL"), W(428, "-100,00", 467)],
        words(256, "SILVA"),
        [W(40, "31/10/2026"), W(509, "1.000,00", 552)],
        words(40, "Posição consolidada"),
        [W(40, "saldo"), W(509, "9.999,99", 552)],
    ]
    return [page1, page2]


def test_itau_parse():
    st = parse_pages(itau_pages())
    assert (st.bank, st.holder, st.account) == ("itau", "FULANO DE TAL SILVA", "0320/11111-1")
    assert (st.period_start, st.period_end) == (dt.date(2026, 11, 1), dt.date(2026, 11, 30))
    assert (st.opening_balance, st.closing_balance) == (D("1000.00"), D("1365.10"))
    assert [(ln.date.day, ln.kind, ln.description, ln.amount) for ln in st.lines] == [
        (28, "SALÁRIO", "EMPRESA X LTDA.", D("500.00")),
        (27, "COMPRA DÉBITO", "PAGAMENTOCONTA VIVO-RJ", D("-35.00")),
        (5, "RENDIMENTOS", "REND PAGO APLIC AUT MAIS", D("0.10")),
        (4, "PIX ENVIADO", "FULANO DE TAL SILVA", D("-100.00")),
    ]


def test_itau_rejects_when_balances_do_not_match():
    with pytest.raises(StatementParseError, match="não bate"):
        parse_pages(itau_pages(closing="1.365,11"))


# ------------------------------------------------------------------ Nubank

def nubank_pages(closing="113,09"):
    header = [
        words(432, "Fulano de Tal Silva"),
        words(363, "CPF •••.000.000-•• Agência 0001 Conta"),
        [W(492, "12345678-9")],
        words(57, "01 DE NOVEMBRO DE 2026 a 30 DE NOVEMBRO DE 2026"),
    ]
    page1 = header + [
        [*words(340, "Saldo inicial"), W(507, "100,00")],
        [*words(340, "Rendimento líquido"), W(511, "+0,03")],
        [*words(340, "Saldo final do período"), W(514, closing)],
        [W(57, "Movimentações")],
        [W(58, "04"), W(70, "NOV"), W(90, "2026"), *words(120, "Total de entradas"), W(493, "+"), W(499, "1.003,06")],
        [*words(120, "Transferência recebida pelo Pix"), *words(262, "FULANO DE TAL SILVA -"), W(498, "1.000,00")],
        words(262, "ITAÚ UNIBANCO S.A."),
        [*words(120, "Compra de Ações"), W(262, "BBAS3"), W(516, "3,06")],
        [*words(120, "Total de saídas"), W(500, "-"), W(504, "1.000,00")],
        [*words(120, "Compra de Ações"), W(262, "BBAS3"), W(506, "1.000,00")],
        [W(57, "Tem"), *words(73, "alguma dúvida? Mande uma mensagem para nosso time")],
        [*words(57, "Nu Financeira S.A."), *words(340, "Nu Pagamentos S.A.")],
    ]
    page2 = header + [
        [W(58, "09"), W(71, "NOV"), W(90, "2026"), *words(120, "Total de entradas"), W(501, "+"), W(507, "10,00")],
        [*words(120, "Crédito em conta"), W(509, "10,00")],
        words(57, "O saldo líquido corresponde ao total"),
    ]
    return [page1, page2]


def test_nubank_parse():
    st = parse_pages(nubank_pages())
    assert (st.bank, st.account, st.summary_yield) == ("nubank", "12345678-9", D("0.03"))
    assert (st.opening_balance, st.closing_balance) == (D("100.00"), D("113.09"))
    assert [(ln.date.day, ln.kind, ln.description, ln.amount) for ln in st.lines] == [
        (4, "Transferência recebida pelo Pix", "FULANO DE TAL SILVA - ITAÚ UNIBANCO S.A.", D("1000.00")),
        (4, "Compra de Ações", "BBAS3", D("3.06")),
        (4, "Compra de Ações", "BBAS3", D("-1000.00")),
        (9, "Crédito em conta", "", D("10.00")),
    ]


def test_nubank_rejects_when_balances_do_not_match():
    with pytest.raises(StatementParseError):
        parse_pages(nubank_pages(closing="113,10"))


def test_unknown_format():
    with pytest.raises(StatementParseError, match="não reconhecido"):
        parse_pages([[words(40, "Um PDF qualquer")]])


# ------------------------------------------------------------------ utilitários

def test_helpers():
    assert parse_money("1.234,56") == D("1234.56")
    assert parse_money("-464,49") == D("-464.49")
    assert parse_money("+0,03") == D("0.03")
    assert join_text("VIVO-", "RJ") == "VIVO-RJ"
    assert join_text("LOJA EXEMPLO INSTITUICAO DE", "PAGAMENTO") == "LOJA EXEMPLO INSTITUICAO DE PAGAMENTO"
    assert join_text("FULANO -", "ITAÚ") == "FULANO - ITAÚ"


def test_group_rows_merges_close_tops():
    a, b, c = W(40, "27/11/2026"), W(100, "COMPRA"), W(256, "LOJA")
    rows = group_rows([b, a, c], [583.0, 582.0, 600.0])
    assert [[w.text for w in r] for r in rows] == [["27/11/2026", "COMPRA"], ["LOJA"]]
