# Relatório v5 final — incerteza, robustez e congelamento

**Ticket:** #25 (Fase 4) · **Spec:** #15 · **Base:** `feat/metodologia-v5` · **Fonte:** v5-portfolio · **Gerado de:** `backend/data/basins/taquari/v5/`.

A v5 final congela a v5-portfolio. O escore pontual, as bandas, os
componentes, o custo e o portfólio **não** foram recalculados: a v5
acrescenta incerteza (Monte Carlo de pesos, insumos e geometria),
rank stability, intervalos por trecho e o bloco de congelamento com
hashes. A v4 continua `latest`; a v5 é uma candidata congelada.

## Resumo

- **78** trechos; escore médio **0.3513**; bandas {'Urgente': 8, 'Alta': 16, 'Média': 34, 'Baixa': 20}; confiança {'low': 4, 'medium': 1, 'high': 73}.
- Monte Carlo: **1000** sorteios, seed **42**, quatro eixos (pesos, insumos, geometria e combinado).
- Top-20 combinado: overlap médio **90.5%**, Kendall tau médio **0.9084**, leitura **robust**; **6** trecho(s) do top-20 sinalizado(s) como instável(is).
- Cenários: pesos 91.2%/0.921; insumos 96.7%/0.965; geometria 97.4%/0.986.
- Validação V1–V18 (V13 convergência + V14–V18): **PASS_WITH_WARNS** (114 checagens, 0 FAIL, 9 WARN); V18 com **0 FAIL**; V7 declarado à parte (PASS_WITH_WARNS, 0 FAIL).
- Congelamento: **10** artefatos com SHA-256 em `freeze.json`; `latest` = **v4**; `frozen` = **sim**; `candidate` = **sim**.

## O que está congelado

- Versão `v5`; método `v5-2026-11`; fonte `v5-portfolio`.
- Pesos: `severity 0.35 / no_regen 0.25 / connectivity 0.2 / risk 0.15 / cost 0.05`.
- Cortes relativos: `Urgente ≥ 0.629 · Alta ≥ 0.4285 · Média ≥ 0.2177 · Baixa ≥ 0.0`.
- Congelada em `2026-11-30T23:55:30.309418+00:00`; commit de referência `7fe6fd2fa3a54ec246b2ac313182fffef9b3fbcd`.
- Política: v5 congelada: qualquer mudança de pesos, cortes, componentes, geometria, sinal, custo, portfólio ou validação exige v6; a v5 não é editada.

## Método de incerteza

### Pesos

1000 sorteios Dirichlet com concentração 50 em torno dos pesos
aprovados, mesma seed do build. O cenário `weights` reproduz o
relatório de sensibilidade que já alimenta o V12; ele mede a
dependência do ranking em relação à escolha de pesos, não acurácia.

### Insumos (confiança/sinal)

Um deslocamento normal semeado por trecho é aplicado aos componentes
`severity`, `no_regen`, `connectivity` e `risk`. O sigma é derivado
do intervalo bootstrap de 90% já publicado em `score_ci`:

```
sigma = (score_ci_p95 − score_ci_p5) / 2 / 1,645
piso 0,0015 · teto 0,15 · clip z em ±2
```

O deslocamento é comum aos quatro componentes, então o escore médio
não é enviesado; a incerteza de pixel/modelo continua sendo o
bootstrap publicado. O Monte Carlo não repara viés de alerta nem
erro de modelo.

### Geometria (buffer/HAND)

Cenários declarados, sem novo processamento de raster:

| Cenário | Regra |
|---|---|
| `geometry_base` | geometria publicada (buffer variável/HAND 5 m) |
| `buffer_200` | buffer fixo de 200.0 m nos trechos com largura medida; fallback já publicado nos demais (método, não faixa legal) |
| `hand_2m` | razão da sensibilidade HAND 2 m / 5 m = 0.253278 / 0.310532 |
| `hand_10m` | razão da sensibilidade HAND 10 m / 5 m = 0.381849 / 0.310532 |

A área restaurável muda pelo fator do cenário; a severidade acompanha
com elasticidade 0,5 e o componente `cost` é recalculado com a
referência congelada. O buffer 200 m usa `200 / buffer_m` quando a
largura foi medida. É uma análise de sensibilidade declarada, não
uma re-extração de máscara.

### Combinado

Cada sorteio combina um peso Dirichlet, um deslocamento de insumo por
trecho e um cenário de geometria. O intervalo publicado é p5–p95 por
trecho; `rank_stability` é a fração dos sorteios em que o trecho
permanece no top-20. Abaixo do limiar de 90%, um trecho do top-20 é
marcado como instável. O top-20 é uma medida de robustez do ranking,
não de acurácia.

