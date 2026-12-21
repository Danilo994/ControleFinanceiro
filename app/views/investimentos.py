import datetime as dt

import pandas as pd
import streamlit as st

from app import ui
from app.db import session_scope
from app.formatting import brl, fmt_date, pct
from app.models import MOV_DEPOSIT, MOV_WITHDRAW
from app.services import investments as inv_service

st.title("Investimentos")
st.caption(
    "Registre aportes e resgates e, quando quiser, informe o saldo atual de cada investimento "
    "(o valor que aparece no app do banco/corretora). O rendimento é saldo − valor investido."
)

# ---------- Novo investimento ----------
with st.expander("Novo investimento", expanded=False, icon=":material/add:"):
    with st.form("new_inv", clear_on_submit=True):
        c1, c2, c3 = st.columns([2, 1.5, 1.5])
        name = c1.text_input("Nome", placeholder="Ex.: CDB Banco X 110% CDI, Tesouro IPCA 2035, PETR4")
        inv_type = c2.selectbox("Tipo", inv_service.INVESTMENT_TYPES)
        institution = c3.text_input("Instituição", placeholder="Ex.: Nubank, XP, Binance")
        c4, c5, c6 = st.columns(3)
        first_amount = c4.number_input("Aporte inicial (R$, opcional)", min_value=0.0, step=100.0, format="%.2f")
        first_date = c5.date_input("Data do aporte", value=dt.date.today(), format="DD/MM/YYYY")
        current_balance = c6.number_input("Saldo atual (R$, opcional)", min_value=0.0, step=100.0, format="%.2f",
                                          help="Se já tem rendimento, informe o saldo de hoje.")
        notes = st.text_input("Observações (opcional)")
        if st.form_submit_button("Salvar", type="primary"):
            try:
                with session_scope() as s:
                    inv = inv_service.save_investment(s, name=name, type=inv_type, institution=institution,
                                                      notes=notes)
                    if first_amount > 0:
                        inv_service.add_movement(s, inv.id, date=first_date, kind=MOV_DEPOSIT, amount=first_amount)
                    if current_balance > 0:
                        inv_service.set_balance(s, inv.id, date=dt.date.today(), balance=current_balance)
                ui.reset_selection("inv_table")
                st.toast("Investimento criado.", icon="✅")
            except ValueError as e:
                st.error(str(e))

# ---------- Posições ----------
show_inactive = st.toggle("Mostrar encerrados", value=False)
with session_scope() as s:
    positions = inv_service.positions(s, include_inactive=show_inactive)

if not positions:
    st.info("Nenhum investimento cadastrado.")
    st.stop()

total_invested = sum((p.invested for p in positions if p.active), 0)
total_balance = sum((p.balance for p in positions if p.active), 0)
m1, m2, m3 = st.columns(3)
m1.metric("Patrimônio investido", brl(total_balance))
m2.metric("Valor aportado (líquido)", brl(total_invested))
m3.metric("Rendimento", brl(total_balance - total_invested),
          delta=pct((total_balance - total_invested) / total_invested) if total_invested else None)

df = pd.DataFrame(
    [
        {
            "Investimento": p.name + ("" if p.active else " (encerrado)"),
            "Tipo": p.type,
            "Instituição": p.institution or "—",
            "Aportado": brl(p.invested),
            "Saldo": brl(p.balance),
            "Rendimento": brl(p.gain),
            "%": pct(p.gain_pct),
            "% da carteira": pct(p.balance / total_balance) if total_balance and p.active else "—",
            "Saldo informado em": fmt_date(p.last_update),
        }
        for p in positions
    ]
)
st.caption("Clique numa linha para registrar aporte/resgate, atualizar saldo ou editar.")
event = st.dataframe(df, hide_index=True, width="stretch", on_select="rerun",
                     selection_mode="single-row", key=ui.table_key("inv_table", show_inactive))
if not event.selection.rows:
    st.stop()

pos = positions[event.selection.rows[0]]
with session_scope() as s:
    inv = inv_service.get_investment(s, pos.investment_id)

st.subheader(inv.name)
tab_mov, tab_bal, tab_hist, tab_edit = st.tabs(["Aporte / Resgate", "Atualizar saldo", "Histórico", "Editar"])

