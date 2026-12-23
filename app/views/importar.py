import hashlib

import pandas as pd
import streamlit as st

from app import ui
from app.db import session_scope
from app.formatting import brl, fmt_date, month_label
from app.importers import SUPPORTED, StatementParseError, parse_statement
from app.models import KIND_EXPENSE, KIND_INCOME
from app.services import catalog
from app.services import statement_import as imp
from app.services.dates import end_of_month

NONE = "—"
TYPE_LABELS = {
    imp.ACTION_INVEST: "Investimento",
    imp.ACTION_TRANSFER: "Transferência",
    imp.ACTION_YIELD: "Rendimento da conta",
}

st.title("Importar extrato")
st.caption(
    f"Envie o extrato em PDF: {SUPPORTED}. Revise a prévia e confirme. "
    "Transferências entre suas contas são ignoradas, rendimentos da conta vão para o saldo da conta "
    "em Investimentos, e compras de ações/FIIs viram aportes."
)

if flash := st.session_state.pop("import_flash", None):
    st.success(flash)

upload_key = f"statement_upload_{st.session_state.get('_upload_version', 0)}"
file = st.file_uploader("Extrato em PDF", type=["pdf"], key=upload_key)

if file is not None:
    data = file.getvalue()
    sha = hashlib.sha256(data).hexdigest()
    try:
        with st.spinner("Lendo o extrato..."):
            stmt = parse_statement(data)
    except StatementParseError as e:
        st.error(str(e))
        st.stop()

    with session_scope() as s:
        plan = imp.build_plan(s, stmt, sha)
        cats_by_kind = {k: catalog.category_options(s, k) for k in (KIND_EXPENSE, KIND_INCOME)}
        pms = catalog.payment_method_options(s)

    with st.container(border=True):
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Banco", stmt.bank_name)
        whole_month = stmt.period_start.day == 1 and stmt.period_end == end_of_month(stmt.period_start)
        c2.metric("Período", month_label(stmt.period_start.year, stmt.period_start.month, short=True)
                  if whole_month else f"{fmt_date(stmt.period_start)[:5]} a {fmt_date(stmt.period_end)[:5]}")
        c3.metric("Saldo inicial", brl(stmt.opening_balance))
        c4.metric("Saldo final", brl(stmt.closing_balance))
        st.caption(f"Titular: {stmt.holder} · Conta {stmt.account} · {len(stmt.lines)} linhas lidas "
                   "(a soma confere com os saldos do extrato).")

    if plan.conflict:
        c = plan.conflict
        st.warning(
            f"Este extrato já foi importado ({stmt.bank_name} {fmt_date(c.period_start)} a "
            f"{fmt_date(c.period_end)}). Para importar de novo, desfaça a importação anterior no "
            "histórico abaixo."
        )
    else:
        cat_names = sorted({n for opts in cats_by_kind.values() for n in opts.values()})
        pm_names = sorted(pms.values())

        def cat_name(item):
            if item.action == imp.ACTION_INVEST or item.category_id is None:
                return NONE
            return cats_by_kind[item.kind].get(item.category_id, NONE)

        df = pd.DataFrame(
            [
                {
                    "Aplicar": it.include,
                    "Situação": it.status,
                    "Data": it.date,
                    "Tipo": TYPE_LABELS.get(it.action, ui.kind_label(it.kind)),
                    "Descrição": it.description,
                    "Categoria": cat_name(it),
                    "Pagamento": pms.get(it.payment_method_id, NONE) if it.payment_method_id else NONE,
                    "Valor": brl(it.amount if it.kind == KIND_INCOME else -it.amount)
                    if it.action != imp.ACTION_INVEST else brl(it.amount),
                }
                for it in plan.items
            ]
        )
        st.markdown("**Prévia** — marque em *Aplicar* o que deve ser feito; categoria, pagamento e "
                    "descrição podem ser ajustados.")
        edited = st.data_editor(
            df,
            hide_index=True,
            width="stretch",
            disabled=["Situação", "Data", "Tipo", "Valor"],
            column_config={
                "Aplicar": st.column_config.CheckboxColumn(width="small"),
                "Situação": st.column_config.TextColumn(width="large"),
                "Data": st.column_config.DateColumn(format="DD/MM/YYYY", width="small"),
                "Categoria": st.column_config.SelectboxColumn(options=[NONE, *cat_names]),
                "Pagamento": st.column_config.SelectboxColumn(options=[NONE, *pm_names]),
            },
            key=f"plan_{sha}",
        )

        update_account = st.checkbox(
            f"Atualizar o saldo da **{plan.account_name}** em Investimentos: {brl(stmt.closing_balance)} "
            f"em {fmt_date(stmt.period_end)} (rendimento da conta no período: {brl(plan.account_yield)})",
            value=True,
        )

        todo = edited["Aplicar"].sum()
        st.caption(f"{todo} de {len(edited)} linhas serão aplicadas.")
        if st.button("Confirmar importação", type="primary", icon=":material/check:"):
            items = []
            errors = []
            for it, row in zip(plan.items, edited.itertuples(index=False)):
                it.include = bool(row.Aplicar)
                it.description = (row.Descrição or it.description).strip()
                if it.action != imp.ACTION_INVEST:
                    if row.Categoria and row.Categoria != NONE:
                        ids = [i for i, n in cats_by_kind[it.kind].items() if n == row.Categoria]
                        if ids:
                            it.category_id = ids[0]
                        elif it.include:
                            errors.append(f"'{row.Categoria}' não é categoria de {ui.kind_label(it.kind).lower()} "
                                          f"({it.description}).")
                    elif it.include and it.action in (imp.ACTION_NEW, imp.ACTION_TRANSFER, imp.ACTION_EXISTS):
                        errors.append(f"Escolha a categoria de '{it.description}'.")
                    pm_ids = [i for i, n in pms.items() if n == row.Pagamento]
                    it.payment_method_id = pm_ids[0] if pm_ids else None
                items.append(it)
            if errors:
                for e in errors:
                    st.error(e)
            else:
                try:
                    with session_scope() as s:
                        counts = imp.apply_plan(s, plan, items, update_account=update_account)
                except ValueError as e:
                    st.error(str(e))
                else:
                    parts = [f"{counts.get('lancamentos', 0)} lançamento(s) criado(s)",
                             f"{counts.get('corrigidos', 0)} corrigido(s)",
                             f"{counts.get('removidos', 0)} receita(s) de rendimento removida(s)",
                             f"{counts.get('investimentos', 0)} aporte(s)/resgate(s)"]
                    if counts.get("conta"):
                        parts.append(f"saldo da {plan.account_name} atualizado")
                    st.session_state["import_flash"] = "Importação concluída: " + ", ".join(parts) + "."
                    st.session_state["_upload_version"] = st.session_state.get("_upload_version", 0) + 1
                    st.rerun()

# ---------- Histórico ----------
st.divider()
st.subheader("Importações anteriores")
with session_scope() as s:
    history = imp.list_imports(s)
if not history:
    st.caption("Nenhuma importação ainda.")
for rec in history:
    c1, c2 = st.columns([5, 1])
    bank = "Itaú" if rec.bank == "itau" else rec.bank.capitalize()
    when = f" · importado em {rec.created_at:%d/%m/%Y %H:%M}" if rec.created_at else ""
    c1.write(f"**{bank}** · conta {rec.account} · {fmt_date(rec.period_start)} a {fmt_date(rec.period_end)} "
             f"· saldo final {brl(rec.closing_balance)}{when}")
    with c2.popover("Desfazer", icon=":material/undo:"):
        st.write("Remove os lançamentos, aportes e o saldo criados por esta importação. "
                 "Correções e remoções feitas em lançamentos que já existiam **não** são revertidas.")
        if st.button("Confirmar", key=f"undo_{rec.id}", type="primary"):
            with session_scope() as s:
                imp.undo_import(s, rec.id)
            st.session_state["import_flash"] = "Importação desfeita."
            st.rerun()
