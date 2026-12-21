"""Componentes de interface reutilizados pelas páginas."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

import streamlit as st

from app.formatting import MONTHS_PT
from app.models import KIND_EXPENSE, KIND_INCOME, MOV_DEPOSIT, MOV_WITHDRAW

KIND_LABELS = {KIND_EXPENSE: "Despesa", KIND_INCOME: "Receita"}
MOVEMENT_LABELS = {MOV_DEPOSIT: "Aporte", MOV_WITHDRAW: "Resgate"}


def kind_label(kind: str) -> str:
    return KIND_LABELS.get(kind, kind)


def table_key(base: str, *parts) -> str:
    """Chave da tabela com seleção. Inclui os filtros e uma versão: quando a lista muda
    (filtro, salvar, excluir), a chave muda e a seleção é limpa, em vez de a mesma
    posição passar a apontar para outro registro."""
    version = st.session_state.get(f"_{base}_version", 0)
    return "_".join(str(p) for p in (base, *parts, version))


def reset_selection(base: str) -> None:
    """Limpa a seleção da tabela `base` (chamar depois de salvar/excluir/criar)."""
    st.session_state[f"_{base}_version"] = st.session_state.get(f"_{base}_version", 0) + 1


def month_picker(key: str) -> tuple[int, int]:
    """Seletor de mês/ano. O mês escolhido é compartilhado entre as páginas."""
    today = dt.date.today()
    if "selected_month" not in st.session_state:
        st.session_state["selected_month"] = (today.year, today.month)
    year, month = st.session_state["selected_month"]

    c1, c2, c3, c4 = st.columns([0.6, 2, 1.2, 0.6])
    if c1.button("◀", key=f"{key}_prev", help="Mês anterior", width="stretch"):
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
    if c4.button("▶", key=f"{key}_next", help="Próximo mês", width="stretch"):
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)

    years = list(range(min(year, today.year) - 5, max(year, today.year) + 3))
    new_month = c2.selectbox("Mês", range(1, 13), index=month - 1, format_func=lambda m: MONTHS_PT[m - 1],
                             key=f"{key}_month_{year}_{month}", label_visibility="collapsed")
    new_year = c3.selectbox("Ano", years, index=years.index(year), key=f"{key}_year_{year}_{month}",
                            label_visibility="collapsed")
    st.session_state["selected_month"] = (new_year, new_month)
    return new_year, new_month


def money_input(label: str, value: Decimal | float = 0.0, key: str | None = None, min_value: float = 0.0):
    return st.number_input(label, min_value=min_value, value=float(value), step=10.0, format="%.2f", key=key)


def optional_select(label: str, options: dict[int, str], current: int | None = None, key: str | None = None,
                    none_label: str = "—"):
    keys: list[int | None] = [None, *options]
    index = keys.index(current) if current in keys else 0
    return st.selectbox(label, keys, index=index, key=key,
                        format_func=lambda k: none_label if k is None else options[k])


def required_select(label: str, options: dict[int, str], current: int | None = None, key: str | None = None):
    keys = list(options)
    if not keys:
        st.warning("Cadastre uma categoria em Configurações primeiro.")
        return None
    index = keys.index(current) if current in keys else 0
    return st.selectbox(label, keys, index=index, key=key, format_func=options.get)
