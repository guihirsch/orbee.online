# Relatório de impacto v3 → v4 — Taquari (ticket #11)

Publicação da v4 como `latest` do Taquari. Este relatório compara os 144
trechos da v3 com os 144 da v4 (mesmos ids/geometrias), registra o impacto de
cada correção da metodologia e lista o que ainda é limitação. A validação
completa está em [`evidencias/taquari_v4_validacao.json`](evidencias/taquari_v4_validacao.json)
e o diff por trecho em
[`evidencias/taquari_v3_v4_impacto.json`](evidencias/taquari_v3_v4_impacto.json).

Artefatos de origem: build v3 (quadrado do centroide, janela 2025, bandas
absolutas) e build v4 (`buffer` de 200 m, baseline jun–ago/2023, janela
jun–ago/2026, confiança/bootstrap, bandas relativas e sensibilidade).

## Resumo executivo

- **Escore**: média 0.4266 → 0.5220 (Δ +0.0954); 109 trechos subiram, 35
  desceram e 80 mudaram mais de 0.10. Faixa v3 0.2925–0.6061; faixa v4
  0.2571–0.7749.
- **Ranking**: Spearman v3×v4 = **0.2676**; apenas **6 dos 20** trechos do
  top-20 da v3 continuam no top-20 da v4. A correção muda o ranking, não só a
  escala.
- **Bandas**: v3 tinha 96 Alta + 48 Média (zero Urgente/Baixa); a v4 termina
  com **15 Urgente / 26 Alta / 67 Média / 36 Baixa** (10 trechos rebaixados
  pelo intervalo de confiança).
- **Confiança**: **140 low / 1 medium / 3 high**. O corte de
  `valid_fraction < 0.60` satura o rótulo e precisa de recalibração (seção
  própria abaixo).
- **Crosscheck V7 (CBERS 2026)**: **0 PASS / 1 WARN / 143 FAIL absolutos**,
  Spearman **0.226**. É um FAIL honesto e esperado para DN sem correção
  atmosférica; não é prova de acurácia.
- **Validação final**: 456 checagens totais, **143 FAIL (todos no V7)** e 266
  WARN. A consistência (V1–V6 + V8–V12) fecha **PASS_WITH_WARNS, 0 FAIL**; o
  veredito global é **FAIL** por causa do V7, sem maquiar.

## O que mudou e quanto pesou

### 1. Medição no buffer de 200 m (não no quadrado de ~107 ha)

A v3 calculava NDVI num quadrado de ~1.1 km × 1.0 km ao redor do centroide;
só a área/custo usavam a faixa de 200 m. A v4 rasteriza o buffer ripário de
200 m na grade de 10 m e calcula as estatísticas dentro dele. O efeito é
grande já na mesma janela de 2025:

| Métrica (média dos 144) | v3 2025, quadrado | v4 2025, buffer | v4 2026, buffer |
|---|---:|---:|---:|
| `ndvi_mean` | 0.3708 | 0.3051 | 0.2859 |
| `frac_critico` | 0.1335 | 0.2817 | 0.3340 |
| `frac_moderado` | 0.4399 | 0.5409 | 0.4991 |
| `frac_validos` | 0.7787 | 0.4694 | 0.4712 |

O buffer é uma pegada menor e mais ribeirinha: contém mais água, sombra,
borda e pixels não-válidos pela SCL. Por isso `frac_validos` cai de ~0.78
para ~0.47 **mesmo com a mesma janela de 2025** — o dado que explica a
saturação do rótulo de confiança (seção 5).

