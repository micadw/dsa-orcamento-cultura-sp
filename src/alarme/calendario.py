"""Calendário de encerramento do exercício (PMSP).

Cada exercício tem dois cortes que mudam o comportamento da execução:
  - data_freio: publicação do decreto de encerramento. A partir dela,
    novos empenhos só com autorização da JOF.
  - data_corte_empenho / data_corte_liquidacao: último dia para emitir
    Notas de Empenho e de Liquidação.

As datas vêm de `data/alarme/calendario_encerramento.csv`, que deve ser preenchido
ano a ano a partir do decreto publicado no DOC. Quando falta um ano, usa-se
o padrão 29/12 e a linha é marcada como `estimado=True`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

CSV_PADRAO = Path(__file__).resolve().parents[2] / "data" / "alarme" / "calendario_encerramento.csv"


@dataclass(frozen=True)
class Encerramento:
    ano: int
    data_freio: pd.Timestamp
    data_corte_empenho: pd.Timestamp
    data_corte_liquidacao: pd.Timestamp
    decreto: str
    estimado: bool


def carregar(caminho: Path | str = CSV_PADRAO) -> pd.DataFrame:
    df = pd.read_csv(caminho, dtype={"decreto": str}, comment="#")
    for c in ("data_freio", "data_corte_empenho", "data_corte_liquidacao"):
        df[c] = pd.to_datetime(df[c])
    return df.set_index("ano")


def encerramento(ano: int, cal: pd.DataFrame | None = None) -> Encerramento:
    cal = carregar() if cal is None else cal
    if ano in cal.index:
        r = cal.loc[ano]
        return Encerramento(ano, r.data_freio, r.data_corte_empenho,
                            r.data_corte_liquidacao, str(r.decreto), False)
    # Padrão quando o decreto do ano ainda não foi cadastrado
    return Encerramento(ano, pd.Timestamp(ano, 11, 28), pd.Timestamp(ano, 12, 29),
                        pd.Timestamp(ano, 12, 29), "não cadastrado", True)


def dias_uteis(inicio: pd.Timestamp, fim: pd.Timestamp,
               feriados: list[str] | None = None) -> int:
    """Dias úteis em [inicio, fim] (seg–sex, menos feriados informados)."""
    if fim < inicio:
        return 0
    return int(np.busday_count(inicio.date(), (fim + pd.Timedelta(days=1)).date(),
                               holidays=feriados or []))
