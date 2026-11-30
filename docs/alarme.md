# Painel de alarme de execução orçamentária

Projeta a execução final (liquidado) de cada unidade orçamentária da cultura
e de cada projeto-atividade dentro dela, e acende um semáforo quando o ritmo
não fecha até o corte do decreto de encerramento.

## Calendário do exercício (PMSP)

Dois decretos por ano:

- **Execução orçamentária** (janeiro; 2026: Decreto 64.904/2026). A despesa
  fica limitada às cotas da Junta Orçamentário-Financeira (JOF), que pode
  congelar recursos a qualquer momento.
- **Encerramento do exercício** (fim de novembro; 2025: Decreto 64.755/2025).
  A partir da publicação, novos empenhos só com autorização da JOF. Empenhos
  autorizados e liquidações vão até 29/12. Saldos não liquidados são anulados
  em 31/12, salvo inscrição em restos a pagar.

As datas ficam em `data/alarme/calendario_encerramento.csv`, uma linha por
ano. Ano sem decreto cadastrado usa 28/11 e 29/12 e aparece como "estimado".

## Dados

`src/coleta_curvas.py` consulta a API-SOF v4 (recurso `despesas`, com
`anoDotacao` e `mesDotacao`) e grava a posição **acumulada ao fim de cada
mês**, por órgão · unidade · projeto-atividade, em
`data/alarme/curvas_mensais.csv`.

- Os empenhos não servem para isso, porque cada registro traz o liquidado e o pago
  de hoje, não os do fim do mês.
- A base diária da SEPLAN também não serve: é um retrato do dia, e a consolidada é anual.
- O coletor avisa se o liquidado de um ano encerrado vier igual em todos os
  meses, sinal de que a API ignorou o mês de referência.

## Métrica

- **Liquidado.** O empenho de janeiro é inflado pelos empenhos anuais de
  despesas contínuas, o que distorce a curva.
- **Denominador:** dotação atualizada menos congelado.

## Métodos (t = último mês observado)

| Método | Cálculo | Papel |
|---|---|---|
| M1 ritmo | YTD + média dos últimos 3 incrementos × meses restantes | inércia de curto prazo; ignora dezembro |
| M2 histórico | taxa final média × dotação disponível | referência que não usa o ano corrente |
| M3 curva S | YTD ÷ s̄ₜ (fração do total final já liquidada no mês t) | sazonalidade, inclusive o pico de dezembro |
| M4 combinação | w(t)·M3 + (1−w(t))·M2 | projeção principal |

- **Faixa:** P10–P90 da dispersão histórica de sₜ.
- **Início do ano:** se s̄ₜ < 5%, a curva é instável e M3 usa M2.
- **Piso:** nenhuma projeção fica abaixo do já executado.
- **Peso w(t):** ajustado pela validação retroativa quando há 5 ou mais anos
  válidos; senão, é t/12.

## Semáforo

| Sinal | Amarelo | Vermelho |
|---|---|---|
| Ritmo necessário até o corte (meta de 90%) ÷ ritmo dos últimos 3 meses | ≥ 1,2 | ≥ 1,5 |
| % executado hoje abaixo do P10 histórico do mês | sim | — |
| % projetado da dotação disponível | > 100% | < 80% |

Os limiares ficam em `src/alarme/alarmes.py` (`Limiares`).

## Validação retroativa

Para cada ano passado (com 3 ou mais anos anteriores) e cada mês de 1 a 11, projeta usando só os
anos anteriores e mede o erro contra o liquidado final. 2020 e 2021 ficam
fora por serem atípicos. O resumo vai para `site/alarme26.json`
(`backtest.erro_mediano_pct`).

## Rodar

```bash
python -m src.coleta_curvas --teste          # confere campos da API (exige SOF_KEY/SOF_SECRET)
python -m src.coleta_curvas --anos 2015-2025 # carga histórica, uma vez (ou workflow curvas-historicas)
python -m src.alarme_site                    # gera site/alarme26.json
python -m pytest tests                       # testes com dados sintéticos
```

## Pendências

- Validar os nomes de campo do recurso `despesas` com `--teste`.
- Cadastrar os decretos de encerramento de anos anteriores e o de 2026.
- Tabela de correspondência de códigos de unidade ao longo dos anos.
- Separar emendas e marcar congelamentos da JOF.
- Aba do painel em `site/index.html`.
- Reconciliação hierárquica (MinT) se as projeções dos dois níveis divergirem.

## Referências

- Liebman, J. B.; Mahoney, N. (2017). Do expiring budgets lead to wasteful
  year-end spending? *American Economic Review*, 107(11), 3510–3549.
  Atualizado por: McCue, C. P. et al. (2021), *JPBAFM*, 33(5), 513–532;
  Klymak, M.; Baumann, S. (2022), evidência da Ucrânia.
- Nogueira, E. J. S. (2026). Previsão da despesa primária do Governo
  Central: estatística, aprendizado de máquina e combinação de previsões.
  *Cadernos de Finanças Públicas*, 26(01).
- Carneiro, L. M.; Costa, M. C. (2021). Fatores associados ao erro de
  previsão de despesa orçamentária nos municípios brasileiros. *Cadernos de
  Finanças Públicas*, 21(2).
- Hyndman, R. J.; Athanasopoulos, G. (2021). *Forecasting: principles and
  practice*, 3. ed. (previsão hierárquica).