## Resultados

### Cenários

| Eixo | Top-20 mantido | Kendall tau | Instáveis | Leitura |
|---|---:|---:|---:|---|
| Pesos | 91.2% | 0.9211 | 6 | robust |
| Insumos | 96.7% | 0.9649 | 1 | robust |
| Geometria | 97.4% | 0.9861 | 1 | robust |
| Combinado | 90.5% | 0.9084 | 6 | robust |

Leitura: o ranking completo (Kendall) e o top-20 permanecem
estáveis sob cada eixo isolado; o combinado é o cenário mais
exigente e ainda fica na faixa `robust`. A cauda do top-20 (posições
14–20) concentra os trechos instáveis — é onde a decisão de campo
deve ser tratada como hipótese.

### Top-20 combinado

| # | Trecho | Escore p5–p95 | Rank p5–p95 | Permanência | Status |
|---:|---|---:|---:|---:|---|
| 1 | `reach_6af9be0817` | 0.685–0.870 | 1–3 | 100.0% | estável |
| 2 | `reach_cb24bec152` | 0.662–0.805 | 1–4 | 100.0% | estável |
| 3 | `reach_98f4f6a484` | 0.588–0.770 | 2–9 | 99.9% | estável |
| 4 | `reach_e7f0c9b870` | 0.605–0.776 | 2–8 | 99.9% | estável |
| 5 | `reach_db6bc93a1c` | 0.612–0.740 | 3–8 | 100.0% | estável |
| 6 | `reach_372622d46a` | 0.575–0.694 | 4–10 | 100.0% | estável |
| 7 | `reach_dca6f90c3b` | 0.575–0.714 | 4–10 | 99.9% | estável |
| 8 | `reach_ba4368dcfb` | 0.597–0.684 | 4–9 | 100.0% | estável |
| 9 | `reach_bb7c5b039f` | 0.532–0.681 | 5–13 | 99.9% | estável |
| 10 | `reach_4347af2d1c` | 0.513–0.669 | 7–14 | 99.3% | estável |
| 11 | `reach_6796a0d2d4` | 0.505–0.624 | 9–15 | 100.0% | estável |
| 12 | `reach_843c516ccf` | 0.480–0.607 | 11–16 | 99.3% | estável |
| 13 | `reach_7bdb4699aa` | 0.460–0.620 | 10–22 | 92.9% | estável |
| 14 | `reach_fd6180b11b` | 0.454–0.598 | 11–25 | 89.2% | instável |
| 15 | `reach_a9d594464b` | 0.438–0.602 | 10–19 | 97.3% | estável |
| 16 | `reach_835bab3b9c` | 0.456–0.573 | 11–26 | 82.7% | instável |
| 17 | `reach_32a4658c2e` | 0.412–0.585 | 12–28 | 76.1% | instável |
| 18 | `reach_4cecebf8ea` | 0.414–0.545 | 16–25 | 67.6% | instável |
| 19 | `reach_49f8e49636` | 0.404–0.539 | 16–25 | 62.1% | instável |
| 20 | `reach_ff27f5ada1` | 0.381–0.531 | 14–33 | 43.8% | instável |

### Portfólio publicado (herdado, sem ajuste)

- 20 trechos; 147.5 ha restauráveis; custo 171.65 de 171.83 unidades; valor 271.6 vs 248.5 do top-20 individual (9.3%).
- O portfólio não é reotimizado em cada sorteio; a incerteza mede a
  estabilidade do top-20 por escore, não a do otimizador.

## Congelamento e hashes

`freeze.json` é a evidência. SHA-256 dos artefatos publicados:

| Arquivo | SHA-256 |
|---|---|
| `ablation.json` | `6874e102401d5157f3de1be7e360486724b3a492fc821d5344deac816a9256e1` |
| `coverage.json` | `12b48766229ee846b20a03244d57ae5d5ad935378a099f0f4c79c8bb5ecaddac` |
| `field.json` | `eb55d9c4931f332ae5f9aefe28685bda24b4d9f9184c334a21e94214de029772` |
| `manifest.json` | `4166d68f7d717cb4c584eed2d4ea5bc3e8e774e7326751f6a5168a55ad719203` |
| `methods.json` | `4388ea699056919be5bd3ed4d8cba0267e4a9b0962d507d592573a9a43915b8a` |
| `portfolio.json` | `d47676855e9f50802e0826bad08fbd0c2de3ced8da574bb9b844222a5cfcf1ef` |
| `portfolio_ablation.json` | `fccca48c46190b499f194afef35630fa33a26a85c84da77a87b14adf352342fe` |
| `reaches.geojson` | `e9f6b77c091ab5fd483a57ac5341deef1bbfedf9c654b6d1c62a1d6021a20028` |
| `summary.json` | `7b974845fadacc4e4e42f33a39e4eaa73633bab882c90667aead983a37508c6c` |
| `uncertainty.json` | `c7d6de5252423e69d9d94fcc16f2ca21bcfdbffb78372beaad829552756b8598` |