**Mudança de denominador (v3 → v4).** Na v3, `frac_critico` e
`frac_moderado` eram calculadas sobre **todos os pixels do bbox** do
centroide: pixels inválidos/NaN entravam no denominador e `NaN < 0.2` era
`False`, então a fração publicada subestimava a criticidade da parte válida.
A v4 passou a usar o denominador correto do contrato: **pixels válidos
dentro do buffer** para `frac_critico`/`frac_moderado`, e **pixels do
buffer** para `frac_validos`. Só o denominador explica parte do salto: na
mesma janela de 2025, o `frac_critico` médio da v3 seria **0.1721** se
recalculado sobre os pixels válidos do quadrado (contra 0.1335 publicado no
bbox); o restante (0.1721 → 0.2817 no buffer) é a mudança de pegada. A
comparação v3×v4 do relatório, portanto, não isola um único efeito — ela
publica a correção completa, e o contrafactual de denominador fica explícito
aqui.

### 2. Baseline same-season jun–ago/2023

`risk` e o déficit do `no_regen` passam a comparar a estação certa
(2023-06-01..2023-08-31), não o pré de verão/2024. Para isolar esse efeito,
recomputamos o escore com as mesmas estatísticas v4 usando o pré como
referência (contrafactual legado):

| Componente (média) | Referência pré (legado) | Referência baseline (v4) |
|---|---:|---:|
| `no_regen` | 0.5857 | 0.3975 |
| `risk` | 0.9235 | 0.8324 |
| escore | 0.5399 | 0.5220 |

A baseline reduz o déficit artificial de sazonalidade e o risco atribuído ao
evento; no conjunto, o escore cai 0.0179 em relação ao contrafactual, mas o
ranking continua sendo dominado pelas outras correções.

### 3. Janela atual 2026

A severidade usa `regen` = 2026-06-01..2026-08-31; 2025 fica preservada como
`regen_2025`. No mesmo buffer, `frac_critico` médio sobe de 0.2817 (2025)
para 0.3340 (2026) e o NDVI médio cai de 0.3051 para 0.2859. A severidade
média publicada é 0.3340, contra 0.1335 na v3 (que media 2025 no quadrado):
o salto combina a pegada do buffer com a janela mais recente.

### 3b. SR 2,5 m na v4 (janela 2026)

O SR deixou de ser ausente na v4. O `build_sr.py` agora resolve a janela do
`manifest.windows.regen` (em vez do default 2025) e recusou o fallback
silencioso para a v4; rodou nos **top-5 por escore** (`--top-n 5`) com a
mesma janela `regen` 2026-06-01..2026-08-31 do score. Resultado: **5/5 PASS**
nos gates G1/G2, 189/188 tiles por trecho, COGs `sr_rgbn.tif`/`ndvi_sr.tif`
publicados em `frontend/public/data/basins/taquari/v4/sr/` e
`sr_summary.json` com a janela e o SHA dos pesos. O V4 passou de WARN para
**11/11 PASS** (incluindo a figura 10 m × SR) e o V6 passou a conferir o SHA
dos pesos (`c895c7da8a8d…`), restando só o WARN de IDs de cena STAC por
trecho. Os cinco trechos com SR são os cinco primeiros do top-20
(`reach_7ea0d536ea`, `reach_803709f74a`, `reach_aa483f428c`,
`reach_6a37f35764`, `reach_8925310867`).

## 4. Confiança, bandas e sensibilidade

- Cada trecho publica `n_cenas_min`, `valid_fraction`, `score_ci` [p05, p95]
  (bootstrap semeado, 1000 reamostragens) e `confidence`.
- As bandas deixam de ser cortes absolutos (0.66/0.40/0.20) e passam a ser
  **relativas** à distribuição da própria versão (p90/p65/p25 = 0.6794 /
  0.5657 / 0.4516). Os cortes absolutos continuam em
  `band_cutoffs_absolute` para comparação e reversão.
- A sensibilidade dos pesos (1000 Dirichlet, seed 42) manteve
  `top20_overlap_mean` = **0.9726** e `kendall_tau_mean` = **0.9347**
  (veredito `robust`); 3 trechos do top-20 têm rank instável (< 0.90).

## Impacto agregado

