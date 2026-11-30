#!/usr/bin/env python3
"""
Curvas mensais de execução (API-SOF v4) para o painel de alarme.

Para cada ano, mês e órgão, consulta a posição das dotações ao fim do mês
(recurso `despesas`, com anoDotacao/mesDotacao) e grava os valores ACUMULADOS
agregados por órgão · unidade · projeto-atividade em
data/alarme/curvas_mensais.csv.

Por que não usar os empenhos: o registro de empenho traz a posição atual
(liquidado e pago de hoje), não a do fim de cada mês; a curva sairia errada.

Dados no nível de dotação, sem credores: não há dado pessoal neste arquivo.

Incremental: meses de anos encerrados já gravados não são consultados de novo;
o mês corrente e o anterior são sempre refeitos (ainda mudam).

Exemplos:
  python -m src.coleta_curvas --teste                     # 1 página, mostra campos e mapeamento
  python -m src.coleta_curvas --anos 2026                 # ano corrente (rodar no CI)
  python -m src.coleta_curvas --anos 2015-2025            # carga histórica (uma vez, manual)
"""
import argparse, csv, datetime as dt, sys, time
from collections import defaultdict
from pathlib import Path

from src.coleta_sof import get, lista_de, obter_token
from src.empenhos_site import digitos, num

SAIDA = Path("data/alarme/curvas_mensais.csv")
COLS = ["ano", "mes", "orgao", "unidade", "acao", "dotacao_atualizada", "congelado",
        "empenhado", "liquidado", "pago"]

# Nomes possíveis (a v4 nem sempre segue a documentação); comparação sem maiúsculas.
CAMPOS = {
    "org": ["codOrgao"], "uni": ["codUnidade"],
    "pa": ["codProjetoAtividade", "codProjAtividade"],
    "atual": ["valOrcadoAtualizado", "valAtualizado", "valDotacaoAtualizada"],
    "cong": ["valCongelado", "valCongeladoLiquido"],
    "emp": ["valEmpenhadoLiquido", "valEmpenhado"],
    "liq": ["valLiquidado"],
    "pago": ["valPagoExercicio", "valPago"],
}
OBRIGATORIOS = ("uni", "pa", "atual", "emp", "liq")


def mapear(cabecalho) -> dict:
    baixo = {c.lower(): c for c in cabecalho}
    return {k: next((baixo[c.lower()] for c in cands if c.lower() in baixo), None)
            for k, cands in CAMPOS.items()}


def consultar(token: str, ano: int, mes: int, orgao: str, max_paginas=None) -> list:
    linhas, pagina, tam = [], 1, 50
    while True:
        resp = get("despesas", {"anoDotacao": ano, "mesDotacao": f"{mes:02d}",
                                "codOrgao": orgao, "numPagina": pagina}, token)
        if (resp.get("metadados") or {}).get("txtStatus") == "SEM_REGISTROS":
            break
        lote = lista_de(resp)
        linhas += lote
        if len(lote) < tam or (max_paginas and pagina >= max_paginas) or pagina >= 2000:
            break
        pagina += 1
        time.sleep(0.3)
    return linhas


def agregar(linhas: list, ano: int, mes: int, orgao: str) -> list:
    if not linhas:
        return []
    m = mapear(linhas[0].keys())
    faltam = [k for k in OBRIGATORIOS if not m[k]]
    if faltam:
        sys.exit(f"Campos não encontrados na resposta de 'despesas': {faltam}. "
                 f"Rode com --teste e ajuste CAMPOS. Disponíveis: {sorted(linhas[0])}")
    acc = defaultdict(lambda: [0.0] * 5)
    for r in linhas:
        k = (digitos(r[m["uni"]]).zfill(2), digitos(r[m["pa"]]).zfill(4))
        v = acc[k]
        v[0] += num(r[m["atual"]]); v[1] += num(r[m["cong"]]) if m["cong"] else 0.0
        v[2] += num(r[m["emp"]]); v[3] += num(r[m["liq"]]); v[4] += num(r[m["pago"]]) if m["pago"] else 0.0
    return [[ano, mes, orgao, u, a, *[round(x, 2) for x in v]] for (u, a), v in sorted(acc.items())]


def ler_existente() -> list:
    if not SAIDA.exists():
        return []
    with open(SAIDA, encoding="utf-8") as f:
        return [r for r in csv.reader(f)][1:]


def anos_arg(s: str) -> list:
    if "-" in s:
        a, b = s.split("-")
        return list(range(int(a), int(b) + 1))
    return [int(s)]


def checar_mes_ignorado(novas: list) -> None:
    """Se o liquidado de um ano encerrado é idêntico em todos os meses, a API
    ignorou mesDotacao e devolveu a posição atual: a curva não serve."""
    total = defaultdict(float)                      # (ano, órgão, mês) → liquidado
    for r in novas:
        total[(r[0], r[2], r[1])] += r[8]
    por_ano = defaultdict(list)
    for (ano, org, mes), v in total.items():
        por_ano[(ano, org)].append(round(v))
    for (ano, org), vals in por_ano.items():
        if ano < dt.date.today().year and len(vals) == 12 and len(set(vals)) == 1 and vals[0] > 0:
            print(f"ATENÇÃO {ano} órgão {org}: liquidado igual em todos os meses — "
                  "a API pode estar ignorando mesDotacao.", file=sys.stderr)


def main():
    hoje = dt.date.today()
    ap = argparse.ArgumentParser()
    ap.add_argument("--anos", default=str(hoje.year), help="ex.: 2026 ou 2015-2025")
    ap.add_argument("--orgaos", nargs="+", default=["25", "79"])
    ap.add_argument("--teste", action="store_true", help="1 página do mês corrente, mostra campos")
    a = ap.parse_args()
    token = obter_token()

    if a.teste:
        lin = consultar(token, hoje.year, hoje.month, a.orgaos[0], max_paginas=1)
        if not lin:
            sys.exit("Sem registros no teste.")
        print("Campos:", ", ".join(sorted(lin[0])))
        print("Mapeamento:", mapear(lin[0].keys()))
        return

    existentes = ler_existente()
    feitos = {(int(r[0]), int(r[1]), r[2]) for r in existentes}
    recentes = {(hoje.year, hoje.month), (hoje.year, hoje.month - 1)} if hoje.month > 1 else {(hoje.year, 1)}
    novas, refeitos = [], set()
    for ano in anos_arg(a.anos):
        ultimo = hoje.month if ano == hoje.year else 12
        for mes in range(1, ultimo + 1):
            for org in a.orgaos:
                if (ano, mes, org) in feitos and (ano, mes) not in recentes:
                    continue
                lin = consultar(token, ano, mes, org)
                novas += agregar(lin, ano, mes, org)
                refeitos.add((ano, mes, org))
                print(f"{ano}-{mes:02d} órgão {org}: {len(lin)} dotações", file=sys.stderr)
    checar_mes_ignorado(novas)

    mantidas = [r for r in existentes if (int(r[0]), int(r[1]), r[2]) not in refeitos]
    todas = sorted(mantidas + [[str(x) for x in r] for r in novas],
                   key=lambda r: (int(r[0]), int(r[1]), r[2], r[3], r[4]))
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    with open(SAIDA, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(COLS); w.writerows(todas)
    print(f"{len(novas)} linhas novas/refeitas · total {len(todas)} → {SAIDA}")


if __name__ == "__main__":
    main()
