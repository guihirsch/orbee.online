# Sinal v5 — Sentinel-1, NDMI/EVI/SAVI, série longa e gap-fill

**Ticket:** #22 (Fase 3) · **Spec:** #15 · **Prefactor:** #21
(`signal.py`) · **Base geométrica:** #20 (`v5-geometria`) · **Código:**
`backend/jobs/build_v5_signal.py` · **Serviço:**
`backend/app/services/v5_signal.py` · **Testes:**
`backend/tests/test_v5_signal.py` e
`backend/tests/test_build_v5_signal_contract.py` · **Gate:** V15.

A v5-sinal é uma **preview**: a v4 continua `latest` no seletor e a
v5-geometria continua publicada e intocada. O escore mantém pesos,
componentes, bandas e regra de confiança da v4. O sinal muda as
**observações** — mais cenas S2, Sentinel-1, Landsat e série anual —, não a
fórmula do índice. NDMI, EVI, SAVI e SAR são publicados como camadas
interpretáveis e diagnóstico; entram na ablação como sensibilidade, não como
pesos novos.

## O que o build publica

`backend/data/basins/<bacia>/v5-sinal/`:

| Arquivo | Conteúdo |
|---|---|
| `reaches.geojson` | trechos com score/banda/confiança v4, `geometry_v5` herdada, `stats_*` com índices e `signal_v5` (série, gap-fill, tendência, quebra, SAR) |
| `summary.json` | contagens de banda/confiança, resumo do sinal e da ablação |
| `methods.json` | texto v4 + método v5-geometria + bloco `signal` (fórmulas, fontes, gap-fill, confiança, limitações) |
| `manifest.json` | proveniência, `preview: true`, `geometry`, `signal`, janelas, série, `coverage` e `ablation` |
| `coverage.json` | cobertura da geometria (herdada) + bloco `signal` por janela/ano, cenas, fill, série e limitações |
| `ablation.json` | ablação pareada v5-geometria×v5-sinal: escore, componentes, bandas, rank e confiança |
| `signal_series.json` | série anual por trecho (observada, preenchida, tendência e quebra) |

O `frontend/public/data/basins/<bacia>/v5-sinal/` recebe os mesmos JSONs e o
`basins.json` passa a listar as duas previews:

```json
[{"basin":"taquari",
  "versions":["v1","v2","v3","v4","v5-geometria","v5-sinal"],
  "latest":"v4","preview":"v5-sinal",
  "previews":["v5-geometria","v5-sinal"]}]
```

A API v2 exclui **todas** as previews do `latest`; o seletor abre na v4 e
mostra `v5-geometria (preview)` e `v5-sinal (preview)`. O `ReachPanel` mostra
o bloco de sinal quando `properties.signal_v5` existe.

## Dados e recorte

| Dataset | Versão/fonte | Licença | Papel |
|---|---|---|---|
| Sentinel-2 L2A | Planetary Computer STAC, `sentinel-2-l2a`, B02/B04/B08/B11 + SCL | ESA/Copernicus (dados abertos) | NDVI, NDMI, EVI, SAVI; top-5 cenas, nuvens <20% |
| Sentinel-1 RTC | Planetary Computer STAC, `sentinel-1-rtc`, VV/VH | ESA/Copernicus (dados abertos) | SAR estrutural: RVI, razão VH/VV e dB; top-3 cenas |
| Landsat C2 L2 | Planetary Computer STAC, `landsat-c2-l2`, blue/red/nir08/swir16 + `qa_pixel` | USGS/NASA (domínio público) | gap-fill óptico; 30 m reamostrado para 10 m |
| ANA/BHO, OSM, Copernicus GLO-30 | herdados da v5-geometria | dados abertos ANA / ODbL 1.0 © OSM / © DLR-Airbus | unidade restaurável, máscaras e HAND |
| MapBiomas | não usado nesta build | CC BY 4.0 | opcional (`--mapbiomas` na v5-geometria) |

**Recorte.** O build parte dos 78 trechos pontuados da v5-geometria (baixo
Taquari + afluentes) e mantém a máscara restaurável: buffer variável, HAND ≤
5 m e exclusões de água/urbano/estrada/infraestrutura. A bacia inteira não é
extrapolada. A cobertura do sinal é declarada no `coverage.json` por trecho,
janela e ano.