| Métrica | v3 | v4 |
|---|---:|---:|
| Trechos | 144 | 144 |
| Score médio | 0.4266 | 0.5220 |
| Score mínimo–máximo | 0.2925–0.6061 | 0.2571–0.7749 |
| Bandas | Alta 96, Média 48 | Urgente 15, Alta 26, Média 67, Baixa 36 |
| Confiança | não publicada | low 140, medium 1, high 3 |
| Spearman entre versões | — | 0.2676 |
| Top-20 em comum | — | 6/20 |

Componentes (média dos 144):

| Componente | v3 | v4 | Δ |
|---|---:|---:|---:|
| `severity` | 0.1335 | 0.3340 | +0.2005 |
| `no_regen` | 0.4731 | 0.3975 | -0.0756 |
| `connectivity` | 0.6295 | 0.7142 | +0.0847 |
| `risk` | 0.6033 | 0.8324 | +0.2291 |
| `cost` | 0.9042 | 0.7612 | -0.1430 |

## Bandas: de duas para quatro

A v3 publicava 96 Alta e 48 Média porque os cortes absolutos não foram feitos
para a faixa real dos escores (0.29–0.61): Urgente e Baixa ficavam vazias. A
v4 usa percentis da distribuição, então as quatro bandas são populadas por
construção; antes do rebaixamento por CI a distribuição pontual é 15/36/57/36
e depois é 15/26/67/36 (10 trechos em Alta/Urgente com p05 do CI abaixo do
corte de Alta viram Média com `band_reason=ci_crosses_alta_cutoff`).

Matriz de migração v3 → v4:

| v3 \ v4 | Urgente | Alta | Média | Baixa |
|---|---:|---:|---:|---:|
| Alta (96) | 15 | 18 | 46 | 17 |
| Média (48) | 0 | 8 | 21 | 19 |

A comparação de banda v3×v4 não é maçã-com-maçã: a v3 é absoluta e a v4 é
relativa. O relatório publica as duas para mostrar o efeito da recalibração,
não para tratar a mudança como ganho de qualidade.

## Top-20 da v4 (por escore pontual, não filtrado por confiança)

| # v4 | Trecho | Score v4 | Banda | Confiança | CI p05–p95 | Score v3 | # v3 | Banda v3 | Δscore | Δrank | Estab. top-20 |
|---:|---|---:|---|---|---|---:|---:|---|---:|---:|---:|
| 1 | `reach_7ea0d536ea` | 0.7749 | Urgente | low | 0.762–0.787 | 0.4818 | 25 | Alta | +0.2931 | +24 | 1.000 |
| 2 | `reach_803709f74a` | 0.7728 | Urgente | low | 0.760–0.784 | 0.4725 | 31 | Alta | +0.3003 | +29 | 1.000 |
| 3 | `reach_aa483f428c` | 0.7513 | Urgente | low | 0.735–0.768 | 0.4016 | 93 | Alta | +0.3497 | +90 | 1.000 |
| 4 | `reach_6a37f35764` | 0.7468 | Urgente | low | 0.730–0.763 | 0.5376 | 7 | Alta | +0.2092 | +3 | 1.000 |
| 5 | `reach_8925310867` | 0.7367 | Urgente | low | 0.719–0.753 | 0.5303 | 9 | Alta | +0.2064 | +4 | 1.000 |
| 6 | `reach_aa5efa600c` | 0.7352 | Urgente | low | 0.713–0.756 | 0.4897 | 20 | Alta | +0.2455 | +14 | 1.000 |
| 7 | `reach_344a2809b6` | 0.7286 | Urgente | low | 0.709–0.746 | 0.5002 | 18 | Alta | +0.2284 | +11 | 1.000 |
| 8 | `reach_5b9fb6787c` | 0.7197 | Urgente | low | 0.697–0.741 | 0.5054 | 16 | Alta | +0.2143 | +8 | 1.000 |
| 9 | `reach_9fe5ab970a` | 0.7114 | Urgente | low | 0.696–0.727 | 0.4521 | 46 | Alta | +0.2593 | +37 | 0.999 |
| 10 | `reach_d16b0df888` | 0.7078 | Urgente | high | 0.697–0.719 | 0.4160 | 77 | Alta | +0.2918 | +67 | 1.000 |
| 11 | `reach_ba0e389a44` | 0.7075 | Urgente | low | 0.693–0.723 | 0.4663 | 36 | Alta | +0.2412 | +25 | 1.000 |
| 12 | `reach_a5869f03e9` | 0.7035 | Urgente | low | 0.679–0.728 | 0.4488 | 48 | Alta | +0.2547 | +36 | 1.000 |
| 13 | `reach_ffa4144255` | 0.6996 | Urgente | low | 0.679–0.721 | 0.4447 | 54 | Alta | +0.2549 | +41 | 1.000 |
| 14 | `reach_f3224ab100` | 0.6959 | Urgente | low | 0.680–0.712 | 0.5189 | 13 | Alta | +0.1770 | -1 | 0.996 |
| 15 | `reach_dd3bd22a93` | 0.6801 | Urgente | low | 0.664–0.696 | 0.4465 | 53 | Alta | +0.2336 | +38 | 0.997 |
| 16 | `reach_404ad193b3` | 0.6779 | Alta | low | 0.642–0.712 | 0.3641 | 122 | Média | +0.3138 | +106 | 0.984 |
| 17 | `reach_797e17a534` | 0.6772 | Alta | low | 0.655–0.697 | 0.4277 | 61 | Alta | +0.2495 | +44 | 0.996 |
| 18 | `reach_673973be9c` | 0.6750 | Alta | low | 0.654–0.695 | 0.4565 | 42 | Alta | +0.2185 | +24 | 0.831 |
| 19 | `reach_0b74ff2e45` | 0.6621 | Alta | low | 0.645–0.679 | 0.4071 | 87 | Alta | +0.2550 | +68 | 0.767 |
| 20 | `reach_8ab56afa30` | 0.6610 | Alta | low | 0.645–0.678 | 0.3932 | 105 | Média | +0.2678 | +85 | 0.881 |

