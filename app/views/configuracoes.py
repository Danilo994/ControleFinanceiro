import pandas as pd
import streamlit as st

from app import auth, ui
from app.db import session_scope
from app.models import KIND_EXPENSE, KIND_INCOME
from app.services import catalog

st.title("Configurações")
tab_cat, tab_pm, tab_pw = st.tabs(["Categorias", "Formas de pagamento", "Senha"])

# ---------- Categorias ----------
with tab_cat:
    with st.form("new_cat", clear_on_submit=True):
        st.markdown("**Nova categoria**")
        c1, c2, c3 = st.columns([2, 1, 1])
        name = c1.text_input("Nome")
        kind = c2.selectbox("Tipo", [KIND_EXPENSE, KIND_INCOME], format_func=ui.kind_label)
        color = c3.color_picker("Cor", value="#64748b")
        if st.form_submit_button("Adicionar", type="primary"):
            try:
                with session_scope() as s:
                    catalog.save_category(s, kind=kind, name=name, color=color)
                st.toast("Categoria criada.", icon="✅")
            except ValueError as e:
                st.error(str(e))
            except Exception:
                st.error("Já existe uma categoria com esse nome e tipo.")

    with session_scope() as s:
        cats = catalog.list_categories(s)
    st.markdown("**Categorias existentes** — edite nome, cor (hex) ou ative/desative e clique em salvar.")
    st.caption("Categorias não são excluídas para não perder o histórico; desative as que não usa mais.")
    original = pd.DataFrame(
        [{"id": c.id, "Tipo": ui.kind_label(c.kind), "Nome": c.name, "Cor": c.color, "Ativa": c.active,
          "kind": c.kind} for c in cats]
    )
    edited = st.data_editor(
        original,
        hide_index=True,
        width="stretch",
        disabled=["Tipo"],
        column_config={"id": None, "kind": None, "Cor": st.column_config.TextColumn(max_chars=7)},
        key="cat_editor",
    )
    if st.button("Salvar categorias", key="save_cats"):
        try:
            with session_scope() as s:
                for row in edited.itertuples(index=False):
                    catalog.save_category(s, kind=row.kind, name=row.Nome, color=row.Cor,
                                          active=bool(row.Ativa), category_id=int(row.id))
            st.toast("Categorias salvas.", icon="✅")
            st.rerun()
        except ValueError as e:
            st.error(str(e))
        except Exception:
            st.error("Não foi possível salvar: verifique nomes duplicados.")

# ---------- Formas de pagamento ----------
with tab_pm:
    with st.form("new_pm", clear_on_submit=True):
        c1, c2 = st.columns([3, 1])
        name = c1.text_input("Nova forma de pagamento", placeholder="Ex.: Cartão Nubank")
        c2.write("")
        if c2.form_submit_button("Adicionar", type="primary"):
            try:
                with session_scope() as s:
                    catalog.save_payment_method(s, name=name)
                st.toast("Forma de pagamento criada.", icon="✅")
            except ValueError as e:
                st.error(str(e))
            except Exception:
                st.error("Já existe uma forma de pagamento com esse nome.")

    with session_scope() as s:
        pms = catalog.list_payment_methods(s)
    pm_df = pd.DataFrame([{"id": p.id, "Nome": p.name, "Ativa": p.active} for p in pms])
    pm_edited = st.data_editor(pm_df, hide_index=True, width="stretch", column_config={"id": None},
                               key="pm_editor")
    if st.button("Salvar formas de pagamento", key="save_pms"):
        try:
            with session_scope() as s:
                for row in pm_edited.itertuples(index=False):
                    catalog.save_payment_method(s, name=row.Nome, active=bool(row.Ativa),
                                                payment_method_id=int(row.id))
            st.toast("Formas de pagamento salvas.", icon="✅")
            st.rerun()
        except ValueError as e:
            st.error(str(e))
        except Exception:
            st.error("Não foi possível salvar: verifique nomes duplicados.")

# ---------- Senha ----------
with tab_pw:
    with st.form("change_pw", clear_on_submit=True):
        current = st.text_input("Senha atual", type="password")
        new = st.text_input("Nova senha", type="password", help="Mínimo de 8 caracteres.")
        repeat = st.text_input("Repita a nova senha", type="password")
        if st.form_submit_button("Alterar senha", type="primary"):
            if new != repeat:
                st.error("As senhas não conferem.")
            else:
                try:
                    with session_scope() as s:
                        auth.change_password(s, st.session_state["user"]["id"], current, new)
                    st.success("Senha alterada.")
                except ValueError as e:
                    st.error(str(e))
