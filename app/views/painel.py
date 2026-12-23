import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import ui
from app.db import session_scope
from app.formatting import brl, fmt_date, month_label, pct
from app.models import KIND_INCOME
from app.services import dashboard
from app.services import investments as inv_service
from app.services.dates import add_months, month_bounds

# Paleta categórica validada (claro / escuro). Cor segue a série, nunca a posição.
PALETTE = {
    "light": {"s1": "#2a78d6", "s2": "#eb6834", "grid": "#e7e6e2", "text": "#52514e"},
    "dark": {"s1": "#3987e5", "s2": "#d95926", "grid": "#33332f", "text": "#c3c2b7"},
}
try:
    _mode = "dark" if st.context.theme.type == "dark" else "light"
except Exception:
    _mode = "light"
C = PALETTE[_mode]


def _layout(fig: go.Figure, height: int = 320, legend: bool = False) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=8, r=8, t=8, b=8),
        separators=",.",
        showlegend=legend,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, title=None),
        hoverlabel=dict(namelength=-1),
        bargap=0.25,
        bargroupgap=0.08,
        font=dict(color=C["text"]),
    )
    fig.update_xaxes(showgrid=False, linecolor=C["grid"], tickfont=dict(color=C["text"]))
    fig.update_yaxes(gridcolor=C["grid"], zeroline=False, tickfont=dict(color=C["text"]))
    return fig


def _hbar(labels: list[str], values: list[float], texts: list[str], color: str) -> go.Figure:
    """Barras horizontais ordenadas (maior no topo), com valor rotulado na ponta."""
    fig = go.Figure(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            marker=dict(color=color, cornerradius=4),
            text=texts,
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}: %{text}<extra></extra>",
        )
    )
    _layout(fig, height=max(180, 34 * len(labels) + 40))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    # folga à direita para o rótulo da maior barra não ser cortado
    fig.update_xaxes(showgrid=False, showticklabels=False, range=[0, max(values, default=1) * 1.9])
    return fig


st.title("Painel")
year, month = ui.month_picker("painel")
today = dt.date.today()

with session_scope() as s:
    totals = dashboard.month_totals(s, year, month)
    by_cat = dashboard.expenses_by_category(s, year, month)
    series = dashboard.monthly_series(s, year, month, months=12)
    positions = inv_service.positions(s)
    hist = inv_service.history(s, months=12, today=today)
    nxt_start = add_months(dt.date(year, month, 1), 1)
    _, nxt_end = month_bounds(nxt_start.year, nxt_start.month)
    upcoming = dashboard.upcoming(s, nxt_start, nxt_end)

invested = sum((p.invested for p in positions), 0)
patrimony = sum((p.balance for p in positions), 0)

# ---------- KPIs ----------
k1, k2, k3 = st.columns(3)
k1.metric("Receitas do mês", brl(totals["income"]), border=True)
k2.metric("Despesas do mês", brl(totals["expense"]), border=True)
k3.metric("Saldo do mês", brl(totals["balance"]), border=True,
          delta=pct(totals["balance"] / totals["income"]) + " da receita" if totals["income"] else None)

# ---------- Gastos do mês + Receitas x Despesas ----------
c1, c2 = st.columns([1.1, 1.3])
with c1:
    with st.container(border=True):
        st.markdown(f"**Despesas por categoria** · {month_label(year, month)}")
        if by_cat:
            total = sum(float(r["total"]) for r in by_cat)
            fig = _hbar(
                [r["category"] for r in by_cat],
                [float(r["total"]) for r in by_cat],
                [f"{brl(r['total'])} · {float(r['total']) / total * 100:.0f}%".replace(".", ",") for r in by_cat],
                C["s1"],
            )
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        else:
            st.caption("Sem despesas neste mês.")

with c2:
    with st.container(border=True):
        st.markdown("**Receitas × despesas** · últimos 12 meses")
        labels = [month_label(r["year"], r["month"], short=True) for r in series]
        fig = go.Figure()
        for key, name, color in (("income", "Receitas", C["s1"]), ("expense", "Despesas", C["s2"])):
            vals = [float(r[key]) for r in series]
            fig.add_bar(
                x=labels, y=vals, name=name, marker=dict(color=color, cornerradius=4),
                customdata=[brl(v) for v in vals],
                hovertemplate=f"{name}: %{{customdata}}<extra></extra>",
            )
        _layout(fig, legend=True)
        fig.update_layout(barmode="group", hovermode="x unified")
        fig.update_yaxes(tickprefix="R$ ", tickformat=",.0f")
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

        df_series = pd.DataFrame(
            {
                "Mês": labels,
                "Receitas": [brl(r["income"]) for r in series],
                "Despesas": [brl(r["expense"]) for r in series],
                "Saldo": [brl(r["balance"]) for r in series],
            }
        )
        with st.expander("Ver tabela"):
            st.dataframe(df_series, hide_index=True, width="stretch")