Leitura do top-20: 15 Urgente + 5 Alta; **19 dos 20 são low confidence** e 13
têm `n_cenas_min=2`. 17 têm estabilidade de top-20 ≥ 0.90; os três últimos
(0.831, 0.767 e 0.881) estão sinalizados como instáveis na sensibilidade. O
top-1 em escore é low confidence: a lista serve para prospecção e escolha de
piloto, não como diagnóstico.

## (a) Confiança: 140 low / 1 medium / 3 high e o corte de 0.60

Distribuição publicada: **low 140, medium 1, high 3** (`summary.json`).

Gatilhos independentes (um trecho pode disparar mais de um):

| Gatilho da regra `low` | Trechos |
|---|---:|
| `valid_fraction < 0.60` | 136 |
| `n_cenas_min < 3` | 64 |
| largura do CI > 0.10 | 1 |

Combinações: 75 trechos disparam só `valid_fraction`, 60 disparam
`valid_fraction + n_cenas_min`, 4 só `n_cenas_min`, 1
`valid_fraction + CI` e 4 não disparam nenhum gatilho (esses viram 3 high + 1
medium). `valid_fraction`: mínimo 0.1629, p25 0.3953, mediana 0.4921, p75
0.5510, p90 0.5802, máximo 0.8420. A largura do CI tem mediana 0.0412; só 1
trecho passa de 0.10. O problema não é o bootstrap: é o corte de cobertura.

**Por que 0.60 precisa de recalibração.** O limiar foi herdado de uma
expectativa de cobertura alta, mas a v4 mudou a pegada: no quadrado da v3 a
fração válida média em 2025 era 0.7787; no buffer de 200 m, na mesma janela,
é 0.4694. O buffer ripário inclui água, sombra, borda e outros pixels que a
SCL exclui — é uma característica da medição, não sinal de que o escore
naqueles trechos seja lixo. Com 0.60, 136/144 ficam abaixo e o rótulo
satura em 97.2% low, perdendo poder de discriminação: 0.39 e 0.41 continuam
"low" como 0.10 e 0.15, e o top-20 fica 19/20 low. O corte não foi
calibrado contra verdade de campo nem contra a distribuição da nova pegada;
por isso ele deve ser recalibrado no próximo ciclo (por exemplo, com
percentis de `valid_fraction` ou com uma campanha estratificada), e não
simplesmente afrouxado agora para produzir rótulos mais bonitos. Como
ilustração do tamanho do problema, mantendo os outros gatilhos:

