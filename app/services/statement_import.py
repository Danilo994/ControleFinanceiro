"""Importação de extratos: monta a prévia (o que fazer com cada linha) e aplica.

Regras:
- Transferência entre contas do próprio titular (Pix Itaú -> Nubank): ignorada.
- Rendimento da conta (Itaú "REND PAGO APLIC AUT"; Nubank "Rendimento líquido"): não vira
  receita; vai para o saldo da conta, registrada como investimento "Conta <banco>", cujo
  rendimento passa a ser exatamente esses valores. Se já houver receita igual lançada à mão,
  a prévia propõe removê-la.
- Compra/venda de ações e FIIs (Nubank): aporte/resgate num investimento por ativo, com a sobra
  devolvida já descontada.
- Demais linhas: despesas e receitas. Lançamentos que já existem (mesmo valor e data próxima,
  descrição parecida) não são duplicados; se data ou valor divergirem, a prévia propõe corrigir.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.importers import ParsedStatement, StatementLine
from app.models import (
    KIND_EXPENSE,
    KIND_INCOME,
    MOV_DEPOSIT,
    MOV_WITHDRAW,
    Category,
    Investment,
    InvestmentMovement,
    InvestmentSnapshot,
    PaymentMethod,
    StatementImport,
    Transaction,
)
from app.services import investments as inv_service

ACTION_NEW = "novo"
ACTION_EXISTS = "existe"
ACTION_FIX = "corrigir"
ACTION_TRANSFER = "transferencia"
ACTION_YIELD = "rendimento"
ACTION_INVEST = "investimento"

ACCOUNT_TYPE = "Poupança / conta"
ZERO = Decimal("0.00")
MATCH_WINDOW_DAYS = 5

STOPWORDS = {
    "de", "da", "do", "das", "dos", "e", "ltda", "sa", "me", "eireli", "epp",
    "pagamento", "pagamentos", "instituicao", "tecnologia", "intermediacao",
    "administradora", "brasil", "comercio", "servicos", "pix", "qr", "code",
}
CONNECTORS = {"de", "da", "do", "das", "dos", "e", "em", "no", "na", "para", "a", "o"}

INVEST_RE = re.compile(r"^(Compra|Venda) de (Ações|FII|ETF|BDR|Fundos?)\b", re.IGNORECASE)
ASSET_TYPES = {"ações": "Ações", "fii": "FII", "etf": "ETF", "bdr": "Ações", "fundo": "Fundos", "fundos": "Fundos"}

# (palavras-chave na descrição, categoria sugerida) quando não há histórico
KEYWORD_CATEGORIES = [
    (("posto", "combust", "uber", "99app", "estacion", "pedagio"), "Transporte"),
    (("farmacia", "drogaria", "drogasil", "pacheco", "raia"), "Saúde"),
    (("padaria", "restaurante", "lanchonete", "ifood", "pizzaria", "bar ", "cafe"), "Alimentação fora"),
    (("mercado", "supermerc", "atacad", "hortifruti", "assai", "carrefour", "guanabara"), "Mercado"),
    (("vivo", "claro", "tim ", "light", "enel", "cedae", "sabesp", "internet", "energia"), "Contas (luz, água, internet)"),
    (("netflix", "spotify", "prime", "disney", "youtube", "hbo", "globoplay", "icloud"), "Assinaturas"),
    (("seguro", "iof", "tarifa", "anuidade", "imposto"), "Impostos e taxas"),
]


# ---------------------------------------------------------------- texto

def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def key_tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", _normalize(text)) if t not in STOPWORDS and len(t) > 1]


def similar(a: str, b: str) -> bool:
    return bool(set(key_tokens(a)) & set(key_tokens(b)))


def pretty(text: str) -> str:
    """'PADARIA CENTRAL' -> 'Padaria Central' (conectivos em minúsculo)."""
    words = text.strip().rstrip(".").split()
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        out.append(lw if i and lw in CONNECTORS else lw[:1].upper() + lw[1:])
    return " ".join(out)


def is_own_transfer(holder: str, description: str) -> bool:
    holder_tokens = [t for t in re.findall(r"[a-z]+", _normalize(holder)) if len(t) >= 3]
    desc_tokens = set(re.findall(r"[a-z]+", _normalize(description)))
    return bool(holder_tokens) and all(t in desc_tokens for t in holder_tokens)


def is_account_yield(stmt: ParsedStatement, line: StatementLine) -> bool:
    return stmt.bank == "itau" and _normalize(line.kind).startswith("rendimento")


def account_key(stmt: ParsedStatement) -> str:
    return f"{stmt.bank}:{stmt.account}"


def account_name(stmt: ParsedStatement) -> str:
    return f"Conta {stmt.bank_name}"


def _line_description(stmt: ParsedStatement, line: StatementLine) -> str:
    text = line.description or line.kind
    if stmt.bank == "nubank" and " - " in text:  # "FULANO - •••.123.456-•• - BANCO ..."
        text = text.split(" - ")[0]
    return pretty(text)[:120]


# ---------------------------------------------------------------- prévia

@dataclass
class PlanItem:
    action: str
    include: bool
    date: dt.date
    kind: str                       # despesa/receita (ou o que viraria, se importado como lançamento)
    description: str
    amount: Decimal                 # sempre positivo
    category_id: int | None
    payment_method_id: int | None
    status: str
    bank_kind: str = ""
    match_id: int | None = None     # lançamento existente relacionado
    ticker: str | None = None
    asset_type: str | None = None
    invest_kind: str | None = None  # aporte/resgate


@dataclass
class ImportPlan:
    statement: ParsedStatement
    file_sha256: str
    items: list[PlanItem] = field(default_factory=list)
    account_name: str = ""
    account_key: str = ""
    account_yield: Decimal = ZERO
    conflict: StatementImport | None = None


class _Suggester:
    """Sugere categoria e forma de pagamento: histórico > regras > 'Outros'."""

    def __init__(self, session: Session):
        self.cats = {(c.kind, _normalize(c.name)): c.id for c in session.scalars(select(Category))}
        self.pms = {_normalize(p.name): p.id for p in session.scalars(select(PaymentMethod))}
        self.history: dict[tuple[str, str], tuple[int, int | None]] = {}
        rows = session.execute(
            select(Transaction.kind, Transaction.description, Transaction.category_id,
                   Transaction.payment_method_id).order_by(Transaction.date.desc(), Transaction.id.desc())
        )
        for kind, desc, cat, pm in rows:
            toks = key_tokens(desc)
            for key in ([" ".join(toks)] if toks else []) + toks[:1]:
                self.history.setdefault((kind, key), (cat, pm))

    def category(self, kind: str, name: str) -> int | None:
        return self.cats.get((kind, _normalize(name))) or self.cats.get((kind, "outros"))

    def payment(self, name: str) -> int | None:
        return self.pms.get(_normalize(name))

    def suggest(self, kind: str, description: str, bank_kind: str) -> tuple[int | None, int | None]:
        toks = key_tokens(description)
        for key in ([" ".join(toks)] if toks else []) + toks[:1]:
            if (kind, key) in self.history:
                return self.history[(kind, key)]
        bk = _normalize(bank_kind)
        pm = None
        if "pix" in bk:
            pm = self.payment("Pix")
        elif "debito" in bk:
            pm = self.payment("Cartão de débito")
        elif "boleto" in bk:
            pm = self.payment("Boleto")
        if kind == KIND_INCOME:
            if "salario" in bk:
                return self.category(kind, "Salário"), pm
            if "credito em conta" in bk:
                return self.category(kind, "Rendimentos"), pm
            return self.category(kind, "Outros"), pm
        text = f" {_normalize(description)} "
        for keywords, cat_name in KEYWORD_CATEGORIES:
            if any(k in text for k in keywords):
                return self.category(kind, cat_name), pm
        return self.category(kind, "Outros"), pm


def _find_conflict(session: Session, stmt: ParsedStatement, sha: str) -> StatementImport | None:
    return session.scalar(
        select(StatementImport).where(
            (StatementImport.file_sha256 == sha)
            | (
                (StatementImport.bank == stmt.bank)
                & (StatementImport.account == stmt.account)
                & (StatementImport.period_start <= stmt.period_end)
                & (StatementImport.period_end >= stmt.period_start)
            )
        )
    )


def _fmt_money(v: Decimal) -> str:
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def _match_existing(session: Session, stmt: ParsedStatement, items: list[PlanItem]) -> None:
    """Liga as linhas do extrato a lançamentos já existentes (sem duplicar e sem repetir)."""
    lo = stmt.period_start - dt.timedelta(days=MATCH_WINDOW_DAYS)
    hi = stmt.period_end + dt.timedelta(days=MATCH_WINDOW_DAYS)
    existing = list(session.scalars(select(Transaction).where(Transaction.date >= lo, Transaction.date <= hi)))

    pairs = []
    for idx, item in enumerate(items):
        if item.action not in (ACTION_NEW, ACTION_YIELD):
            continue
        for tx in existing:
            if tx.kind != item.kind:
                continue
            dd = abs((tx.date - item.date).days)
            diff = abs(tx.amount - item.amount)
            sim = similar(tx.description, item.description)
            if item.action == ACTION_YIELD:
                score = 3 if (diff == 0 and dd <= MATCH_WINDOW_DAYS and sim) else 0
            elif diff == 0 and dd == 0:
                score = 3 if sim else 2.5
            elif diff == 0 and sim and dd <= MATCH_WINDOW_DAYS:
                score = 2
            elif sim and dd <= 3 and diff <= max(Decimal("2.00"), item.amount * Decimal("0.02")):
                score = 1
            else:
                score = 0
            if score:
                pairs.append((-score, dd, diff, idx, tx))

    used_items: set[int] = set()
    used_tx: set[int] = set()
    for _, dd, diff, idx, tx in sorted(pairs, key=lambda p: (p[0], p[1], p[2])):
        if idx in used_items or tx.id in used_tx:
            continue
        used_items.add(idx)
        used_tx.add(tx.id)
        item = items[idx]
        item.match_id = tx.id
        if item.action == ACTION_YIELD:
            item.include = True
            item.status = "Rendimento lançado como receita: remover (passa a contar no saldo da conta)"
        elif dd == 0 and diff == 0:
            item.action, item.include = ACTION_EXISTS, False
            item.status = f"Já lançado ({tx.description})"
        else:
            changes = []
            if dd:
                changes.append(f"data {tx.date:%d/%m} → {item.date:%d/%m}")
            if diff:
                changes.append(f"valor {_fmt_money(tx.amount)} → {_fmt_money(item.amount)}")
            item.action, item.include = ACTION_FIX, True
            item.status = f"Já lançado: corrigir {' e '.join(changes)}"


def build_plan(session: Session, stmt: ParsedStatement, file_sha256: str) -> ImportPlan:
    plan = ImportPlan(statement=stmt, file_sha256=file_sha256,
                      account_name=account_name(stmt), account_key=account_key(stmt))
    plan.conflict = _find_conflict(session, stmt, file_sha256)
    sug = _Suggester(session)

    invest: dict[tuple[dt.date, str], dict] = defaultdict(lambda: {"net": ZERO, "buy": ZERO, "back": ZERO})
    items: list[PlanItem] = []
    yield_total = stmt.summary_yield
    for line in stmt.lines:
        m = INVEST_RE.match(line.kind)
        if m and line.description:
            ticker = line.description.split()[0].upper()
            agg = invest[(line.date, ticker)]
            agg["net"] += line.amount
            agg["type"] = ASSET_TYPES.get(_normalize(m.group(2)), "Ações")
            if line.amount < 0:
                agg["buy"] += -line.amount
            else:
                agg["back"] += line.amount
            continue

        kind = KIND_INCOME if line.amount > 0 else KIND_EXPENSE
        desc = _line_description(stmt, line)
        cat, pm = sug.suggest(kind, desc, line.kind)
        item = PlanItem(ACTION_NEW, True, line.date, kind, desc, abs(line.amount), cat, pm,
                        "Novo", bank_kind=line.kind)
        if is_own_transfer(stmt.holder, line.description):
            item.action, item.include = ACTION_TRANSFER, False
            item.status = "Transferência entre suas contas: ignorada"
        elif is_account_yield(stmt, line):
            yield_total += line.amount
            item.action, item.include = ACTION_YIELD, False
            item.status = f"Rendimento da conta: vai para o saldo da {plan.account_name}"
        items.append(item)

    _match_existing(session, stmt, items)

    for (date, ticker), agg in invest.items():
        net = -agg["net"]  # saídas (compras) são negativas no extrato
        if net == 0:
            continue
        kind = MOV_DEPOSIT if net > 0 else MOV_WITHDRAW
        detail = f"compra {_fmt_money(agg['buy'])}" if agg["buy"] else ""
        if agg["back"]:
            detail += f"{' − ' if detail else ''}sobra devolvida {_fmt_money(agg['back'])}"
        items.append(PlanItem(
            ACTION_INVEST, True, date, KIND_EXPENSE, ticker, abs(net), None, None,
            f"{'Aporte' if kind == MOV_DEPOSIT else 'Resgate'} em {ticker} ({detail or 'líquido'})",
            ticker=ticker, asset_type=agg.get("type", "Ações"), invest_kind=kind,
        ))

    plan.items = sorted(items, key=lambda i: (i.date, i.action != ACTION_INVEST), reverse=True)
    plan.account_yield = yield_total
    return plan


# ---------------------------------------------------------------- aplicar

def _get_or_create_investment(session: Session, key: str, name: str, type_: str, institution: str) -> Investment:
    inv = session.scalar(select(Investment).where(Investment.account_key == key))
    if inv is None:
        inv = session.scalar(select(Investment).where(Investment.name == name, Investment.account_key.is_(None)))
        if inv is not None:
            inv.account_key = key
    if inv is None:
        inv = Investment(name=name, type=type_, institution=institution, active=True, account_key=key)
        session.add(inv)
        session.flush()
    return inv


def _update_account(session: Session, plan: ImportPlan, import_id: int) -> None:
    stmt = plan.statement
    inv = _get_or_create_investment(session, plan.account_key, plan.account_name, ACCOUNT_TYPE, stmt.bank_name)
    inv = inv_service.get_investment(session, inv.id)
    before = stmt.period_start - dt.timedelta(days=1)
    _, balance_before, _ = inv_service.compute_position(*inv_service._raw(inv), as_of=before)

    def move(amount: Decimal, date: dt.date, notes: str) -> None:
        if amount:
            inv_service.add_movement(session, inv.id, date=date, kind=MOV_DEPOSIT if amount > 0 else MOV_WITHDRAW,
                                     amount=abs(amount), notes=notes, import_id=import_id)

    move(stmt.opening_balance - balance_before, before, "Saldo inicial do extrato")
    move(stmt.closing_balance - stmt.opening_balance - plan.account_yield, stmt.period_end,
         "Movimentação do mês (extrato, sem rendimentos)")
    inv_service.set_balance(session, inv.id, date=stmt.period_end, balance=stmt.closing_balance,
                            import_id=import_id)


def apply_plan(session: Session, plan: ImportPlan, items: list[PlanItem], update_account: bool = True) -> dict:
    """Aplica os itens marcados. Tudo numa transação (quem chama faz commit)."""
    if _find_conflict(session, plan.statement, plan.file_sha256):
        raise ValueError("Este extrato (ou um extrato do mesmo período desta conta) já foi importado.")
    stmt = plan.statement
    rec = StatementImport(
        bank=stmt.bank, account=stmt.account, holder=stmt.holder[:120],
        period_start=stmt.period_start, period_end=stmt.period_end,
        opening_balance=stmt.opening_balance, closing_balance=stmt.closing_balance,
        file_sha256=plan.file_sha256,
    )
    session.add(rec)
    session.flush()

    counts = defaultdict(int)
    for item in items:
        if not item.include:
            continue
        if item.action == ACTION_INVEST:
            inv = _get_or_create_investment(session, f"ticker:{item.ticker}", item.ticker,
                                            item.asset_type or "Ações", stmt.bank_name)
            inv_service.add_movement(session, inv.id, date=item.date, kind=item.invest_kind, amount=item.amount,
                                     notes=f"Importado do extrato {stmt.bank_name}", import_id=rec.id)
            counts["investimentos"] += 1
        elif item.action == ACTION_FIX and item.match_id:
            tx = session.get(Transaction, item.match_id)
            if tx is not None:
                tx.date, tx.amount = item.date, item.amount
                counts["corrigidos"] += 1
        elif item.action == ACTION_YIELD and item.match_id:
            tx = session.get(Transaction, item.match_id)
            if tx is not None:
                session.delete(tx)
                counts["removidos"] += 1
        else:  # novo, ou o usuário escolheu importar como lançamento
            if item.category_id is None:
                raise ValueError(f"Escolha a categoria de '{item.description}'.")
            session.add(Transaction(
                kind=item.kind, description=item.description[:120], amount=item.amount, date=item.date,
                category_id=item.category_id, payment_method_id=item.payment_method_id, import_id=rec.id,
            ))
            counts["lancamentos"] += 1

    if update_account:
        _update_account(session, plan, rec.id)
        counts["conta"] = 1
    session.flush()
    return dict(counts)


def list_imports(session: Session) -> list[StatementImport]:
    return list(session.scalars(select(StatementImport).order_by(StatementImport.created_at.desc())))


def undo_import(session: Session, import_id: int) -> None:
    """Remove o que a importação criou (lançamentos, aportes e saldos).
    Correções e remoções feitas em lançamentos antigos não são revertidas."""
    for model in (Transaction, InvestmentMovement, InvestmentSnapshot):
        session.execute(delete(model).where(model.import_id == import_id))
    rec = session.get(StatementImport, import_id)
    if rec is not None:
        session.delete(rec)
    session.flush()
    # investimentos criados pelo importador que ficaram sem nenhum histórico
    for inv in session.scalars(select(Investment).where(Investment.account_key.is_not(None))):
        has_movements = session.scalar(select(InvestmentMovement.id).where(InvestmentMovement.investment_id == inv.id))
        has_snapshots = session.scalar(select(InvestmentSnapshot.id).where(InvestmentSnapshot.investment_id == inv.id))
        if not has_movements and not has_snapshots:
            session.delete(inv)
    session.flush()
