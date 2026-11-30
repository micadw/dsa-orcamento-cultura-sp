"""Projeção da execução final por unidade (UO ou qualquer nível de agregação).

Entrada: tabela "longa" com valores ACUMULADOS no ano, um registro por
(ano, mes, chaves...). Colunas mínimas:
    ano, mes, dotacao_atualizada, congelado, liquidado
(e opcionalmente empenhado, pago). Os nomes podem ser mapeados com
`renomear` ao carregar.

Por que acumulado mensal: a base diária da Secretaria de Planejamento é um
retrato do dia; para ter a curva ao longo do ano é preciso guardar retratos
mensais (ou consultar a API do SOF mês a mês).

Métodos (t = último mês observado do ano corrente):
  M1 ritmo      : YTD + média dos últimos 3 incrementos × meses restantes
  M2 histórico  : taxa final média (liquidado/dotação disponível) × dotação disponível
  M3 curva S    : YTD / s̄_t, com s_t = fração do total final já liquidada no mês t
  M4 combinação : w(t)·M3 + (1−w(t))·M2
"""
from __future__ import annotations

import numpy as np
import pandas as pd

METRICA = "liquidado"
S_MINIMO = 0.05  # abaixo disso a curva S é instável (início do ano) → usa M2


def preparar(df: pd.DataFrame, chaves: list[str], metrica: str = METRICA) -> pd.DataFrame:
    """Agrega no nível `chaves` e calcula dotação disponível e incrementos."""
    cols = ["dotacao_atualizada", "congelado", metrica]
    g = df.groupby(["ano", "mes", *chaves], as_index=False)[cols].sum()
    g["dot_disp"] = g["dotacao_atualizada"] - g["congelado"]
    g = g.sort_values([*chaves, "ano", "mes"])
    g["incr"] = g.groupby([*chaves, "ano"])[metrica].diff().fillna(g[metrica])
    return g


def curvas_historicas(prep: pd.DataFrame, chaves: list[str], anos: list[int],
                      metrica: str = METRICA) -> pd.DataFrame:
    """Para cada unidade e mês: média e quantis de s_t, e taxa final média."""
    h = prep[prep["ano"].isin(anos)].copy()
    final = (h[h["mes"] == 12]
             .set_index([*chaves, "ano"])[[metrica, "dot_disp"]]
             .rename(columns={metrica: "final", "dot_disp": "dot_final"}))
    h = h.join(final, on=[*chaves, "ano"])
    h = h[h["final"] > 0]
    h["s"] = h[metrica] / h["final"]
    h["pct_exec"] = h[metrica] / h["dot_final"]
    h["taxa_final"] = h["final"] / h["dot_final"]
    agg = h.groupby([*chaves, "mes"]).agg(
        s_media=("s", "mean"), s_p10=("s", lambda x: x.quantile(0.10)),
        s_p90=("s", lambda x: x.quantile(0.90)),
        pct_p10=("pct_exec", lambda x: x.quantile(0.10)),
        taxa_final=("taxa_final", "mean"), n_anos=("ano", "nunique"))
    return agg.reset_index()


def peso_padrao(mes: int) -> float:
    """w(t) linear: em janeiro pesa a média histórica, em dezembro a curva."""
    return min(max(mes / 12, 0.0), 1.0)


def projetar(prep: pd.DataFrame, chaves: list[str], ano: int, mes: int,
             anos_hist: list[int], metrica: str = METRICA,
             peso=peso_padrao) -> pd.DataFrame:
    """Projeções M1–M4 e faixa P10–P90 para o ano/mes corrente."""
    cur = prep[(prep["ano"] == ano) & (prep["mes"] <= mes)]
    ult = cur[cur["mes"] == mes].set_index(chaves)
    mm3 = cur[cur["mes"] > mes - 3].groupby(chaves)["incr"].mean()
    hist = curvas_historicas(prep, chaves, anos_hist, metrica)
    hist = hist[hist["mes"] == mes].set_index(chaves)

    out = ult[[metrica, "dot_disp"]].rename(columns={metrica: "ytd"})
    out = out.join(hist[["s_media", "s_p10", "s_p90", "pct_p10", "taxa_final", "n_anos"]])
    out["M1_ritmo"] = out["ytd"] + mm3.reindex(out.index).fillna(0) * (12 - mes)
    out["M2_historico"] = out["taxa_final"] * out["dot_disp"]
    estavel = out["s_media"] >= S_MINIMO
    out["M3_curva"] = np.where(estavel, out["ytd"] / out["s_media"], out["M2_historico"])
    # s alto (P90) → projeção baixa; s baixo (P10) → projeção alta
    out["faixa_baixa"] = np.where(estavel, out["ytd"] / out["s_p90"], np.nan)
    out["faixa_alta"] = np.where(estavel, out["ytd"] / out["s_p10"], np.nan)
    w = peso(mes)
    out["M4_combinado"] = w * out["M3_curva"] + (1 - w) * out["M2_historico"]
    # nunca projetar abaixo do já executado
    for c in ("M1_ritmo", "M2_historico", "M3_curva", "M4_combinado", "faixa_baixa"):
        out[c] = np.maximum(out[c], out["ytd"])
    out["pct_projetado"] = out["M4_combinado"] / out["dot_disp"]
    out.insert(0, "mes", mes)
    out.insert(0, "ano", ano)
    return out.reset_index()


def bottom_up(proj_fino: pd.DataFrame, chaves_agregadas: list[str]) -> pd.DataFrame:
    """Soma as projeções do nível fino para um nível mais agregado.

    Compare com `projetar` feito direto no nível agregado (top-down):
    a diferença entre os dois é um diagnóstico de ruído nas séries finas.
    """
    cols = ["ytd", "dot_disp", "M1_ritmo", "M2_historico", "M3_curva", "M4_combinado"]
    agg = proj_fino.groupby(chaves_agregadas, as_index=False)[cols].sum(min_count=1)
    agg["pct_projetado"] = agg["M4_combinado"] / agg["dot_disp"]
    return agg