| Corte hipotético de `valid_fraction` | low | medium | high |
|---:|---:|---:|---:|
| 0.60 (publicado) | 140 | 1 | 3 |
| 0.55 | 133 | 8 | 3 |
| 0.50 | 123 | 18 | 3 |
| 0.45 | 114 | 27 | 3 |
| 0.40 | 99 | 42 | 3 |

Esses números são cenário, não uma regra nova. O `score_ci` mede só ruído de
amostragem dos pixels do buffer; não mede erro de modelo, sensor ou
atmosfera. O rótulo de confiança deve ser lido junto com o CI e com a
estabilidade de rank, não como probabilidade de acerto.

## (b) V7 2026: 0 PASS / 1 WARN / 143 FAIL absolutos

O crosscheck S2×CBERS-4A foi refeito na janela `regen`
2026-06-01..2026-08-31, lida do `manifest.windows.regen`, com a mesma máscara
de buffer de 200 m e 144/144 trechos:

- **0 PASS / 1 WARN / 143 FAIL** no acordo absoluto por trecho;
- **Spearman 0.226** na ordenação (n=144) — fraca/inconclusiva;
- viés mediano S2−CBERS = **-0.2441**;
- 4 cenas CBERS-4A/WPM na janela; 130 trechos com 1 cena e 14 com 2;
- ΔNDVI médio entre -0.4022 e -0.0468; Δ`frac_critico` entre +0.1678 e
  +0.8772 — o CBERS (DN, sem correção atmosférica) vê muito mais crítico que
  o S2 (reflectância).

O único WARN (`reach_803709f74a`) tem |ΔNDVI| = 0.0468, mas
|Δ`frac_critico`| = 0.1678, acima do limite de PASS (0.10) e dentro do WARN
(0.20). O gate V7 registra PASS na janela 2026 e na cobertura 144/144, WARN na
ordenação e FAIL nos 143 acordos absolutos. **Não houve fallback para 2025**:
se não houvesse cena 2026, o crosscheck sairia WARN explícito. O V7 não é
prova de acurácia; ele mostra que o absoluto entre sensores não é comparável
sem correção atmosférica e que a ordenação de 2026 é fraca. O relatório não
converte esse resultado em PASS nem esconde o V7 atrás da consistência.

## Validação final V1–V12

Publicada em [`evidencias/taquari_v4_validacao.json`](evidencias/taquari_v4_validacao.json)
e nos payloads `backend/data/basins/taquari/v4/validation.json` e
`frontend/public/data/basins/taquari/v4/validation.json`. O documento agora
separa explicitamente `verdicts.consistency` (V1–V6 + V8–V12) de
`verdicts.crosscheck_v7`:

| Gate | Checagens | PASS | WARN | FAIL | Veredito |
|---|---:|---:|---:|---:|---|
| V1 — consistência interna | 4 | 4 | 0 | 0 | PASS |
| V2 — cobertura S2 | 263 | 1 | 262 | 0 | PASS_WITH_WARNS |
| V3 — plausibilidade física | 3 | 3 | 0 | 0 | PASS |
| V4 — SR | 11 | 11 | 0 | 0 | PASS |
| V5 — terreno conhecido | 2 | 1 | 1 | 0 | PASS_WITH_WARNS |
| V6 — proveniência | 2 | 1 | 1 | 0 | PASS_WITH_WARNS |
| V7 — crosscheck CBERS 2026 | 147 | 2 | 2 | 143 | FAIL |
| V8 — máscara do buffer | 4 | 4 | 0 | 0 | PASS |
| V9 — baseline same-season | 4 | 4 | 0 | 0 | PASS |
| V10 — confiança/CI | 2 | 2 | 0 | 0 | PASS |
| V11 — bandas relativas | 11 | 11 | 0 | 0 | PASS |
| V12 — sensibilidade | 3 | 3 | 0 | 0 | PASS |

