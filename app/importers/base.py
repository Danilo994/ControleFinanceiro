"""Estruturas comuns aos leitores de extrato."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import Decimal

MONEY_RE = re.compile(r"^[+-]?\d{1,3}(?:\.\d{3})*,\d{2}$")


class StatementParseError(ValueError):
    """O PDF não pôde ser lido como extrato (formato desconhecido ou valores que não batem)."""


@dataclass(frozen=True)
class Word:
    x0: float
    x1: float
    text: str


Row = list[Word]
Page = list[Row]


@dataclass
class StatementLine:
    date: dt.date
    kind: str          # rótulo do banco, ex.: "PIX ENVIADO", "Compra de Ações"
    description: str   # contraparte / detalhe
    amount: Decimal    # positivo = entrada, negativo = saída


@dataclass
class ParsedStatement:
    bank: str                 # "itau" | "nubank"
    bank_name: str            # "Itaú" | "Nubank"
    holder: str               # titular, usado para detectar transferências entre contas próprias
    account: str              # agência/conta
    period_start: dt.date
    period_end: dt.date
    opening_balance: Decimal
    closing_balance: Decimal
    lines: list[StatementLine] = field(default_factory=list)
    # Rendimento do período que não aparece como lançamento (ex.: Nubank informa só no resumo)
    summary_yield: Decimal = Decimal("0.00")

    def check(self) -> None:
        """Garante que a leitura bate com os saldos do próprio extrato."""
        expected = self.closing_balance - self.opening_balance
        got = sum((ln.amount for ln in self.lines), Decimal("0")) + self.summary_yield
        if expected != got:
            raise StatementParseError(
                f"A leitura do extrato não bate com os saldos (saldo final − inicial = {expected}, "
                f"soma dos lançamentos = {got}). Nada foi importado."
            )


def parse_money(text: str) -> Decimal:
    """'1.234,56' / '-464,49' / '+0,03' -> Decimal."""
    t = text.strip().replace(" ", "")
    sign = -1 if t.startswith("-") else 1
    t = t.lstrip("+-").replace(".", "").replace(",", ".")
    return Decimal(t) * sign


def join_text(a: str, b: str) -> str:
    """Junta continuação de linha; palavra quebrada com hífen ('VIVO-' + 'RJ') não ganha espaço."""
    a, b = a.strip(), b.strip()
    if not a or not b:
        return a or b
    hyphenated = a.endswith("-") and len(a) > 1 and a[-2].isalnum()  # 'VIVO-' sim; 'SILVA -' não
    return f"{a}{b}" if hyphenated else f"{a} {b}"


def row_text(row: Row) -> str:
    return " ".join(w.text for w in row)
