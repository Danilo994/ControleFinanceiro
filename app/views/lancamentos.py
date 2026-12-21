import datetime as dt

import pandas as pd
import streamlit as st

from app import ui
from app.db import session_scope
from app.formatting import brl, month_label
from app.models import KIND_EXPENSE, KIND_INCOME
from app.services import catalog
from app.services import transactions as tx_service
from app.services.dates import month_bounds

st.title("Lançamentos")


# ---------- Novo lançamento ----------
with st.expander("Novo lançamento", expanded=False, icon=":material/add:"):
    kind = st.segmented_control("Tipo", [KIND_EXPENSE, KIND_INCOME], format_func=ui.kind_label,
                                default=KIND_EXPENSE, key="new_tx_kind") or KIND_EXPENSE
    with session_scope() as s:
        cat_opts = catalog.category_options(s, kind)
        pm_opts = catalog.payment_method_options(s)

    with st.form(f"new_tx_{kind}", clear_on_submit=True):
        c1, c2 = st.columns([2, 1])
        description = c1.text_input("Descrição")
        amount = c2.number_input("Valor total (R$)" if kind == KIND_EXPENSE else "Valor (R$)",
                                 min_value=0.0, step=10.0, format="%.2f")
        c3, c4, c5, c6 = st.columns(4)
        date = c3.date_input("Data", value=dt.date.today(), format="DD/MM/YYYY")
        with c4:
            category_id = ui.required_select("Categoria", cat_opts)
        with c5:
            pm_id = ui.optional_select("Forma de pagamento", pm_opts)
        installments = (
            c6.number_input("Parcelas", min_value=1, max_value=120, value=1, step=1,
                            help="Para compras parceladas: cria uma parcela por mês.")
            if kind == KIND_EXPENSE else 1
        )
        notes = st.text_input("Observações (opcional)")

        if st.form_submit_button("Salvar", type="primary"):
            try:
                with session_scope() as s:
                    created = tx_service.create_transaction(
                        s, kind=kind, description=description, amount=amount, date=date,
                        category_id=category_id, payment_method_id=pm_id,
                        installments=int(installments), notes=notes,
                    )
                msg = f"{len(created)} parcelas criadas." if len(created) > 1 else "Lançamento salvo."
                ui.reset_selection("tx_table")
                st.toast(msg, icon="✅")
            except ValueError as e:
                st.error(str(e))


# ---------- Lista do mês ----------
year, month = ui.month_picker("lanc")
start, end = month_bounds(year, month)

f1, f2 = st.columns(2)
filter_kind = f1.selectbox("Tipo", [None, KIND_EXPENSE, KIND_INCOME],
                           format_func=lambda k: "Todos" if k is None else ui.kind_label(k))
with session_scope() as s:
    all_cats = {c.id: f"{c.name} ({ui.kind_label(c.kind)})" for c in catalog.list_categories(s, filter_kind)}
with f2:
    filter_cat = ui.optional_select("Categoria", all_cats, none_label="Todas")

with session_scope() as s:
    rows = tx_service.list_transactions(s, start, end, kind=filter_kind, category_id=filter_cat)

income = sum((t.amount for t in rows if t.kind == KIND_INCOME), 0)
expense = sum((t.amount for t in rows if t.kind == KIND_EXPENSE), 0)
m1, m2, m3 = st.columns(3)
m1.metric("Receitas", brl(income))
m2.metric("Despesas", brl(expense))
m3.metric("Saldo", brl(income - expense))

if not rows:
    st.info(f"Nenhum lançamento em {month_label(year, month)}.")
    st.stop()


def _desc(t):
    if t.installment_group:
        return f"{t.description} ({t.installment_number}/{t.installment_total})"
    return t.description + (" 🔁" if t.recurrence_id else "")


df = pd.DataFrame(
    [
        {
            "id": t.id,
            "Data": t.date,
            "Tipo": ui.kind_label(t.kind),
            "Descrição": _desc(t),
            "Categoria": t.category.name,
            "Pagamento": t.payment_method.name if t.payment_method else "—",
            "Valor": brl(t.amount if t.kind == KIND_INCOME else -t.amount),
        }
        for t in rows
    ]
)
st.caption("Clique numa linha para editar ou excluir. 🔁 = gerado por recorrência.")
event = st.dataframe(
    df,
    hide_index=True,
    width="stretch",
    on_select="rerun",
    selection_mode="single-row",
    column_config={
        "id": None,
        "Data": st.column_config.DateColumn(format="DD/MM/YYYY"),
        "Valor": st.column_config.TextColumn(width="small"),
    },
    key=ui.table_key("tx_table", year, month, filter_kind, filter_cat),
)

selected = event.selection.rows
if not selected:
    st.stop()

tx = rows[selected[0]]

# ---------- Editar / excluir ----------
st.subheader(f"Editar: {_desc(tx)}")
with session_scope() as s:
    cat_opts = catalog.category_options(s, tx.kind, include_id=tx.category_id)
    pm_opts = catalog.payment_method_options(s, include_id=tx.payment_method_id)

with st.form(f"edit_tx_{tx.id}"):
    c1, c2 = st.columns([2, 1])
    description = c1.text_input("Descrição", value=tx.description)
    amount = c2.number_input("Valor (R$)", min_value=0.0, value=float(tx.amount), step=10.0, format="%.2f")
    c3, c4, c5 = st.columns(3)
    date = c3.date_input("Data", value=tx.date, format="DD/MM/YYYY")
    with c4:
        category_id = ui.required_select("Categoria", cat_opts, current=tx.category_id)
    with c5:
        pm_id = ui.optional_select("Forma de pagamento", pm_opts, current=tx.payment_method_id)
    notes = st.text_input("Observações", value=tx.notes or "")
    apply_group = False
    if tx.installment_group:
        apply_group = st.checkbox("Aplicar descrição, categoria, pagamento e observações a todas as parcelas",
                                  value=True)
    if st.form_submit_button("Salvar alterações", type="primary"):
        try:
            with session_scope() as s:
                tx_service.update_transaction(
                    s, tx.id, description=description, amount=amount, date=date, category_id=category_id,
                    payment_method_id=pm_id, notes=notes, apply_to_group=apply_group,
                )
            ui.reset_selection("tx_table")
            st.toast("Lançamento atualizado.", icon="✅")
            st.rerun()
        except ValueError as e:
            st.error(str(e))

with st.container(border=True):
    st.markdown("**Excluir**")
    whole_group = False
    if tx.installment_group:
        whole_group = st.radio("O que excluir?", [False, True], horizontal=True, key=f"del_scope_{tx.id}",
                               format_func=lambda v: f"Todas as {tx.installment_total} parcelas" if v
                               else "Só esta parcela") or False
    confirm = st.checkbox("Confirmo a exclusão", key=f"del_confirm_{tx.id}")
    if st.button("Excluir", type="secondary", disabled=not confirm, icon=":material/delete:", key=f"del_{tx.id}"):
        with session_scope() as s:
            n = tx_service.delete_transaction(s, tx.id, whole_group=whole_group)
        ui.reset_selection("tx_table")
        st.toast(f"{n} lançamento(s) excluído(s).", icon="🗑️")
        st.rerun()
