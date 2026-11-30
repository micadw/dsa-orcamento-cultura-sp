import numpy as np
import pandas as pd
import pytest

from src.alarme import alarmes, backtest, calendario, projecao

CH = ["uo", "acao"]


def sintetico(seed=0, anos=range(2015, 2027), mes_atual=10):
    """Curva S logística + pico de dezembro + ruído, 3 UOs × 2 ações."""
    rng = np.random.default_rng(seed)
    linhas = []
    for uo, perfil in [("UO_A", 0.95), ("UO_B", 0.80), ("UO_C", 0.65)]:
        for acao in ("1001", "2002"):
            for ano in anos:
                dot = 1e7 * rng.uniform(0.8, 1.2)
                taxa = np.clip(perfil + rng.normal(0, 0.03), 0.3, 1.0)
                m = np.arange(1, 13)
                s = 1 / (1 + np.exp(-(m - 7) / 1.8))
                s = s / s[-1] * 0.85
                s[-1] = 1.0  # dezembro concentra ~15%
                s = np.clip(s + rng.normal(0, 0.01, 12), 0, None)
                s = np.maximum.accumulate(s) / max(np.maximum.accumulate(s)[-1], 1e-9)
                for mi in m:
                    if ano == anos[-1] and mi > mes_atual:
                        break
                    linhas.append(dict(ano=ano, mes=mi, uo=uo, acao=acao,
                                       dotacao_atualizada=dot, congelado=0.0,
                                       liquidado=dot * taxa * s[mi - 1]))
    return pd.DataFrame(linhas)


@pytest.fixture(scope="module")
def prep():
    return projecao.preparar(sintetico(), CH)


def test_calendario_cadastrado_e_padrao():
    e = calendario.encerramento(2025)
    assert not e.estimado and e.data_corte_liquidacao == pd.Timestamp("2025-12-29")
    assert calendario.encerramento(2030).estimado


def test_curva_s_monotona_e_termina_em_1(prep):
    h = projecao.curvas_historicas(prep, CH, list(range(2015, 2026)))
    assert np.allclose(h[h["mes"] == 12]["s_media"], 1.0)
    for _, g in h.groupby(CH):
        assert g.sort_values("mes")["s_media"].is_monotonic_increasing


def test_projecao_m3_perto_do_real(prep):
    p = projecao.projetar(prep, CH, 2025, 10, list(range(2015, 2025)))
    real = prep[(prep.ano == 2025) & (prep.mes == 12)].set_index(CH)["liquidado"]
    erro = (p.set_index(CH)["M3_curva"] / real - 1).abs()
    assert erro.max() < 0.10
    assert (p["faixa_baixa"] <= p["M3_curva"]).all()
    assert (p["M3_curva"] <= p["faixa_alta"]).all()


def test_bottom_up_soma(prep):
    p = projecao.projetar(prep, CH, 2026, 10, list(range(2015, 2026)))
    bu = projecao.bottom_up(p, ["uo"])
    assert np.isclose(bu["ytd"].sum(), p["ytd"].sum())


def test_semaforo_ordena_uos(prep):
    p = projecao.projetar(prep, CH, 2026, 10, list(range(2015, 2026)))
    a = alarmes.avaliar(p, prep, CH)
    por_uo = a.groupby("uo")["pct_projetado"].mean()
    assert por_uo["UO_A"] > por_uo["UO_C"]
    assert set(a.loc[a.uo == "UO_C", "semaforo"]) == {"vermelho"}
    assert a["calendario_estimado"].all()  # 2026 ainda sem decreto cadastrado


def test_backtest_m3_vence_m1_no_fim_do_ano(prep):
    bt = backtest.rodar(prep, CH, excluir=())
    r = backtest.resumo(bt)
    assert r.loc[10, "M3_curva"] < r.loc[10, "M1_ritmo"]
    w = backtest.ajustar_peso(bt)
    assert w.loc[11] >= w.loc[2]


def test_coleta_curvas_agrega_por_unidade_e_acao():
    from src.coleta_curvas import agregar
    lin = [{"codUnidade": "10", "codProjetoAtividade": "6354", "valOrcadoAtualizado": "1000,00",
            "valCongelado": "100", "valEmpenhadoLiquido": "500", "valLiquidado": "300", "valPagoExercicio": "200"},
           {"codUnidade": "10", "codProjetoAtividade": "6354", "valOrcadoAtualizado": "1000",
            "valCongelado": "0", "valEmpenhadoLiquido": "100", "valLiquidado": "50", "valPagoExercicio": "50"}]
    r = agregar(lin, 2025, 3, "25")
    assert r == [[2025, 3, "25", "10", "6354", 2000.0, 100.0, 600.0, 350.0, 250.0]]


def test_alarme_site_ponta_a_ponta(tmp_path):
    import json, subprocess, sys
    d = sintetico().rename(columns={"uo": "unidade"})
    d["orgao"] = "25"
    for c in ("empenhado", "pago"):
        d[c] = d["liquidado"]
    ent, sai = tmp_path / "c.csv", tmp_path / "a.json"
    d.to_csv(ent, index=False)
    subprocess.run([sys.executable, "-m", "src.alarme_site", "--entrada", ent, "--saida", sai], check=True)
    j = json.loads(sai.read_text())
    assert j["status"] == "ok" and j["ano"] == 2026 and j["mes"] == 10
    assert 2020 not in j["anos_historico"] and len(j["uo"]) == 3 and len(j["acao"]) == 6
    assert "peso_m3" in j["backtest"]
