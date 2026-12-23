"""Entrada do app Streamlit: login + navegação."""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

# Permite "from app..." quando executado via `streamlit run app/main.py`
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st  # noqa: E402
import streamlit.components.v1 as components  # noqa: E402

from app import auth  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import session_scope  # noqa: E402
from app.services import recurrences  # noqa: E402
from app.services.dates import end_of_month  # noqa: E402

st.set_page_config(page_title="Controle Financeiro", page_icon="💰", layout="wide")

PAGES_DIR = Path(__file__).parent / "views"
COOKIE = "cf_auth"
REMEMBER_DAYS = 30


def _write_cookie(value: str, max_age: int) -> None:
    """Grava/apaga o cookie de login no navegador (via iframe do mesmo domínio)."""
    components.html(
        f"<script>window.parent.document.cookie = "
        f"'{COOKIE}={value}; max-age={max_age}; path=/; SameSite=Strict';</script>",
        height=0,
    )


def _login(user, remember: bool) -> None:
    st.session_state["user"] = {"id": user.id, "username": user.username}
    if remember:
        st.session_state["pending_cookie"] = auth.make_token(user, get_settings().secret_key, REMEMBER_DAYS)


def restore_from_cookie() -> None:
    """Login automático a partir do cookie 'manter conectado'."""
    if st.session_state.get("logged_out"):
        return
    token = st.context.cookies.get(COOKIE)
    if not token:
        return
    with session_scope() as s:
        user = auth.user_from_token(s, token, get_settings().secret_key)
    if user:
        _login(user, remember=False)


def login_page() -> None:
    _, col, _ = st.columns([1, 1.2, 1])
    with col:
        st.title("💰 Controle Financeiro")
        with st.form("login"):
            username = st.text_input("Usuário")
            password = st.text_input("Senha", type="password")
            remember = st.checkbox(f"Manter conectado por {REMEMBER_DAYS} dias", value=True)
            if st.form_submit_button("Entrar", type="primary", width="stretch"):
                with session_scope() as s:
                    user = auth.authenticate(s, username, password)
                if user:
                    st.session_state.pop("logged_out", None)
                    _login(user, remember)
                    st.rerun()
                else:
                    st.error("Usuário ou senha inválidos.")


def generate_recurrences() -> None:
    """Gera os lançamentos recorrentes do mês atual (uma vez por dia por sessão)."""
    today = dt.date.today()
    if st.session_state.get("recurrences_generated_on") == today:
        return
    with session_scope() as s:
        created = recurrences.generate_until(s, end_of_month(today))
    st.session_state["recurrences_generated_on"] = today
    if created:
        st.toast(f"{created} lançamento(s) recorrente(s) gerado(s).", icon="🔁")


if "user" not in st.session_state:
    restore_from_cookie()

if "user" not in st.session_state:
    if st.session_state.get("logged_out"):
        _write_cookie("", 0)
    login_page()
    st.stop()

if token := st.session_state.pop("pending_cookie", None):
    _write_cookie(token, REMEMBER_DAYS * 86400)

generate_recurrences()

nav = st.navigation(
    [
        st.Page(PAGES_DIR / "painel.py", title="Painel", icon=":material/dashboard:", default=True),
        st.Page(PAGES_DIR / "lancamentos.py", title="Lançamentos", icon=":material/receipt_long:"),
        st.Page(PAGES_DIR / "recorrentes.py", title="Recorrentes", icon=":material/autorenew:"),
        st.Page(PAGES_DIR / "investimentos.py", title="Investimentos", icon=":material/savings:"),
        st.Page(PAGES_DIR / "importar.py", title="Importar extrato", icon=":material/upload_file:"),
        st.Page(PAGES_DIR / "configuracoes.py", title="Configurações", icon=":material/settings:"),
    ]
)

with st.sidebar:
    st.caption(f"Conectado como **{st.session_state['user']['username']}**")
    if st.button("Sair", icon=":material/logout:"):
        st.session_state.clear()
        st.session_state["logged_out"] = True
        st.rerun()

nav.run()
