# Relatório v5-conectividade × v5-portfolio — custo/acesso e portfólio

**Ticket:** #24 (Fase 4) · **Spec:** #15 · **Base:** `feat/metodologia-v5` · **Gerado de:** `backend/data/basins/taquari/v5-portfolio/`.

A v5-portfolio é uma versão **preview**: a v4 continua `latest` e
v1–v3, v5-geometria, v5-sinal e v5-conectividade seguem publicadas
e intocadas. O escore mantém os pesos e os outros quatro componentes
da v5-conectividade; só o componente `cost` muda — sai a heurística
`1 - área/25`, entra o custo transparente de acesso/declive/área.

## Resumo

- **78** trechos; escore médio **0.3513** (v5-conectividade **0.3579**); bandas {'Urgente': 8, 'Alta': 16, 'Média': 34, 'Baixa': 20}; confiança {'low': 4, 'medium': 1, 'high': 73}.
- Acesso OSM em **78/78** trechos (mediana **144.4 m**, p90 **547.5 m**) e declive DEM em **78/78**.
- Custo relativo: mediana **1.17** e p90 **11.26** unidades de esforço; referência do componente **11.499**.
- Portfólio top-20: **20** trechos, **147.5 ha** restauráveis, custo **171.65** de **171.83** unidades; valor **271.6** vs **248.5** do top-20 individual (**9.3%**).
- Ganho de área **2.2%**, de benefício **8.6%**, de área ponderada por conectividade **19.7%**; custo **-0.1%**; top-20 overlap **9/20**.
- Gate V17: **PASS_WITH_WARNS** (100 checagens, 0 FAIL, 9 WARN); V13/V14/V15/V16 herdados sem FAIL; V7 declarado à parte. V1–V17: **0** FAIL / **8** WARN.

## Dados e recorte

| Dataset | Versão/fonte | Licença | Papel |
|---|---|---|---|
| OpenStreetMap | Overpass `out geom`, 2026-11-30T19:56:30Z | ODbL 1.0 | vias `track/unclassified/service/residential`; distância de acesso |
| DEM | Mapzen Terrain Tiles (Terrarium) ~30 m | CC-BY 4.0 | declive do trecho e do caminho de acesso |
| v5-conectividade | artefato publicado no #23 | — | trechos, geometria, sinal, conectividade, escore e confiança de referência |

Recorte: os **78** trechos pontuados da v5-conectividade (baixo
Taquari + afluentes), com a mesma máscara restaurável. A bacia
inteira não é extrapolada. O `field.json` foi gerado com margem de
3 km e busca de acesso até 20 km; o custo satura a distância em 5 km.

## Método

### Acesso e declive

- **Acesso**: menor distância entre a linha do trecho e a linha da
  via OSM mais próxima (`track`, `unclassified`, `service`,
  `residential`); o ponto de acesso é o par mais próximo. Sem via no
  raio, `distance_m=null` e fator de acesso no pior caso.
- **Declive**: maior declive mediano entre o trecho (`slope.median_pct`)
  e o caminho reto até a via (`access.slope.median_pct`), amostrado no
  DEM ~30 m. Sem DEM, o fator de declive é neutro e o custo registra
  `missing=true`.
- OSM é contexto de acesso, não verdade ecológica; DEM é indicativo,
  não topografia de projeto.

### Custo transparente

```
restore_ha = severity × area_ha (buffer restaurável)
cost_units = restore_ha × (1 + 0,75·min(d,5 km)/5 km)
                       × (1 + 0,50·min(declive,30%)/30%)
cost = 1 - min(1, cost_units / referência)
referência = p90 de cost_units entre os trechos com área > 0
```

A referência desta build é **11.499**
unidades. Não há tabela de custo real no repositório: o valor é
**relativo** (1 unidade = esforço de 1 ha em acesso imediato e declive
plano), **sem moeda** e **não é orçamento executável**. O componente
mantém a semântica v4: maior = mais barato. A escolha está declarada
em `methods.json`/`manifest.json` (`cost.real_table=false`).

### Portfólio