Totais: **456 checagens, 143 FAIL (todos V7), 266 WARN**. Consistência:
**309 checagens, 0 FAIL, 264 WARN → PASS_WITH_WARNS**. Crosscheck:
**147 checagens, 143 FAIL, 2 WARN → FAIL**. Global: **FAIL** — o FAIL é o V7,
e é o resultado que o crosscheck encontrou.

WARNs que continuam documentados: V2 com 262 avisos de `n_cenas < top_n` e
`frac_validos` baixo nas janelas (tema da recalibração de confiança); V5 com
ordens não-sequenciais (várias linhas OSM); V6 sem IDs de cena STAC por
trecho (o SHA dos pesos SR agora confere); V7 com a ordenação fraca e o WARN
de um trecho.

## Metodologia consolidada

O texto completo está em
[`backend/data/basins/taquari/v4/methods.json`](../backend/data/basins/taquari/v4/methods.json)
e no modal “Metodologia aberta” do portal. Em resumo:

- **Pegada**: buffer ripário de 200 m rasterizado na grade de 10 m; bbox de
  busca = limites do buffer + 30 m; `frac_critico`/`frac_moderado` relativas
  aos pixels válidos do buffer e `frac_validos` relativa aos pixels do buffer.
- **Janelas**: baseline 2023-06-01..2023-08-31; pre 2024-01-01..2024-03-31
  e pos 2024-06-01..2024-08-31 (evento e diff v3); regen_2025
  2025-06-01..2025-08-31; regen 2026-06-01..2026-08-31 (severidade).
- **Componentes**: `severity` = fração crítica em 2026; `risk` =
  (`frac_critico_pos` − `frac_critico_baseline`) × 3; `no_regen` = déficit
  baseline→pos não recuperado em pos→regen; `connectivity` e `cost` como na
  v3.
- **Bandas**: relativas, top 10% Urgente / 25% Alta / 40% Média / 25% Baixa;
  cortes p90/p65/p25 publicados; absolutos antigos preservados em
  `band_cutoffs_absolute`; CI só rebaixa, nunca promove.
- **Sensibilidade**: 1000 Dirichlet (alpha = 50 × peso), seed 42; overlap do
  top-20 0.9726, Kendall tau 0.9347, 3 trechos instáveis.

## Correções do code review (esta revisão)

- **pstack**: artefatos em `docs/pstack-history/metodologia-v4/`
  (`05-review.md`, `05-blast-radius.md`, `06-prova.md`, `decisions.tsv`,
  `review.json`) para o gate advisory.
- **`valid_fraction`**: passou a usar somente `regen` (sem fallback
  `pos`/`pre`) em `confidence.py`, com teste e metadado
  `valid_fraction_window: regen`.
- **V12**: o `rank_stability`/`rank_unstable`/`baseline_rank` por trecho é
  publicado no `reaches.geojson` e reconciliado com o relatório completo e o
  resumo do `methods.json`; divergência vira FAIL. O `refresh_sensitivity.py`
  mantém o GeoJSON sincronizado.
- **UI antiga**: v1–v3 não renderizam baseline/janelas/confiança/bandas v4;
  as janelas exibidas vêm dos campos publicados (sem fallback 2023/2026).
- **SR v4**: janela lida do manifest (2026), top-5 publicado, V4 11/11 PASS.
- **No-scenes**: janelas sem cena publicam `no_scenes`/`status` explícito,
  sem `ndvi_mean`/frações zeradas; o V2 falha se o marcador aparecer.
