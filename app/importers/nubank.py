"""Leitor do extrato da conta Nubank (PDF "Movimentações").

Cada dia tem blocos "Total de entradas" / "Total de saídas" seguidos dos lançamentos.
Colunas: data | tipo | detalhe | valor. Detalhes longos continuam nas linhas de baixo.
O rendimento da conta aparece só no resumo ("Rendimento líquido").
"""
from __future__ import annotations

import datetime as dt
import re

from app.importers.base import (
    MONEY_RE,
    Page,
    ParsedStatement,
    StatementLine,
    StatementParseError,
    join_text,
    parse_money,
    row_text,
)

MONTHS_ABBR = {"JAN": 1, "FEV": 2, "MAR": 3, "ABR": 4, "MAI": 5, "JUN": 6,
               "JUL": 7, "AGO": 8, "SET": 9, "OUT": 10, "NOV": 11, "DEZ": 12}
MONTHS_FULL = {"JANEIRO": 1, "FEVEREIRO": 2, "MARÇO": 3, "MARCO": 3, "ABRIL": 4, "MAIO": 5,
               "JUNHO": 6, "JULHO": 7, "AGOSTO": 8, "SETEMBRO": 9, "OUTUBRO": 10,
               "NOVEMBRO": 11, "DEZEMBRO": 12}

KIND_X = 115     # início da coluna "tipo"
DETAIL_X = 255   # início da coluna "detalhe"
AMOUNT_X = 480   # valores ficam à direita disto
SUMMARY_X = 330  # resumo (saldo inicial/final, rendimento) fica à direita disto


def is_nubank(pages: list[Page]) -> bool:
    text = " ".join(row_text(r) for p in pages[:1] for r in p)
    return "Movimentações" in text and ("Nu Pagamentos" in text or "nubank.com.br" in text)


def _row_date(row) -> tuple[dt.date | None, list]:
    """Se a linha começa com 'DD MON AAAA' na coluna de data, devolve a data e o resto da linha."""
    if len(row) >= 3 and row[0].x0 < KIND_X:
        d, m, y = row[0].text, row[1].text.upper(), row[2].text
        if d.isdigit() and m in MONTHS_ABBR and y.isdigit() and len(y) == 4:
            return dt.date(int(y), MONTHS_ABBR[m], int(d)), row[3:]
    return None, row


def parse(pages: list[Page]) -> ParsedStatement:
    if not pages or not pages[0]:
        raise StatementParseError("PDF vazio.")
    first = pages[0]
    holder = row_text(first[0])

    account = None
    for row in first[:4]:
        for w in row:
            if re.fullmatch(r"\d{5,}-\d", w.text):
                account = w.text

    period = None
    summary: dict[str, object] = {}
    for row in first:
        t = row_text(row)
        m = re.search(r"(\d{2}) DE (\w+) DE (\d{4}) a (\d{2}) DE (\w+) DE (\d{4})", t)
        if period is None and m and m.group(2).upper() in MONTHS_FULL and m.group(5).upper() in MONTHS_FULL:
            period = (dt.date(int(m.group(3)), MONTHS_FULL[m.group(2).upper()], int(m.group(1))),
                      dt.date(int(m.group(6)), MONTHS_FULL[m.group(5).upper()], int(m.group(4))))
        right = [w for w in row if w.x0 >= SUMMARY_X]
        label = " ".join(w.text for w in right if not MONEY_RE.match(w.text))
        values = [parse_money(w.text) for w in right if MONEY_RE.match(w.text)]
        if values and label in ("Saldo inicial", "Rendimento líquido", "Saldo final do período"):
            summary.setdefault(label, values[-1])
    if not account or not period:
        raise StatementParseError("Não encontrei a conta ou o período no extrato do Nubank.")
    if "Saldo inicial" not in summary or "Saldo final do período" not in summary:
        raise StatementParseError("Não encontrei os saldos inicial/final no extrato do Nubank.")

    lines: list[StatementLine] = []
    started = False
    date: dt.date | None = None
    sign = 1
    for page in pages:
        current: StatementLine | None = None  # continuação só vale na mesma página
        for row in page:
            if row_text(row) == "Movimentações":
                started = True
                continue
            if not started:
                continue
            row_date, rest = _row_date(row)
            if row_date:
                date = row_date
            kind = " ".join(w.text for w in rest if KIND_X - 5 <= w.x0 < DETAIL_X - 5)
            detail = " ".join(w.text for w in rest if DETAIL_X - 5 <= w.x0 < AMOUNT_X)
            money = [w.text for w in rest if w.x0 >= AMOUNT_X and MONEY_RE.match(w.text.lstrip("+-") or "x")]

            if kind.startswith("Total de entradas"):
                sign, current = 1, None
                continue
            if kind.startswith("Total de saídas"):
                sign, current = -1, None
                continue
            if kind and money and date:
                amount = abs(parse_money(money[-1])) * sign
                current = StatementLine(date, kind, detail, amount)
                lines.append(current)
            elif (not row_date and not kind and not money and detail and current is not None
                  and all(w.x0 >= DETAIL_X - 10 for w in rest)):
                current.description = join_text(current.description, detail)

    stmt = ParsedStatement(
        bank="nubank",
        bank_name="Nubank",
        holder=holder,
        account=account,
        period_start=period[0],
        period_end=period[1],
        opening_balance=summary["Saldo inicial"],
        closing_balance=summary["Saldo final do período"],
        lines=lines,
        summary_yield=summary.get("Rendimento líquido", parse_money("0,00")),
    )
    stmt.check()
    return stmt
