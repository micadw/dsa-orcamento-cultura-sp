"""Regras de alarme (semáforo) sobre a saída de `projecao.projetar`.

Três sinais, todos parametrizáveis:
  1. ritmo   : ritmo diário necessário para chegar à meta ÷ ritmo recente
  2. faixa   : % executado hoje abaixo do P10 histórico para o mesmo mês
  3. projeção: % projetado abaixo do limiar baixo ou acima de 100%
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import calendario


@dataclass
class Limiares:
    meta: float = 0.90          # fração da dotação disponível considerada "boa execução"
    ritmo_amarelo: float = 1.2
    ritmo_vermelho: float = 1.5
    pct_baixo: float = 0.80
    pct_alto: float = 1.00


def _dias_uteis_mes(ano: int, mes: int) -> int:
    ini = pd.Timestamp(ano, mes, 1)
    return calendario.dias_uteis(ini, ini + pd.offsets.MonthEnd(0))


def avaliar(proj: pd.DataFrame, prep: pd.DataFrame, chaves: list[str],
            lim: Limiares = Limiares(), cal: pd.DataFrame | None = None) -> pd.DataFrame:
    ano, mes = int(proj["ano"].iloc[0]), int(proj["mes"].iloc[0])
    enc = calendario.encerramento(ano, cal)
    fim_mes = pd.Timestamp(ano, mes, 1) + pd.offsets.MonthEnd(0)
    du_rest = calendario.dias_uteis(fim_mes + pd.Timedelta(days=1), enc.data_corte_liquidacao)

    # ritmo recente: incremento dos últimos 3 meses ÷ dias úteis desses meses
    meses = [m for m in range(max(1, mes - 2), mes + 1)]
    du_rec = sum(_dias_uteis_mes(ano, m) for m in meses)
    rec = (prep[(prep["ano"] == ano) & (prep["mes"].isin(meses))]
           .groupby(chaves)["incr"].sum() / du_rec)

    a = proj.set_index(chaves).copy()
    a["dias_uteis_restantes"] = du_rest
    a["saldo_meta"] = np.maximum(lim.meta * a["dot_disp"] - a["ytd"], 0)
    a["ritmo_necessario"] = a["saldo_meta"] / max(du_rest, 1)
    a["ritmo_recente"] = rec.reindex(a.index)
    a["razao_ritmo"] = a["ritmo_necessario"] / a["ritmo_recente"].replace(0, np.nan)
    a["pct_exec_hoje"] = a["ytd"] / a["dot_disp"]

    sinais = pd.DataFrame(index=a.index)
    sinais["ritmo"] = np.select(
        [a["razao_ritmo"] >= lim.ritmo_vermelho, a["razao_ritmo"] >= lim.ritmo_amarelo],
        [2, 1], 0)
    sinais["faixa"] = (a["pct_exec_hoje"] < a["pct_p10"]).astype(int)
    sinais["projecao"] = np.select(
        [a["pct_projetado"] < lim.pct_baixo, a["pct_projetado"] > lim.pct_alto], [2, 1], 0)

    nivel = sinais.max(axis=1)
    a["semaforo"] = nivel.map({0: "verde", 1: "amarelo", 2: "vermelho"})
    a["motivos"] = sinais.apply(
        lambda r: ", ".join(k for k, v in r.items() if v > 0) or "—", axis=1)
    a["calendario_estimado"] = enc.estimado
    return a.reset_index()