- **Smells**: `_retry` usa `isinstance`; `splitValidation`/`v16` viraram
  `splitValidationVerdicts`/`consistency`; o predicado de baseline é único
  (`usable_baseline_stats`); contagens de pixels e bbox são calculadas uma vez;
  `BAND_PERCENTILES` deriva de `BAND_SHARES` e cutoff ausente falha; o branch
  morto de `preview` saiu; `_pseudo_pixels` foi removido (bootstrap usa os
  pixels reais ou o valor pontual).
- **`apply_ci_downgrade`**: alvo Média mantido; comentário e teste registram
  que o texto do story 11 é ambíguo.
- **Relatório**: gerador v3→v4 movido para `v2_validation/relatorio_v3_v4.py`
  e referenciado acima.

## Limitações restantes

1. **Sem verdade de campo** o escore é prospecção, não diagnóstico; nenhum
   gate prova acurácia.
2. **V7 absoluto FAIL e Spearman 0.226**: DN do CBERS sem correção
   atmosférica e só 1–2 cenas em 2026; a ordenação é fraca e o absoluto não é
   comparável.
3. **Confiança saturada (limitação declarada)**: 140/144 low, 136 por
   `valid_fraction < 0.60`; o corte precisa de recalibração e o top-20 tem 19
   low. O CI cobre só ruído de amostragem dos pixels — não erro de modelo,
   sensor ou atmosfera. `valid_fraction` usa exclusivamente a janela `regen`;
   não há fallback para `pos`/`pre`.
4. **Bandas relativas são calibração temporária**: quatro bandas populadas
   por construção não significam quatro níveis de urgência validados; até
   haver campo, não comparar bandas v4 com cortes v3.
5. **SR v4 publicado** (top-5, 2026, 5/5 PASS), mas a proveniência ainda é
   incompleta: o V6 mantém WARN de IDs de cena STAC por trecho/janela (só
   `n_cenas` é registrado). O SR cobre 5 dos 144 trechos, não a bacia.
6. **Runtime**: a janela extra aumenta o custo de STAC/composite; o build
   segue offline e sequencial.
7. **Sensibilidade**: 3 trechos do top-20 com rank instável; o top-20 é
   robusto no agregado (overlap 0.9726), não trecho a trecho.
8. **Máscaras**: só SCL; água/urbano/estrada não têm máscara dedicada além
   da SCL.

## Reprodução

```bash
# SR top-5 na janela regen do manifest 2026 (grava backend/.../v4/sr)
/tmp/orbee-jobs/bin/python backend/jobs/build_sr.py \
  --basin taquari --version v4 --top-n 5

# validação final (crosscheck.json já presente na versão)
/tmp/orbee-jobs/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v4 \
  --out backend/data/basins/taquari/v4/validation.json \
  --fig v2_validation/evidencias/taquari_v4_sr_25m.png

# diff machine-readable v3→v4 (script versionado)
/tmp/orbee-jobs/bin/python v2_validation/relatorio_v3_v4.py

# testes e build do portal
/tmp/orbee-jobs/bin/python -m pytest backend/tests -q
cd frontend && VITE_V2_STATIC=1 npm run build
```

O relatório machine-readable por trecho é gerado pelo script versionado
[`v2_validation/relatorio_v3_v4.py`](relatorio_v3_v4.py), a partir dos
GeoJSONs v3 e v4, do `validation.json` e do `crosscheck.json`.

## Evidências publicadas

- [`evidencias/taquari_v4_validacao.json`](evidencias/taquari_v4_validacao.json)
  — validação final V1–V12 com os vereditos separados.
- [`evidencias/taquari_v3_v4_impacto.json`](evidencias/taquari_v3_v4_impacto.json)
  — diff por trecho (score, rank, banda, confiança, estabilidade) e resumos.
- [`evidencias/taquari_v4_cbers_x_s2.png`](evidencias/taquari_v4_cbers_x_s2.png)
  — S2×CBERS 2026 no buffer.
- `backend/data/basins/taquari/v4/` e
  `frontend/public/data/basins/taquari/v4/` — payload publicado (`latest: v4`).
- `backend/jobs/README.md` — comandos e regras dos jobs.
