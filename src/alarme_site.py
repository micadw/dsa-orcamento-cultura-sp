#!/usr/bin/env python3
"""
Gera site/alarme26.json (painel de alarme de execução) a partir de
data/alarme/curvas_mensais.csv (gravado por src.coleta_curvas).

Dois níveis: unidade orçamentária (órgão.unidade) e, para desagregar,
projeto-atividade dentro de cada unidade. Sem histórico suficiente
(< 3 anos válidos), grava só o status, para o site avisar.

Uso: python -m src.alarme_site
"""
import argparse, datetime as dt, json, sys
from pathlib import Path

import pandas as pd

from src.alarme import alarmes, backtest, calendario, projecao

ATIPICOS = (2020, 2021)
MIN_HIST = 3
NIVEIS = {"uo": ["orgao", "unidade"], "acao": ["orgao", "unidade", "acao"]}
COLS_SAIDA = ["ytd", "dot_disp", "pct_exec_hoje", "M1_ritmo", "M2_historico", "M3_curva",
              "M4_combinado", "faixa_baixa", "faixa_alta", "pct_projetado", "razao_ritmo",
              "dias_uteis_restantes", "n_anos", "semaforo", "motivos"]


def registros(df: pd.DataFrame, chaves: list) -> list:
    out = df[[*chaves, *[c for c in COLS_SAIDA if c in df]]].copy()
    num = out.select_dtypes("number").columns
    out[num] = out[num].round(4)
    return json.loads(out.to_json(orient="records", force_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--entrada", default="data/alarme/curvas_mensais.csv")
    ap.add_argument("--saida", default="site/alarme26.json")
    a = ap.parse_args()

    base = {"gerado": dt.datetime.now().isoformat(timespec="minutes")}
    if not Path(a.entrada).exists():
        Path(a.saida).write_text(json.dumps({**base, "status": "sem_dados"}), encoding="utf-8")
        print("Sem curvas mensais; rode src.coleta_curvas.", file=sys.stderr)
        return
    df = pd.read_csv(a.entrada, dtype={"orgao": str, "unidade": str, "acao": str})
    ano = int(df["ano"].max())
    mes = int(df.loc[df["ano"] == ano, "mes"].max())
    # só anos encerrados e completos (12 meses) entram no histórico
    completos = df[df["ano"] < ano].groupby("ano")["mes"].nunique()
    hist = [int(y) for y, n in completos.items() if n == 12 and y not in ATIPICOS]
    enc = calendario.encerramento(ano)
    base |= {"ano": ano, "mes": mes, "anos_historico": hist,
             "calendario": {"decreto": enc.decreto, "estimado": enc.estimado,
                            "freio": enc.data_freio.date().isoformat(),
                            "corte_liquidacao": enc.data_corte_liquidacao.date().isoformat()}}
    if len(hist) < MIN_HIST:
        Path(a.saida).write_text(json.dumps({**base, "status": "historico_insuficiente"}), encoding="utf-8")
        print(f"Histórico insuficiente ({len(hist)} anos).", file=sys.stderr)
        return

    df = df[df["ano"].isin(hist + [ano])]
    saida = {**base, "status": "ok"}
    for nome, ch in NIVEIS.items():
        prep = projecao.preparar(df, ch)
        peso = projecao.peso_padrao
        if nome == "uo" and len(hist) >= MIN_HIST + 2:
            bt = backtest.rodar(prep[prep["ano"] < ano], ch, excluir=ATIPICOS, min_hist=MIN_HIST)
            w = backtest.ajustar_peso(bt)
            peso = lambda t, w=w: float(w.get(t, t / 12))
            saida["backtest"] = {"erro_mediano_pct": json.loads(backtest.resumo(bt).to_json()),
                                 "peso_m3": {int(k): v for k, v in w.items()}}
        proj = projecao.projetar(prep, ch, ano, mes, hist, peso=peso)
        saida[nome] = registros(alarmes.avaliar(proj, prep, ch), ch)
    Path(a.saida).write_text(json.dumps(saida, ensure_ascii=False), encoding="utf-8")
    verm = sum(r["semaforo"] == "vermelho" for r in saida["uo"])
    print(f"{ano}-{mes:02d}: {len(saida['uo'])} UOs ({verm} em vermelho) → {a.saida}")


if __name__ == "__main__":
    main()
