"""Validação retroativa: "se eu tivesse rodado o painel no mês t do ano Y,
quanto teria errado em relação ao executado final?"

Para cada ano Y com pelo menos `min_hist` anos anteriores válidos e cada mês
t = 1..11, projeta usando só anos < Y e mede o erro percentual absoluto.
O resultado define a partir de quando cada método é confiável e permite
estimar o peso w(t) da combinação.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .projecao import METRICA, projetar

METODOS = ["M1_ritmo", "M2_historico", "M3_curva", "M4_combinado"]


def rodar(prep: pd.DataFrame, chaves: list[str], excluir: tuple[int, ...] = (2020, 2021),
          min_hist: int = 3, metrica: str = METRICA, peso=None) -> pd.DataFrame:
    anos = sorted(a for a in prep["ano"].unique() if a not in excluir)
    finais = (prep[prep["mes"] == 12].set_index([*chaves, "ano"])[metrica]
              .rename("real"))
    linhas = []
    for i, y in enumerate(anos):
        hist = anos[:i]
        if len(hist) < min_hist:
            continue
        for t in range(1, 12):
            kw = {} if peso is None else {"peso": peso}
            p = projetar(prep, chaves, y, t, hist, metrica, **kw)
            p = p.join(finais, on=[*chaves, "ano"])
            for m in METODOS:
                linhas.append(p[[*chaves, "ano", "mes", "real"]].assign(
                    metodo=m, previsto=p[m].values))
    bt = pd.concat(linhas, ignore_index=True)
    bt = bt[bt["real"] > 0]
    bt["ape"] = (bt["previsto"] - bt["real"]).abs() / bt["real"]
    return bt


def resumo(bt: pd.DataFrame) -> pd.DataFrame:
    """MAPE (mediana do erro, robusta a outliers) por método × mês."""
    return (bt.groupby(["mes", "metodo"])["ape"].median()
            .unstack("metodo").mul(100).round(1))


def ajustar_peso(bt: pd.DataFrame, grade=np.linspace(0, 1, 21)) -> pd.Series:
    """w(t) que minimiza o erro mediano de w·M3 + (1−w)·M2 em cada mês."""
    piv = bt.pivot_table(index=[c for c in bt.columns
                                if c not in ("metodo", "previsto", "ape")],
                         columns="metodo", values="previsto").reset_index()
    pesos = {}
    for t, g in piv.groupby("mes"):
        erros = [np.median(np.abs(w * g["M3_curva"] + (1 - w) * g["M2_historico"]
                                  - g["real"]) / g["real"]) for w in grade]
        pesos[t] = float(grade[int(np.argmin(erros))])
    return pd.Series(pesos, name="w").rename_axis("mes")
