import datetime as dt

import pandas as pd
import streamlit as st

from app import ui
from app.db import session_scope
from app.formatting import brl, fmt_date
from app.models import KIND_EXPENSE, KIND_INCOME
from app.services import catalog
from app.services import recurrences as rec_service
from app.services.dates import end_of_month

st.title("Recorrentes")
st.caption(
    "Lançamentos que se repetem todo mês (aluguel, assinaturas, salário...). "
    "Eles são criados automaticamente em Lançamentos até o fim do mês atual."
)


def _regenerate():
    with session_scope() as s:
        rec_service.generate_until(s, end_of_month(dt.date.today()))


# ---------- Nova recorrência ----------
with st.expander("Nova recorrência", expanded=False, icon=":material/add:"):
    kind = st.segmented_control("Tipo", [KIND_EXPENSE, KIND_INCOME], format_func=ui.kind_label,
                                default=KIND_EXPENSE, key="new_rec_kind") or KIND_EXPENSE
    with session_scope() as s:
        cat_opts = catalog.category_options(s, kind)
        pm_opts = catalog.payment_method_options(s)

    with st.form(f"new_rec_{kind}", clear_on_submit=True):
        c1, c2, c3 = st.columns([2, 1, 1])
        description = c1.text_input("Descrição", placeholder="Ex.: Aluguel, Netflix, Salário")
        amount = c2.number_input("Valor mensal (R$)", min_value=0.0, step=10.0, format="%.2f")
        day = c3.number_input("Dia do mês", min_value=1, max_value=31, value=5,
                              help="Se o mês tiver menos dias, usa o último dia.")
        c4, c5, c6, c7 = st.columns(4)
        with c4:
            category_id = ui.required_select("Categoria", cat_opts)
        with c5:
            pm_id = ui.optional_select("Forma de pagamento", pm_opts)
        start = c6.date_input("Início", value=dt.date.today().replace(day=1), format="DD/MM/YYYY")
        end = c7.date_input("Término (opcional)", value=None, format="DD/MM/YYYY")
        if st.form_submit_button("Salvar", type="primary"):
            try:
                with session_scope() as s:
                    rec_service.create_recurrence(
                        s, kind=kind, description=description, amount=amount, category_id=category_id,
                        payment_method_id=pm_id, day_of_month=int(day), start_date=start, end_date=end,
                    )
                _regenerate()
                ui.reset_selection("rec_table")
                st.toast("Recorrência criada.", icon="✅")
            except ValueError as e:
                st.error(str(e))

# ---------- Lista ----------
with session_scope() as s:
    recs = rec_service.list_recurrences(s)

if not recs:
    st.info("Nenhuma recorrência cadastrada.")
    st.stop()

active = [r for r in recs if r.active]
m1, m2 = st.columns(2)
m1.metric("Despesas fixas/mês", brl(sum((r.amount for r in active if r.kind == KIND_EXPENSE), 0)))
m2.metric("Receitas fixas/mês", brl(sum((r.amount for r in active if r.kind == KIND_INCOME), 0)))

df = pd.DataFrame(
    [
        {
            "Status": "Ativa" if r.active else "Pausada",
            "Tipo": ui.kind_label(r.kind),
            "Descrição": r.description,
            "Categoria": r.category.name,
            "Valor": brl(r.amount),
            "Dia": r.day_of_month,
            "Início": fmt_date(r.start_date),
            "Término": fmt_date(r.end_date),
        }
        for r in recs
    ]
)
st.caption("Clique numa linha para editar, pausar ou excluir.")
event = st.dataframe(df, hide_index=True, width="stretch", on_select="rerun",
                     selection_mode="single-row", key=ui.table_key("rec_table"))
if not event.selection.rows:
    st.stop()

rec = recs[event.selection.rows[0]]
st.subheader(f"Editar: {rec.description}")
with session_scope() as s:
    cat_opts = catalog.category_options(s, rec.kind, include_id=rec.category_id)
    pm_opts = catalog.payment_method_options(s, include_id=rec.payment_method_id)

with st.form(f"edit_rec_{rec.id}"):
    c1, c2, c3 = st.columns([2, 1, 1])
    description = c1.text_input("Descrição", value=rec.description)
    amount = c2.number_input("Valor mensal (R$)", min_value=0.0, value=float(rec.amount), step=10.0, format="%.2f")
    day = c3.number_input("Dia do mês", min_value=1, max_value=31, value=rec.day_of_month)
    c4, c5, c6, c7 = st.columns(4)
    with c4:
        category_id = ui.required_select("Categoria", cat_opts, current=rec.category_id)
    with c5:
        pm_id = ui.optional_select("Forma de pagamento", pm_opts, current=rec.payment_method_id)
    end = c6.date_input("Término (opcional)", value=rec.end_date, format="DD/MM/YYYY")
    active_flag = c7.toggle("Ativa", value=rec.active)
    st.caption("Alterações valem para os próximos lançamentos; os já gerados não mudam.")
    if st.form_submit_button("Salvar alterações", type="primary"):
        try:
            with session_scope() as s:
                rec_service.update_recurrence(
                    s, rec.id, description=description, amount=amount, category_id=category_id,
                    payment_method_id=pm_id, day_of_month=int(day), end_date=end, active=active_flag,
                )
            _regenerate()
            ui.reset_selection("rec_table")
            st.toast("Recorrência atualizada.", icon="✅")
            st.rerun()
        except ValueError as e:
            st.error(str(e))

with st.container(border=True):
    st.markdown("**Excluir recorrência**")
    remove_from = st.date_input(
        "Excluir também os lançamentos gerados a partir de", value=dt.date.today().replace(day=1),
        format="DD/MM/YYYY", key=f"rec_del_from_{rec.id}",
        help="Lançamentos anteriores a esta data são mantidos no histórico.",
    )
    confirm = st.checkbox("Confirmo a exclusão", key=f"rec_del_confirm_{rec.id}")
    if st.button("Excluir", disabled=not confirm, icon=":material/delete:", key=f"rec_del_{rec.id}"):
        with session_scope() as s:
            rec_service.delete_recurrence(s, rec.id, delete_from=remove_from)
        ui.reset_selection("rec_table")
        st.toast("Recorrência excluída.", icon="🗑️")
        st.rerun()