Hashes da fonte v5-portfolio ficam em `source_artifacts` no mesmo
arquivo. O V18 recomputa os dois conjuntos e exige que o escore,
banda, componentes, CI e portfólio sejam idênticos à fonte.

### Regras de mudança

1. v5 é congelada como candidata; a v4 continua latest até o campo.
2. Nenhum peso, corte, componente, geometria, insumo ou dado da v5 é ajustado depois do congelamento.
3. Correção ou ajuste metodológico exige v6 em pasta nova, com diff explícito e nova validação.
4. Os hashes do freeze.json são a evidência; qualquer divergência é uma nova versão, não uma edição da v5.
5. O campo valida a v5 congelada; não se ajusta o alvo depois.

**Promoção:** candidata congelada; v4 latest. A promoção depende do campo e de decisão explícita, nunca de reajuste do alvo.

## Validação V1–V18 (V13–V18 explícitos)

O mapa de gates é: **V13** convergência da v4 (schema, n, fontes,
limitações e hashes); **V14** geometria/cobertura; **V15** sinal;
**V16** conectividade; **V17** portfólio; **V18** incerteza e
congelamento. O spec #15 previa V13–V16; a implementação separou
conectividade, portfólio e incerteza em V16–V18, sem renumerar os
gates já publicados.

Veredito: **PASS_WITH_WARNS** — 114 checagens, 0 FAIL, 9 WARN. Consistência V1–V18 (fora V7): **PASS_WITH_WARNS** (0 FAIL / 8 WARN). V7 (CBERS) fica separado: **PASS_WITH_WARNS**, 0 FAIL, 1 WARN.

### V13 — convergência

O V13 lê `v2_validation/convergencia_v4.json` e exige schema
`convergencia_v4/v1`, `n=144` reconciliado com o design, fontes com
status/n/limitações, e os 8 hashes da v4 congelada. Ausência,
schema inválido ou hash divergente é FAIL.

### V18

| Status | Checagem |
|---|---|
| PASS | v5 congelada como candidata; v4 continua latest |
| PASS | Monte Carlo declarado: scenario_monte_carlo, seed 42, 1000 sorteios e quatro cenários |
| PASS | hashes SHA-256 de 10 artefatos conferem |
| PASS | todos os artefatos do contrato estão no freeze |
| PASS | pesos, cortes, methods_version e fonte congelados reconciliam |
| PASS | regras de mudança publicadas: v6 ou nada; a v5 não é editada |
| PASS | relatório de incerteza reconciliado com 78 trechos e cenários completos |
| PASS | top-20 combinado: overlap 0.9050, Kendall tau 0.9084, 6 instável(is) (robust) |
| PASS | uncertainty_v5 por trecho reconhece intervalo, rank e cenários em todos os trechos |
| PASS | intervalo p5–p95 contém o escore publicado em 78/78 trechos |
| PASS | escore/banda/componentes/CI/portfólio idênticos à v5-portfolio em 78 trechos (só campos aditivos) |
| PASS | pesos e cortes da v5 são os da v5-portfolio; nenhum ajuste depois do congelamento |
| PASS | v4 intocada (8 hashes conferem) |
| PASS | portal mantém v4 latest e lista v5 como congelada/candidata |

### WARNs desta build