**Janelas do escore** (as mesmas da v4/v5-geometria): baseline
2023-06-01..2023-08-31, pre 2024-01-01..2024-03-31, pos
2024-06-01..2024-08-31, regen_2025 2025-06-01..2025-08-31 e regen
2026-06-01..2026-08-31.

**Série longa:** 2019–2026, uma composição por ano na estação seca jun–ago,
para separar soterramento de enchente de desmate e medir tendência/quebra.

## Método

### Índices ópticos

| Índice | Fórmula | Bandas S2 | Papel |
|---|---|---|---|
| NDVI | `(NIR - RED) / (NIR + RED)` | B08, B04 | verde/estrutura; alimenta o escore v4 |
| NDMI | `(NIR - SWIR1) / (NIR + SWIR1)` | B08, B11 | umidade de dossel; camada e diagnóstico |
| EVI | `2.5*(NIR-RED) / (NIR + 6*RED - 7.5*BLUE + 1)` | B08, B04, B02 | menos saturação em dossel denso |
| SAVI | `((NIR-RED)/(NIR+RED+0.5))*1.5` | B08, B04 | solo exposto; `L=0.5` |

- Reflectância S2 em 0..1 (DN/10000); SCL válido 4/5 **por cena**, não a
  mediana do SCL. Isso evita que a mediana de códigos esconda pixel válido.
- **Offset de baseline**: desde a baseline de processamento 04.00
  (25/01/2022), o L2A publica DN com +1000 de offset radiométrico. O STAC do
  Planetary Computer não aplica esse offset nos assets S2; o build subtrai
  1000 DN antes de /10000 **nas camadas de sinal e na série** para baseline
  ≥ 04.00. Sem isso, a série 2019–2026 quebra artificialmente em 2022
  (2019–2021 sem offset vs 2022+ com offset). O escore usa a ponte v4 (sem
  offset + Landsat), declarada em `signal_v5.calibration`. SCL não leva
  offset.
- Landsat C2 L2 já vem em reflectância de superfície (escala/offset do
  STAC). O `qa_pixel` remove preenchimento, nuvem dilatada, cirrus, nuvem,
  sombra e neve.
- Um pixel só é considerado de uma fonte se **todas** as bandas necessárias
  forem finitas naquela fonte. Não se mistura banda S2 com banda Landsat no
  mesmo índice.

### Sentinel-1 RTC

- VV/VH em potência linear (gamma0 RTC); **RVI** = `4*VH/(VV+VH)` e razão
  `VH/VV`; dB = `10*log10`. VV ≤ 0, VH < 0, NaN e denominador zero não
  entram.