```
proximidade = 1 até 500 m do fragmento, decai até 0 em 5 km
benefício = restore_ha + restore_ha × isolamento × proximidade
valor = soma(benefício) + 0,10 × soma(benefício de trechos
        adjacentes no mesmo rio)
orçamento = custo do top-20 individual por escore
```

O otimizador é guloso por valor marginal por unidade de custo,
seguido de busca local determinística (troca/adição). **Não é ótimo
global.** O orçamento é o custo do top-20 individual, para comparação
justa; o portfólio pode gastar menos. O top-20 individual é o ranking
publicado da v5-conectividade.

### Escore, bandas e confiança

- Pesos v4 preservados: `severity 0,35 / no_regen 0,25 /
  connectivity 0,20 / risk 0,15 / cost 0,05`.
- Só `cost` muda; `severity`, `no_regen`, `connectivity`, `risk` e a
  fórmula de banda percentílica continuam iguais.
- O `score_ci` herdado é deslocado por `0,05 × (novo − antigo)`; a
  largura é preservada. O CI é ajustado para conter o escore pontual
  quando o arredondamento a 4 casas o deixa 1e-4 fora. A incerteza do
  custo não é propagada — limitação declarada.

## Resultados

### Cobertura de acesso e custo

| Métrica | Valor |
|---|---|
| Trechos | 78 |
| Com acesso OSM | 78 (100.0%) |
| Com declive DEM | 78 (100.0%) |
| Distância de acesso (média / mediana / p90) | 244.7 / 144.4 / 547.5 m |
| Custo relativo (mediana / p90 / máx.) | 1.17 / 11.26 / 31.50 |
| Área restaurável total | 267.2 ha |

### Portfólio × top-20 individual

| Métrica | Top-20 individual | Portfólio | Delta |
|---|---:|---:|---:|
| Trechos | 20 | 20 | +0 |
| Custo (unidades) | 171.83 | 171.65 | -0.18 |
| Área restaurável (ha) | 144.4 | 147.5 | 3.2 |
| Benefício (ha-eq.) | 227.9 | 247.5 | 19.6 |
| Valor (com adjacência) | 248.5 | 271.6 | 23.1 |
| Valor por custo | 1.446 | 1.582 | 0.136 |
| Área ponderada por conectividade (ha) | 83.5 | 99.9 | 16.4 |
| Pares adjacentes no mesmo rio | 8 | 13 | +5 |
| Trechos a ≤ 500 m de fragmento | 19 | 18 | -1 |
| Top-20 overlap | — | — | 9/20 |

Leitura: com o mesmo orçamento, o portfólio ganha **9.3%** de valor, **2.2%** de área e **19.7%** de área ponderada
por conectividade, mantendo custo praticamente igual (-0.1%). O ganho vem de escolher trechos
maiores e mais conectáveis por unidade de esforço, não de aumentar
o orçamento. A adjacência no mesmo rio contribui com 13 pares contra 8 do individual.

### Trechos selecionados