| Gate | Detalhe |
|---|---|
| V2 | reach_49c0819492/stats_pos: n_cenas=2 < top_n=3 (janela apertada; déficit de cobertura) |
| V2 | reach_c4cfb8dfe6/stats_pos: n_cenas=2 < top_n=3 (janela apertada; déficit de cobertura) |
| V3 | recuperação pos→regen só em 70/78 comparáveis |
| V4 | sem sr_summary (versão sem SR) |
| V7 | sem crosscheck.json (Fase A não rodada p/ esta versão; v4 exige a janela regen 2026) |
| V5 | rios mistos: ['arroio_castelhano', 'arroio_do_couto', 'arroio_dos_pinheiros', 'arroio_forquetinha', 'arroio_grande', 'arroio_jacar', 'arroio_jacarezinho', 'arroio_marcelino', 'arroio_marrec_o', 'arroio_pedras_brancas', 'arroio_po_o_d_antas', 'arroio_putinga', 'arroio_sampaio', 'arroio_taquari_mirim', 'rio_das_antas', 'rio_f_o', 'rio_forqueta', 'rio_guapor', 'rio_pardinho', 'rio_taquari'] |
| V5 | ordens não-sequenciais (várias linhas OSM): [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 5, 14, 16, 17, 18, 19, 22, 23, 24, 28, 30, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55] |
| V6 | pesos SR fora do alcance (não recomputado) |
| V6 | gap de proveniência: IDs das cenas STAC por trecho/janela (só n_cenas registrado) (registrar no próximo build) |

Os WARNs são herdados e declarados: janelas com 2 cenas, rios
mistos, ordens OSM não sequenciais, ausência de SR e de crosscheck
CBERS nesta versão, e gaps de proveniência de cenas. Nenhum é FAIL.

## v4 e previews intocadas

A v4 continua `latest` com **144** trechos, bandas {'Urgente': 15, 'Alta': 26, 'Média': 67, 'Baixa': 36} e confiança {'low': 140, 'medium': 1, 'high': 3}. O V18 confere os 8 hashes
congelados da v4 (manifest, methods, reaches, summary, crosscheck,
validation, sr_summary e field). As quatro previews anteriores
(`v5-geometria`, `v5-sinal`, `v5-conectividade`, `v5-portfolio`)
seguem com `preview: true`; a v5 é `frozen: true` e `candidate: true`
no seletor, sem virar `latest`.

## Limitações

- sem campo: intervalo e rank stability medem robustez do ranking, não acurácia.
- os cenários de geometria usam a sensibilidade publicada (buffer 200 m e HAND 2/5/10 m); não são um novo processamento de raster.
- a incerteza de insumos usa o bootstrap já publicado (score_ci) como proxy; não repara erro de modelo, mistura de pixel ou viés de alerta.
- o Monte Carlo não otimiza o portfólio em cada sorteio; mede a estabilidade do top-20 por escore.
- a v5 continua um piloto de 78 trechos; não extrapolar para a bacia inteira.
- OSM e DEM continuam aproximações de acesso/declive, sem levantamento de campo.
- Sem campo, a v5 não pode ser chamada de acurada: a alegação
  máxima é validade convergente + robustez + reprodutibilidade.
- O Monte Carlo de geometria é uma sensibilidade declarada, não uma
  nova extração de máscara/HAND.
- O top-20 é a lista por escore; o portfólio publicado é uma
  heurística separada e não é reotimizado em cada sorteio.

## Pendências para a v6 (não implementadas nesta correção)

- **Potencial de regeneração no escore:** entra como componente/insumo
  novo, muda a fórmula e exige nova validação; não pode ser editado
  dentro da v5 congelada.
- **Integração de S1/EVI no escore:** hoje o sinal muda as observações,
  não os pesos/componentes; incorporá-lo ao índice é mudança de modelo.
- **APP legal no crosscheck CAR:** a camada pública usada é de imóveis,
  não de APP declarada; usar APP legal exige outra fonte/contrato e
  autorização, sem reescrever a v4.

Justificativa: a v5 está congelada para o campo; qualquer mudança de
modelo, peso ou alvo antes do campo quebraria o congelamento. Essas
três frentes ficam para a v6, em pasta nova, com diff explícito e
nova validação.

## Reprodutibilidade

```bash
# 1) congelar a v5 a partir da v5-portfolio publicada (rede não usada)
/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_freeze.py \
  --basin taquari --publish
# 2) validação V1–V18 (V13 convergência; V14–V18 fases) e relatório
/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v5 \
  --out backend/data/basins/taquari/v5/validation.json
/tmp/atesto-v5-venv/bin/python v2_validation/relatorio_v5_final.py
# 3) contrato sintético (sem rede/geo)
python backend/jobs/build_v5_freeze.py --synthetic 24 --seed 7 \
  --out /tmp/v5final/taquari/v5
```

## Evidências

- `v2_validation/evidencias/taquari_v5_final_incerteza.json`
- `v2_validation/evidencias/taquari_v5_final_freeze.json`
- `v2_validation/evidencias/taquari_v5_final_validacao.json`
- `v2_validation/evidencias/taquari_v5_final_portfolio.json`
- `backend/data/basins/taquari/v5/` e espelho em
  `frontend/public/data/basins/taquari/v5/`
