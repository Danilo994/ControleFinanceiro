"""Leitor do extrato de conta corrente do Itaú (PDF "Extrato conta corrente").

Colunas: Data | Lançamentos | Descrição | Valor (R$) | Saldo (R$). Descrições longas
continuam nas linhas de baixo, sem data. Linhas só com data + saldo são o saldo do dia.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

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

DATE_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")
STOP_MARKERS = ("Posição consolidada", "Limites", "Aviso")


@dataclass
class _Columns:
    kind_x: float
    desc_x: float
    value_right: float
    saldo_right: float


def _date(text: str) -> dt.date:
    return dt.datetime.strptime(text, "%d/%m/%Y").date()


def _header(row) -> _Columns | None:
    texts = [w.text for w in row]
    if not {"Data", "Descrição", "Saldo"} <= set(texts) or "Lançamentos" not in texts:
        return None
    rs = [w for w in row if w.text == "(R$)"]
    if len(rs) < 2:
        return None
    by_text = {w.text: w for w in row}
    return _Columns(by_text["Lançamentos"].x0, by_text["Descrição"].x0, rs[0].x1, rs[-1].x1)


def is_itau(pages: list[Page]) -> bool:
    text = " ".join(row_text(r) for p in pages[:1] for r in p)
    return "Extrato conta corrente" in text and "agência:" in text


def parse(pages: list[Page]) -> ParsedStatement:
    if not pages or not pages[0]:
        raise StatementParseError("PDF vazio.")
    first_rows = pages[0]
    holder = row_text(first_rows[0])

    account = period = None
    for row in first_rows:
        t = row_text(row)
        if account is None and (m := re.search(r"agência:\s*(\d+)\s+conta:\s*([\d-]+)", t)):
            account = f"{m.group(1)}/{m.group(2)}"
        if period is None and (m := re.search(r"(\d{2}/\d{2}/\d{4})\s+até\s+(\d{2}/\d{2}/\d{4})", t)):
            period = (_date(m.group(1)), _date(m.group(2)))
    if not account or not period:
        raise StatementParseError("Não encontrei agência/conta ou período no extrato do Itaú.")

    lines: list[StatementLine] = []
    balances: list[tuple[dt.date, object]] = []
    done = False
    for page in pages:
        if done:
            break
        cols: _Columns | None = None
        current: StatementLine | None = None
        last_date: dt.date | None = None
        for row in page:
            header = _header(row)
            if header:
                cols, current = header, None
                continue
            if cols is None:
                continue
            if row_text(row).startswith(STOP_MARKERS):
                done = True
                break

            date = value = saldo = None
            kind_words: list[str] = []
            desc_words: list[str] = []
            for w in row:
                if DATE_RE.match(w.text) and w.x0 < cols.kind_x - 3:
                    date = _date(w.text)
                elif MONEY_RE.match(w.text) and w.x0 >= cols.desc_x:
                    if abs(w.x1 - cols.value_right) <= abs(w.x1 - cols.saldo_right):
                        value = parse_money(w.text)
                    else:
                        saldo = parse_money(w.text)
                elif w.x0 < cols.desc_x - 3:
                    kind_words.append(w.text)
                else:
                    desc_words.append(w.text)

            if date:
                last_date = date
            if value is not None:
                if last_date is None:
                    raise StatementParseError("Lançamento sem data no extrato do Itaú.")
                current = StatementLine(last_date, " ".join(kind_words), " ".join(desc_words), value)
                lines.append(current)
            elif saldo is not None and date and not kind_words and not desc_words:
                balances.append((date, saldo))
                current = None
            elif (kind_words or desc_words) and current is not None and date is None:
                if kind_words:
                    current.kind = join_text(current.kind, " ".join(kind_words))
                if desc_words:
                    current.description = join_text(current.description, " ".join(desc_words))

    start, end = period
    before = [b for b in balances if b[0] < start]
    upto = [b for b in balances if b[0] <= end]
    if not before or not upto:
        raise StatementParseError("Não encontrei os saldos inicial/final no extrato do Itaú.")
    opening = max(before, key=lambda b: b[0])[1]
    closing = max(upto, key=lambda b: b[0])[1]

    stmt = ParsedStatement(
        bank="itau",
        bank_name="Itaú",
        holder=holder,
        account=account,
        period_start=start,
        period_end=end,
        opening_balance=opening,
        closing_balance=closing,
        lines=[ln for ln in lines if start <= ln.date <= end],
    )
    stmt.check()
    return stmt