| # | Trecho | Banda | Área (ha) | Custo (un.) | Benefício (ha-eq.) | Acesso (m) | Declive | Dist. fragmento (m) |
|---:|---|---|---:|---:|---:|---:|---:|---:|
| 1 | `reach_49f8e49636` | Alta | 25.95 | 30.28 | 43.35 | 615.9 | 4.1% | 307.6 |
| 2 | `reach_bb7c5b039f` | Alta | 24.26 | 31.50 | 42.47 | 121.0 | 16.5% | 271.3 |
| 3 | `reach_843c516ccf` | Alta | 21.10 | 23.27 | 33.63 | 391.0 | 2.5% | 156.3 |
| 4 | `reach_835bab3b9c` | Alta | 18.28 | 21.38 | 32.16 | 111.5 | 9.0% | 317.3 |
| 5 | `reach_6796a0d2d4` | Alta | 10.88 | 11.82 | 19.42 | 93.8 | 4.3% | 207.6 |
| 6 | `reach_faf5d88dc2` | Média | 8.67 | 9.15 | 14.66 | 366.7 | 0.0% | 317.3 |
| 7 | `reach_ba4368dcfb` | Urgente | 7.57 | 8.62 | 12.15 | 402.5 | 4.5% | 516.8 |
| 8 | `reach_a780993b2f` | Média | 5.02 | 6.81 | 7.77 | 1 814.5 | 4.0% | 195.3 |
| 9 | `reach_69865b71bf` | Média | 3.79 | 4.17 | 6.56 | 607.3 | 0.6% | 244.2 |
| 10 | `reach_cdef2218ca` | Baixa | 4.14 | 4.74 | 6.29 | 0.0 | 8.7% | 0.0 |
| 11 | `reach_4cecebf8ea` | Alta | 3.62 | 3.95 | 5.22 | 312.4 | 2.5% | 205.0 |
| 12 | `reach_a9d594464b` | Alta | 2.66 | 2.78 | 4.75 | 131.9 | 1.5% | 344.0 |
| 13 | `reach_54c78c4c37` | Baixa | 2.87 | 3.46 | 4.32 | 9.9 | 12.2% | 0.0 |
| 14 | `reach_ff27f5ada1` | Alta | 2.22 | 2.62 | 3.55 | 59.2 | 10.1% | 0.0 |
| 15 | `reach_f732e3c36c` | Média | 1.78 | 1.93 | 3.21 | 150.5 | 3.5% | 735.4 |
| 16 | `reach_8ecbf9b2e8` | Alta | 1.66 | 1.79 | 2.97 | 176.2 | 3.1% | 336.0 |
| 17 | `reach_25f8425f2f` | Média | 1.32 | 1.46 | 2.11 | 52.7 | 5.7% | 207.2 |
| 18 | `reach_81d12b27ef` | Alta | 1.00 | 1.04 | 1.67 | 169.0 | 1.0% | 157.4 |
| 19 | `reach_40870c3d3d` | Média | 0.36 | 0.44 | 0.62 | 1 087.3 | 3.6% | 438.5 |
| 20 | `reach_2cbe6aa932` | Média | 0.40 | 0.44 | 0.61 | 87.3 | 4.6% | 78.1 |

### Ablação v5-conectividade × v5-portfolio

| Métrica | Valor |
|---|---|
| Pares | 78 |
| Escore médio v5-conectividade | 0.3579 |
| Escore médio v5-portfolio | 0.3513 |
| Delta médio / mediano | -0.0066 / -0.0027 |
| Delta mínimo / máximo | -0.0283 / 0.0000 |
| Spearman / Kendall tau-b | 0.998609 / 0.979354 |
| Top-20 overlap | 18/20 |
| Delta do componente cost | -0.1313 |
| Migração de bandas | {'improved': 1, 'worsened': 2, 'same': 75} |

A ablação troca **somente** o componente `cost`; os demais
componentes têm delta 0. O delta do escore é sensibilidade, não
acurácia. O rank permanece estável (Spearman ≥ 0,8 e overlap ≥ 10,
limiares do contrato).

## Gate V17

O V17 valida o bloco `portfolio` (método, custo transparente sem
tabela real, fontes/licenças, orçamento e benefício), a cobertura de
acesso/declive, `portfolio.json` (seleção, orçamento, ganho e
overlap), `access_v5`/`cost_v5`/`portfolio_v5` por trecho e a ablação
que troca só `cost`. O V16 continua validando a conectividade
herdada; V13/V14/V15 seguem herdados da convergência/geometria/sinal.

| Status | Checagem |
|---|---|
| PASS | método de acesso/custo/portfólio publicado em manifest/methods |
| PASS | custo transparente sem tabela real: referência 11.4988 unidades de esforço, sem moeda |
| PASS | fontes OSM (track, unclassified, service, residential) e DEM ~30 m declaradas com licença |
| PASS | portfólio top-20 declarado: orçamento, benefício e bônus de adjacência |
| PASS | pesos v4 preservados; só o componente cost é substituído |
| PASS | cobertura do portfólio reconciliada em 78 trechos |
| PASS | acesso e declive com/sem dado reconciliam a cobertura |
| PASS | portfólio publicado sob orçamento 171.826 unidades e top-20 |
| PASS | seleção do portfólio coerente: 20 trechos únicos do artefato |
| PASS | custo do portfólio (171.649) cabe no orçamento do top-20 individual (171.826) |
| PASS | ganho do portfólio vs top-20 individual: valor +23.0973 (0.092953) |
| PASS | overlap do top-20 reconciliado (9) |
| PASS | access_v5/cost_v5/portfolio_v5 coerentes em 78/78 trechos |
| PASS | ranks do portfólio únicos (1..20) |
| PASS | ablação v5-conectividade×v5-portfolio: 78 pares, delta médio -0.0066 |
| PASS | ablação troca só o componente cost (delta -0.1313) |
| PASS | rank estável: Spearman 0.998609 ≥ 0.8, overlap 18 ≥ 10 |
| PASS | confiança da ablação do portfólio reconcilia os pares |