# ---------- Investimentos ----------
st.subheader("Onde está o dinheiro")
if not positions:
    st.info("Cadastre seus investimentos na página **Investimentos** para ver a alocação aqui.")
else:
    k4, k5, k6 = st.columns(3)
    k4.metric("Patrimônio", brl(patrimony), border=True, help="Saldo das contas importadas + investimentos")
    k5.metric("Valor aportado (líquido)", brl(invested), border=True)
    k6.metric("Rendimento acumulado", brl(patrimony - invested), border=True,
              delta=pct((patrimony - invested) / invested) if invested else None)
    c3, c4 = st.columns(2)
    with c3:
        with st.container(border=True):
            st.markdown("**Alocação por tipo**")
            alloc = (
                pd.DataFrame([{"type": p.type, "balance": float(p.balance)} for p in positions])
                .groupby("type", as_index=False)["balance"].sum()
                .sort_values("balance", ascending=False)
            )
            tot = alloc["balance"].sum() or 1
            st.plotly_chart(
                _hbar(alloc["type"].tolist(), alloc["balance"].tolist(),
                      [f"{brl(v)} · {v / tot * 100:.0f}%" for v in alloc["balance"]], C["s1"]),
                width="stretch", config={"displayModeBar": False},
            )
    with c4:
        with st.container(border=True):
            st.markdown("**Alocação por instituição**")
            alloc_i = (
                pd.DataFrame([{"inst": p.institution or "Sem instituição", "balance": float(p.balance)}
                              for p in positions])
                .groupby("inst", as_index=False)["balance"].sum()
                .sort_values("balance", ascending=False)
            )
            tot_i = alloc_i["balance"].sum() or 1
            st.plotly_chart(
                _hbar(alloc_i["inst"].tolist(), alloc_i["balance"].tolist(),
                      [f"{brl(v)} · {v / tot_i * 100:.0f}%" for v in alloc_i["balance"]], C["s1"]),
                width="stretch", config={"displayModeBar": False},
            )

    with st.container(border=True):
        st.markdown("**Evolução do patrimônio** · fim de cada mês")
        dates = [month_label(h["date"].year, h["date"].month, short=True) for h in hist]
        fig = go.Figure()
        for key, name, color in (("balance", "Patrimônio", C["s1"]), ("invested", "Valor aportado", C["s2"])):
            vals = [float(h[key]) for h in hist]
            fig.add_scatter(
                x=dates, y=vals, name=name, mode="lines+markers",
                line=dict(color=color, width=2), marker=dict(size=8, color=color),
                customdata=[brl(v) for v in vals],
                hovertemplate=f"{name}: %{{customdata}}<extra></extra>",
            )
        _layout(fig, height=300, legend=True)
        fig.update_layout(hovermode="x unified")
        fig.update_yaxes(tickprefix="R$ ", tickformat=",.0f")
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

# ---------- Próximo mês ----------
st.subheader(f"Previsto para {month_label(nxt_start.year, nxt_start.month)}")
if not upcoming:
    st.caption("Nada previsto (parcelas e recorrências aparecem aqui).")
else:
    up_income = sum((u["amount"] for u in upcoming if u["kind"] == KIND_INCOME), 0)
    up_expense = sum((u["amount"] for u in upcoming if u["kind"] != KIND_INCOME), 0)
    u1, u2, u3 = st.columns(3)
    u1.metric("Receitas previstas", brl(up_income))
    u2.metric("Despesas previstas", brl(up_expense))
    u3.metric("Saldo previsto", brl(up_income - up_expense))
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Data": fmt_date(u["date"]),
                    "Tipo": ui.kind_label(u["kind"]),
                    "Descrição": u["description"],
                    "Categoria": u["category"],
                    "Valor": brl(u["amount"]),
                    "Origem": u["source"],
                }
                for u in upcoming
            ]
        ),
        hide_index=True,
        width="stretch",
    )