- RTC é corrigido por terreno, mas o STAC não publica ângulo de incidência;
  a normalização por ângulo do prefactor (#21) **não** é aplicada nesta
  build. O `methods.json` declara essa lacuna.
- C-band satura em dossel muito denso; SAR é complemento ao óptico, não
  substituto cego.

### Série longa, tendência e quebra

- Uma composição por ano (2019–2026), estação seca jun–ago.
- Tendência: **Theil–Sen** (slope robusto) + **OLS** (intercepto/r²); série
  com menos de 3 observações devolve `sufficient=false` e `null`, sem reta
  inventada.
- Quebra: degrau descritivo por mediana, `min_segment=2`, `min_effect=0,05`;
  sem p-valor, sem causalidade. Publica `index`, `time`, `before`, `after`,
  `delta`, `n_before`, `n_after`.
- A série observada mantém `null` onde não há observação. A série preenchida
  é publicada separada (`*_filled`) e cada ano tem `source`:
  `observed`, `interpolated` ou `missing`.

### Gap-fill

Ordem publicada:

1. **Sentinel-2** completo na janela (top-5, SCL válido);
2. **Landsat C2 L2** apenas onde o S2 não tem observação completa (top-3,
   `qa_pixel` válido, 30 m reamostrado para a grade de 10 m);
3. **interpolação linear** apenas em lacuna interna entre duas observações,
   com no máximo 2 anos consecutivos. Borda e lacuna longa ficam `null`.

A interpolação **não conta como cena** e não entra em `n_cenas`; entra em
`gap_fill.n_filled` e em `source`. Nenhuma lacuna vira zero. O
`coverage.json` publica `n_observed`, `n_filled`, `n_missing` e a fração
preenchida por trecho/ano.

### Escore e confiança

- Pesos e componentes **v4 preservados**: `severity 0,35`, `no_regen 0,25`,
  `connectivity 0,20`, `risk 0,15`, `cost 0,05`.
- **Duas calibrações, declaradas.** O escore usa NDVI na calibração v4:
  S2 **sem** o offset de baseline 04.00 + gap-fill Landsat (mesma escala da
  v4/v5-geometria; o Landsat entra em reflectância de superfície nativa e só
  cobre pixel sem S2). As camadas de sinal (NDMI/EVI/SAVI, série e SAR) usam
  reflectância corrigida. A recalibração do índice com a reflectância
  corrigida é trabalho da Fase 4; a v5-sinal preserva a fórmula e os
  limiares v4 para isolar o efeito das observações de sinal.
- `stats_*` publica `ndvi_mean` na ponte v4 e `ndvi_corrected_mean` na
  reflectância corrigida; `signal_v5.calibration` declara a distinção.
- `n_cenas` passa a contar **cenas ópticas S2 + Landsat** com ao menos um
  pixel válido na máscara restaurável. A regra low/médio/high é a mesma da
  v4: low se `n_cenas_min < 3`, `valid_fraction < 0,60` ou largura do CI >
  0,10; médio na faixa limítrofe; alto caso contrário.
- `score_ci` continua o bootstrap semeado dos pixels NDVI válidos (1000
  reamostragens), na ponte v4 (S2 sem offset + Landsat).
- A série longa **não** entra em `n_cenas_min`; ela informa tendência/quebra
  e cobertura, não a contagem de cenas do escore.

## Cobertura e ablação

O `coverage.json` publica, no bloco `signal`:

- janelas: esperadas/observadas, S2/Landsat/S1 por janela, fração válida e
  fração de fill;
- série: observações, anos preenchidos, ausências, por ano;
- SAR: cenas, trechos com S1 e janelas com S1;
- tendência/quebra: trechos suficientes e quebras detectadas;
- janelas sem pixel válido e limitações.

A ablação (`ablation.json`) usa **o mesmo trecho e as mesmas janelas de
escore**. Compara a v5-geometria publicada com a v5-sinal:

- delta de escore (média/mediana/mín/máx), contagem maior/menor/igual;
- delta médio por componente;
- migração de banda;
- Spearman, Kendall tau-b e overlap do top-k;
- migração de confiança e contagem low→low/low→high etc.

O delta mede **sensibilidade às observações de sinal**, não acurácia. O
escore usa a ponte v4, então a ablação isola o efeito de mais cenas S2,
Landsat e da série/confiança — não a correção radiométrica, que fica nas
camadas de sinal. A recalibração do índice com reflectância corrigida fica
para a Fase 4. Sem campo, a alegação máxima é validade convergente, robustez
e reprodutibilidade.

## Resultados desta build

Build real do piloto (78 trechos; `--workers 4`), com os artefatos em
`backend/data/basins/taquari/v5-sinal/`:

| Métrica | Valor |
|---|---|
| Trechos pontuados | 78 |
| Bandas | Urgente 8 · Alta 17 · Média 33 · Baixa 20 |
| Confiança | low 4 · medium 1 · high 73 |
| Janelas observadas | 390/390 (100%) |
| Cobertura válida média | 99,9% |
| Preenchimento Landsat médio | 1,7% |
| Observações anuais | 624 (78×8) |
| Anos interpolados | 0 |
| Trechos com S1 | 78/78 (100%) |
| Cenas S1 na série | 1 274 |
| Tendência suficiente | 78 |
| Quebras detectadas | 52 |
| Ablação: delta médio de escore | -0,0327 |
| Ablação: Spearman / tau-b | 0,912 / 0,781 |
| Ablação: top-20 overlap | 14 |
| Confiança low v5-geometria → v5-sinal | 31 → 4 |
| V15 | PASS |

A ponte v4 (NDVI sem offset + Landsat) manteve o rank estável (Spearman
0,912) e o top-20 com 14/20 trechos; a confiança caiu de 31 para 4 low. O
delta de NDVI corrigido vs ponte v4 na janela regen é **+0,238**, publicado
em `summary.signal.corrected_ndvi_delta_mean` e no relatório. Isso mostra
que a correção radiométrica é material; por isso ela fica nas camadas de
sinal, não no escore, até a recalibração da Fase 4.

## Gate V15

O V15 só se aplica a manifests com bloco `signal` (v5-sinal). Ele exige:

- `signal.method` e `methods.signal.method` iguais;
- índices `ndvi/ndmi/evi/savi`, SAR `sentinel-1-rtc` VV/VH, série
  `2019..2026` jun–ago, gap-fill S2→Landsat→interpolação e
  `score.formula=v4_weights_unchanged`;
- `coverage.signal` reconciliado (`n_reaches`, janelas, S2/Landsat/S1,
  frações em [0,1], série observada+preenchida+ausente = trechos×anos);
- `ablation.json` com pares, delta de escore finito, rank em [-1,1],
  top-k coerente, componentes, confiança reconciliada e **rank estável**
  (Spearman ≥ 0,8 e top-20 overlap ≥ 10, quando houver 20 trechos);
- **confiança menos saturada** (`n_low_sinal ≤ n_low_geometria`);
- `signal_v5` coerente por trecho: série de 8 anos, gap-fill soma, tendência
  suficiente/`null`, quebra coerente, janelas com `n_cenas =
  n_s2+n_landsat`, índices em faixa plausível e máscara consistente.

Os testes de contrato corrompem série, rank, cobertura e contagem de cenas
para garantir que o V15 pega regressão. O V14 continua rodando pela geometria
herdada; a v4 mantém V1–V12 e não recebe V14/V15.

## Como rodar

Insumos pesados (fora do repo; cache do #20 em
`~/.cache/orbee-jobs/geometry` e `/tmp/orbee-jobs/geometry`):

```bash
# build real (piloto de 78 trechos; cache de janelas em /tmp/orbee-jobs/signal)
/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_signal.py \
  --basin taquari --workers 4 \
  --out backend/data/basins/taquari/v5-sinal

# validação V1–V15
/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v5-sinal \
  --out backend/data/basins/taquari/v5-sinal/validation.json

# relatório
/tmp/atesto-v5-venv/bin/python v2_validation/relatorio_v4_v5_sinal.py
```

Modo sintético (sem rede/geo; mesmo contrato e V15):

```bash
python backend/jobs/build_v5_signal.py --synthetic 12 --seed 7 \
  --out /tmp/v5sinal/taquari/v5-sinal
python backend/jobs/validate_basin.py --basin taquari --version v5-sinal \
  --data-root /tmp/v5sinal --out /tmp/v5sinal/taquari/v5-sinal/validation.json
```

Testes:

```bash
cd backend
python -m pytest tests/test_v5_signal.py tests/test_build_v5_signal_contract.py -q
python -m pytest tests -q
```

## Limitações

- **Sem campo**: cobertura, tendência e ablação não são acurácia; a alegação
  máxima é validade convergente, robustez e reprodutibilidade.
- **Piloto**: 78 trechos do baixo Taquari + afluentes; não extrapolar para a
  bacia inteira.
- **Landsat 30 m**: reamostrado para 10 m; não é uma segunda cena de 10 m e
  carrega incerteza de mistura de pixel.
- **Interpolação**: só lacuna interna curta; não é observação e não conta
  como cena.
- **SAR**: RTC sem normalização por ângulo nesta build; C-band satura em
  dossel denso. SAR não substitui o óptico.
- **NDVI**: satura em dossel denso; EVI/SAVI reduzem, mas não entram no
  escore v4 nesta fase.
- **Duas calibrações**: o escore usa NDVI na escala v4 (sem offset de
  baseline 04.00) e as camadas de sinal usam reflectância corrigida. A
  diferença é declarada em `signal_v5.calibration`; unificar o índice exige
  recalibrar limiares/bandas na Fase 4, fora do escopo do #22.
- **Série anual**: uma composição por ano não captura fenologia intra-anual;
  a quebra é descritiva, sem teste de significância.
- **MapBiomas**: não usado nesta build; as máscaras continuam OSM/ANA.
- **ANA 1:250.000**: rede generalizada e defasada; o erro posicional é
  herdado da v5-geometria.

## Testes e evidências

- `backend/tests/test_v5_signal.py`: gap-fill, merge S2/Landsat, índices,
  SAR, série/tendência/quebra, ablação, cobertura e JSON seguro.
- `backend/tests/test_build_v5_signal_contract.py`: build sintético,
  artefatos, `signal_v5`, V15 passando e falhando em série/rank/cobertura/
  cenas, API com múltiplas previews e v4/v5-geometria intocadas.
- Relatório: [`v2_validation/relatorio_v4_v5_sinal.md`](../../v2_validation/relatorio_v4_v5_sinal.md)
  e evidências em `v2_validation/evidencias/taquari_v5_sinal_*.json`.