FAILs em V13/V14/V15/V16: 0/0/0/0; FAILs em V17: 0. Consistência V1–V17: 0 FAIL / 8 WARN.

## v4 / v5-geometria / v5-sinal / v5-conectividade intocadas

A v4 continua com **144** trechos, bandas `{'Urgente': 15, 'Alta': 26, 'Média': 67, 'Baixa': 36}` e confiança `{'low': 140, 'medium': 1, 'high': 3}`; consistência V1–V12 **0** FAIL / **264** WARN. As previews anteriores
seguem `preview: true` e não foram reescritas. O `basins.json`
mantém `latest: v4` e lista as quatro previews.

## Limitações

- OSM é esparso no rural e pode estar desatualizado; distância à via é uma aproximação, não um levantamento de acesso
- DEM ~30 m (SRTM/Terrarium) inclui dossel/edificações; declive é indicativo, não topografia de projeto
- custo em unidades relativas de esforço, sem tabela de custo real e sem moeda; não é orçamento executável
- orçamento do portfólio é o custo do top-20 individual, uma referência interna para comparação — não um edital
- otimização gulosa + busca local: não garante ótimo global
- piloto de trechos da v5-conectividade; não extrapolar para a bacia inteira
- sem campo: conectividade, custo e portfólio são hipóteses de planejamento, não acurácia
- O custo não é orçamento: não há tabela real, moeda ou cotação de
  insumos; o proxy serve para comparar esforço relativo, não para
  executar um edital.
- O portfólio é heurístico (guloso + busca local), não ótimo global;
  outro otimizador pode achar seleção melhor sob o mesmo orçamento.
- Sem campo, o ganho de área/conectividade é uma hipótese de
  planejamento; não é acurácia nem prova de sucesso ecológico.
- O `cost` não propaga incerteza: o CI herdado é deslocado pelo delta
  determinístico do componente.

## Reprodutibilidade

```bash
# 1) acesso/declive do piloto (rede; cacheia OSM/DEM fora do repo)
/tmp/atesto-v5-venv/bin/python backend/jobs/build_field.py \
  --basin taquari --version v5-portfolio --margin-m 3000
# 2) portfólio real (lê <out>/field.json) e publicação
/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_portfolio.py \
  --basin taquari --publish
# 3) validação V1–V17 e relatório
/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v5-portfolio \
  --out backend/data/basins/taquari/v5-portfolio/validation.json
/tmp/atesto-v5-venv/bin/python v2_validation/relatorio_v4_v5_portfolio.py
```

Contrato sintético (sem rede/geo):

```bash
python backend/jobs/build_v5_portfolio.py --synthetic 24 --seed 7 \
  --out /tmp/v5portfolio/taquari/v5-portfolio
python backend/jobs/validate_basin.py --basin taquari \
  --version v5-portfolio --data-root /tmp/v5portfolio \
  --out /tmp/v5portfolio/taquari/v5-portfolio/validation.json
```

## Arquivos

- `backend/app/services/v5_portfolio.py` — custo, otimizador,
  cobertura, metadados e ablação.
- `backend/jobs/build_v5_portfolio.py` — build real/sintético.
- `backend/jobs/validate_basin.py` — gate V17.
- `backend/tests/test_v5_portfolio.py` e
  `backend/tests/test_build_v5_portfolio_contract.py`.
- `docs/v5/08-portfolio-v5.md` — método e limitações.
- `frontend/public/data/basins/taquari/v5-portfolio/` — preview.