with tab_mov:
    with st.form(f"mov_{inv.id}", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        kind = c1.radio("Tipo", [MOV_DEPOSIT, MOV_WITHDRAW], format_func=ui.MOVEMENT_LABELS.get, horizontal=True)
        amount = c2.number_input("Valor (R$)", min_value=0.0, step=100.0, format="%.2f")
        date = c3.date_input("Data", value=dt.date.today(), format="DD/MM/YYYY")
        notes = st.text_input("Observações (opcional)")
        if st.form_submit_button("Registrar", type="primary"):
            try:
                with session_scope() as s:
                    inv_service.add_movement(s, inv.id, date=date, kind=kind, amount=amount, notes=notes)
                st.toast("Movimentação registrada.", icon="✅")
                st.rerun()
            except ValueError as e:
                st.error(str(e))

with tab_bal:
    st.caption(f"Saldo estimado hoje: **{brl(pos.balance)}**. Informe o valor real para atualizar o rendimento.")
    with st.form(f"bal_{inv.id}"):
        c1, c2 = st.columns(2)
        balance = c1.number_input("Saldo (R$)", min_value=0.0, value=float(pos.balance), step=100.0, format="%.2f")
        date = c2.date_input("Data do saldo", value=dt.date.today(), format="DD/MM/YYYY")
        if st.form_submit_button("Atualizar saldo", type="primary"):
            try:
                with session_scope() as s:
                    inv_service.set_balance(s, inv.id, date=date, balance=balance)
                st.toast("Saldo atualizado.", icon="✅")
                st.rerun()
            except ValueError as e:
                st.error(str(e))

with tab_hist:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Aportes e resgates**")
        movs = sorted(inv.movements, key=lambda m: m.date, reverse=True)
        if not movs:
            st.caption("Nenhuma movimentação.")
        for m in movs:
            r1, r2 = st.columns([5, 1])
            r1.write(f"{fmt_date(m.date)} · {ui.MOVEMENT_LABELS[m.kind]} · **{brl(m.amount)}**"
                     + (f" · {m.notes}" if m.notes else ""))
            if r2.button("", icon=":material/delete:", key=f"del_mov_{m.id}", help="Excluir"):
                with session_scope() as s:
                    inv_service.delete_movement(s, m.id)
                st.rerun()
    with c2:
        st.markdown("**Saldos informados**")
        snaps = sorted(inv.snapshots, key=lambda x: x.date, reverse=True)
        if not snaps:
            st.caption("Nenhum saldo informado.")
        for sn in snaps:
            r1, r2 = st.columns([5, 1])
            r1.write(f"{fmt_date(sn.date)} · **{brl(sn.balance)}**")
            if r2.button("", icon=":material/delete:", key=f"del_snap_{sn.id}", help="Excluir"):
                with session_scope() as s:
                    inv_service.delete_snapshot(s, sn.id)
                st.rerun()

with tab_edit:
    with st.form(f"edit_inv_{inv.id}"):
        c1, c2, c3 = st.columns([2, 1.5, 1.5])
        name = c1.text_input("Nome", value=inv.name)
        types = inv_service.INVESTMENT_TYPES if inv.type in inv_service.INVESTMENT_TYPES \
            else [*inv_service.INVESTMENT_TYPES, inv.type]
        inv_type = c2.selectbox("Tipo", types, index=types.index(inv.type))
        institution = c3.text_input("Instituição", value=inv.institution or "")
        notes = st.text_input("Observações", value=inv.notes or "")
        active = st.toggle("Ativo", value=inv.active, help="Desative quando resgatar tudo / encerrar.")
        if st.form_submit_button("Salvar", type="primary"):
            try:
                with session_scope() as s:
                    inv_service.save_investment(s, name=name, type=inv_type, institution=institution, notes=notes,
                                                active=active, investment_id=inv.id)
                ui.reset_selection("inv_table")
                st.toast("Investimento atualizado.", icon="✅")
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    with st.container(border=True):
        st.markdown("**Excluir investimento** (apaga também todo o histórico)")
        confirm = st.checkbox("Confirmo a exclusão", key=f"inv_del_confirm_{inv.id}")
        if st.button("Excluir", disabled=not confirm, icon=":material/delete:", key=f"inv_del_{inv.id}"):
            with session_scope() as s:
                inv_service.delete_investment(s, inv.id)
            ui.reset_selection("inv_table")
            st.toast("Investimento excluído.", icon="🗑️")
            st.rerun()
