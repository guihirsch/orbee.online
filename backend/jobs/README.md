# Jobs offline da v2

Scripts batch que **não rodam no processo web**. Geram artefatos versionados
servidos pela API v2 como arquivos estáticos.

## build_basin.py

Gera `reaches.geojson + summary.json + methods.json + manifest.json` por
bacia/versão a partir de rios OSM + Sentinel-2 (Planetary Computer) + índice
de prioridade (`app/core/priority_weights.py`).

```bash
pip install -r backend/jobs/requirements.txt

# Piloto Pardo (trechos v1 + Pardinho), só 2 trechos (smoke real):
python backend/jobs/build_basin.py --basin pardo \
  --region "Sinimbu, Rio Grande do Sul, Brasil" \
  --pilot-bbox -52.7608 -29.5547 -52.4759 -29.3064 \
  --limit-reaches 2 --out backend/data/basins/pardo/v1

# Sintético (sem rede/deps geo — valida pipeline + API):
python backend/jobs/build_basin.py --basin pardo --synthetic 8 \
  --out backend/data/basins/pardo/v1
```

Build atômico: escreve em diretório temporário e renomeia no fim; nunca
publica artefato parcial. Reprocessar = nova pasta de versão (`v2/`, …).
Janelas padrão (`pre/pos/regen`) espelham a Fase 0 (`v2_validation/`).

### v4 — medição no buffer de 200 m

A partir da pasta `v4`, o job mede o NDVI **dentro do buffer ripário**, não no
quadrado de ~1 km ao redor do centroide:

- o bbox de busca STAC é derivado dos limites do buffer + `--buffer-margin-m`
  (padrão 30 m), em vez de `centroide ± 0.005°`;
- o buffer é rasterizado na grade do NDVI (10 m) e as estatísticas usam
  `app/services/buffer_stats.py` (`frac_critico` relativa aos pixels válidos do
  buffer; `frac_validos` relativa aos pixels do buffer);
- o build falha rápido (`S2BufferOutside`) se a máscara vier vazia ou se o
  buffer cair fora/truncado no raster; janela sem cena é marcada com
  `no_scenes`/`status` explícito (sem `ndvi_mean`/frações zeradas) e o V2
  falha, para nunca publicar zero silencioso;
- `manifest.json`/`methods.json` registram `buffer_m`, margem, método da
  máscara, bbox derivado e as janelas; cada trecho publica `search_bbox`,
  `n_pixels_buffer`/`n_pixels_validos` e as stats por janela.

### v4 — baseline jun–ago/2023 e janela 2026

A v4 compara a estação certa (ticket #6):

- `baseline`: 2023-06-01..2023-08-31 (referência same-season, antes da enchente);
- `regen`: 2026-06-01..2026-08-31 (janela atual, usada na severidade);
- `regen_2025`: 2025-06-01..2025-08-31 (comparação de um ano);
- `pre`/`pos` (2024) continuam para o evento e o diff com a v3.

`risk` compara `frac_critico_pos` com `frac_critico_baseline`; o déficit do
`no_regen` é `ndvi_mean_baseline - ndvi_mean_pos`. As cinco janelas elevam o
tempo de STAC/composite em ~2/3 sobre a v3. O manifest/methods publicam
`baseline_window` e `windows`; o payload por trecho ganha `stats_baseline` e
`stats_regen_2025`.

```bash
python backend/jobs/build_basin.py --basin taquari \
  --region "Lajeado, Rio Grande do Sul, Brasil" \
  --pilot-bbox -52.15 -29.62 -51.75 -29.28 \
  --river taquari --out backend/data/basins/taquari/v4

python backend/jobs/validate_basin.py --basin taquari --version v4 \
  --out v2_validation/evidencias/taquari_v4_validacao.json
```

Para refazer só o composite (sem OSM), reuse os trechos de uma versão
anterior com `--reaches-from backend/data/basins/taquari/v3/reaches.geojson`.
As geometrias/ids são preservados e o build recalcula bbox do buffer e stats.

O gate V8 do `validate_basin.py` verifica buffer/máscara/bbox e rejeita
`n_pixels_buffer=0`. O gate V9 exige a baseline jun–ago/2023 declarada no
manifest/methods e `stats_baseline` em todos os trechos (mesma estação).

### v4 — confiança e intervalo do escore

Cada trecho publica `n_cenas_min`, `valid_fraction`, `score_ci` e
`confidence` (ticket #7):

- `n_cenas_min`: mínimo de cenas entre as janelas do escore
  (baseline/pos/regen; pré/pos/regen sem baseline utilizável);
- `valid_fraction`: fração válida do buffer na janela atual (`regen`);
- `score_ci` `[p05, p95]`: bootstrap semeado (1000 reamostragens dos pixels
  válidos do buffer, semente derivada da seed do build + id do trecho);
- `confidence`: `low` se `n_cenas_min < 3`, `valid_fraction < 0,60` ou
  largura do CI > 0,10; `medium` na faixa limítrofe (`valid_fraction < 0,75`
  ou largura > 0,08); `high` caso contrário. A regra fica em
  `methods.json`/`manifest.json` (`confidence`) e é conferida pelo V10.

O bootstrap acrescenta ~1 min ao build (não refaz STAC). A mesma seed
reproduz o mesmo CI; um `score_ci` já publicado é preservado na reexecução.

```bash
python backend/jobs/validate_basin.py --basin taquari --version v4 \
  --out v2_validation/evidencias/taquari_v4_validacao.json
```

O gate V10 confere presença, faixa e coerência de `n_cenas_min`,
`valid_fraction`, `score_ci` e `confidence` com a regra publicada, além do
`confidence_counts` do `summary.json`.

### v4 — bandas relativas por percentil

A v4 substitui os cortes absolutos 0,66/0,40/0,20 por bandas relativas à
distribuição da própria versão (ticket #8):

- top 10% Urgente, próximos 25% Alta, próximos 40% Média e 25% Baixa;
- os cortes são os percentis p90/p65/p25 do escore, publicados em
  `methods.json` (`band_method`, `band_shares`, `band_cutoffs` e o bloco
  `bands`); os cortes absolutos antigos ficam em `band_cutoffs_absolute` /
  `bands.absolute` para comparação e reversão;
- cada trecho publica `band_method: "percentile"`; a legenda e o painel do
  portal rotulam a banda como **relativa**;
- um trecho em Alta/Urgente cujo `score_ci` tem o p05 abaixo do corte de
  Alta é rebaixado para Média com
  `band_reason="ci_crosses_alta_cutoff"` (o intervalo nunca promove);
- `summary.json` ganha `band_counts`/`band_method`; o `manifest.json` ganha
  `band_method`/`band_cutoffs`.

```bash
python backend/jobs/build_basin.py --basin taquari \
  --region "Lajeado, Rio Grande do Sul, Brasil" \
  --pilot-bbox -52.15 -29.62 -51.75 -29.28 \
  --river taquari \
  --reaches-from backend/data/basins/taquari/v3/reaches.geojson \
  --out backend/data/basins/taquari/v4

python backend/jobs/validate_basin.py --basin taquari --version v4 \
  --out v2_validation/evidencias/taquari_v4_validacao.json
```

O gate V11 confere método/fatias/cortes, preservação dos cortes absolutos,
distribuição percentílica, `band_reason` por trecho e reconciliação de
`summary`/`manifest`; banda vazia vira WARN.

### v4 — sensibilidade dos pesos

O ticket #9 mede o quanto o ranking depende dos pesos aprovados: 1000
sorteios Dirichlet com média nos pesos (`alpha_i = 50 * w_i`), semeados
com a seed do build. Para cada sorteio os escores são recalculados a partir
dos componentes já publicados — não refaz STAC nem composite.

- `top20_overlap_mean`: fração média do top-20 publicado que permanece no
  top-20 de cada cenário;
- `kendall_tau_mean`: tau-b de Kendall entre o ranking completo publicado e o
  de cada cenário;
- `rank_stability` por trecho: fração dos sorteios em que ele permanece no
  top-20; os trechos do top-20 com estabilidade < 0,90 são sinalizados em
  `rank_unstable`;
- veredito `top20_robust`: `robust` se overlap e tau médios >= 0,90,
  `moderate` se ambos >= 0,75, `fragile` caso contrário.

O `methods.json` publica o método e o resumo; o `validation.json` publica o
relatório completo (`sensitivity`) e o `reaches.geojson` publica
`rank_stability`/`rank_unstable`/`baseline_rank` por trecho. O gate V12
reconcilia os três e falha se o resumo ou qualquer `rank_stability` divergir.
Para atualizar só a sensibilidade de uma versão já publicada:

```bash
python backend/jobs/refresh_sensitivity.py --basin taquari --version v4
python backend/jobs/validate_basin.py --basin taquari --version v4 \
  --out backend/data/basins/taquari/v4/validation.json
```

O gate V12 exige o bloco `sensitivity` com 1000 sorteios/top-20, recomputa o
ranking a partir dos componentes publicados e falha se o resumo do
`methods.json` ou o `rank_stability`/`rank_unstable`/`baseline_rank` de
qualquer trecho divergirem (o refresh regrava o GeoJSON junto).

### v4 — publicação como `latest` e relatório de impacto

O ticket #11 fecha a v4: `frontend/public/data/basins/basins.json` passa a
`latest: v4` (sem `preview`), a validação final com o crosscheck 2026 é
publicada em `backend/data/basins/taquari/v4/validation.json` e no payload
estático, e o relatório v3→v4 fica em
`v2_validation/relatorio_v3_v4.md` (diff por trecho em
`v2_validation/evidencias/taquari_v3_v4_impacto.json`).

O `validation.json` separa `verdicts.consistency` (V1–V6 + V8–V12) de
`verdicts.crosscheck_v7`. No build v4 publicado o V7 tem 0 PASS / 1 WARN /
143 FAIL absolutos e Spearman 0.226; por isso o veredito global é FAIL, mas
a consistência fecha 0 FAIL. O relatório documenta ainda a distribuição de
confiança 140 low / 1 medium / 3 high e a necessidade de recalibrar o corte
de `valid_fraction` 0.60 (a pegada do buffer reduz a fração válida).

```bash
/tmp/orbee-jobs/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v4 \
  --out backend/data/basins/taquari/v4/validation.json
cp backend/data/basins/taquari/v4/validation.json \
  frontend/public/data/basins/taquari/v4/validation.json
```

## build_crosscheck.py

Segunda opinião independente: compõe o NDVI CBERS-4A/WPM 8 m (INPE STAC) e
compara com as stats S2 publicadas, trecho a trecho. O gate V7 do
`validate_basin.py` lê esse `crosscheck.json`.

```bash
# taquari v4: janela regen 2026 (a mesma do score), com resume
/tmp/orbee-jobs/bin/python backend/jobs/build_crosscheck.py \
  --basin taquari --version v4 --sleep 3 --retries 6 \
  --fig v2_validation/evidencias/taquari_v4_cbers_x_s2.png --publish
```

- **Janela do score**: a partir da v4, a janela vem de
  `manifest.windows.regen` (2026-06-01..2026-08-31); a v4 falha cedo se o
  manifest não a declarar. v1–v3 mantêm a janela legada 2025 (artefatos já
  publicados), mas o gate V7 avisa se o crosscheck não cobre a regen da versão.
- **Mesma pegada**: na v4 o CBERS é recortado pela máscara rasterizada do
  buffer de 200 m (antes era o quadrado do centroide); `cbers_n_pixels_buffer` e
  `cbers_mask_method` ficam no registro.
- **Checkpoint/resume**: cada trecho concluído é anexado a
  `.agents-local/crosscheck_<basin>_<version>_<ano>.jsonl` (`--checkpoint`
  muda o caminho, `--refresh` recomeça). O cabeçalho assina versão/janela/máscara:
  retomar com outra janela é recusado — 2025 nunca é misturado com 2026.
- **429/erros**: cada trecho tem backoff (até `--retries`, 15–120 s) e o job
  não morre no primeiro 429; uma falha persistente vira WARN rastreável no
  registro, não interrompe os 144.
- **Fallback WARN**: se não houver cenas CBERS na janela, o documento sai com
  `status: "WARN"`, `availability.available: false` e nota explícita; o V7
  publica WARN e **não** reutiliza 2025 em silêncio.
- **Resultado honesto**: PASS/WARN/FAIL absolutos por trecho (DN vs
  reflectância desloca o absoluto; o Spearman só mede a ordenação). O JSON final
  é escrito atomicamente; `--publish` copia para
  `frontend/public/data/basins/<basin>/<version>/crosscheck.json`.

## build_sr.py

SR 2,5 m (SEN2SRLite `NonReference_RGBN_x4`) nos top-N trechos por score:

```bash
pip install -r backend/jobs/requirements.txt
pip install torch sen2sr mlstac cubo   # extras SR (CPU basta)

python backend/jobs/build_sr.py --basin pardo --version v1 --top-n 12

# v4: a janela vem de manifest.windows.regen (2026); a v4 recusa 2025 silencioso
python backend/jobs/build_sr.py --basin taquari --version v4 --top-n 5
```

Pesos: baixados via `mlstac` de
`huggingface.co/tacofoundation/sen2sr` (licença CC0/MIT) para
`<JOBS_DATA_DIR>/models/` — **fora do repo**; SHA-256 registrado no
`sr_summary.json`. Saídas por trecho: `sr_rgbn.tif` + `ndvi_sr.tif` (COGs) e
`tiles/ndvi_sr/{z}/{x}/{y}.png` (zooms 13–17, paleta YlGn). Gates G1/G2
revalidados por trecho (`sr_status` PASS/FAILED + motivo). O
`sr_summary.json` registra a janela usada e sua origem (`manifest.windows.regen`,
`cli` ou `fallback_2025_legacy`).

A v4 publicada tem SR top-5 na janela 2026 (5/5 PASS), com os COGs/tiles apenas
no payload estático (`frontend/public/data/basins/taquari/v4/sr/`) para não
duplicar ~73 MB no backend; o `sr_summary.json` fica nos dois lados.

## build_field.py

Modo campo (ticket #18): lê o `reaches.geojson` publicado, consulta OSM
(Overpass) para acesso/localidades/áreas protegidas, amostra um DEM ~30 m
(Mapzen Terrarium/SRTM) para o declive e grava `field.json` **ao lado** do
GeoJSON. O artefato é aditivo e indexado por `id`; **não recalcula score,
banda, componentes, stats ou geometria** da v4. A v4 continua com os hashes
congelados em `docs/v5/03-congelamento-v4.md`.

```bash
# v4 publicada: consulta OSM+DEM, grava backend/data e espelha no frontend
/tmp/orbee-jobs/bin/python backend/jobs/build_field.py \
  --basin taquari --version v4 --publish

# sem DEM: entrega distância e deixa o declive pendente para o #24
python backend/jobs/build_field.py --basin taquari --version v4 --no-dem

# offline, com fixture OSM (sem rede)
python backend/jobs/build_field.py --basin taquari --version v4 \
  --osm-fixture /tmp/osm.json --no-dem --out /tmp/field.json
```

- **Acesso**: menor distância do trecho a `highway=track/unclassified/service/
  residential`, com ponto na via, ponto no trecho e caminhada reta; margem de
  busca de 3 km e limite de 20 km.
- **Lugar**: nó `place` nomeado mais próximo e município de referência.
- **Áreas protegidas**: `boundary=protected_area`/`leisure=nature_reserve` a
  até 2 km ou contendo o trecho.
- **Declive**: DEM z13 (~30 m), amostras a cada 25 m; mediana de |Δz|/Δd
  (classes plano &lt;3%, suave 3–8%, íngreme ≥8%). Sem DEM,
  `slope.status=unavailable` e `pending_ticket=24`.
- **Cache** (fora do repo): `/tmp/orbee-jobs/field/osm_<bacia>_<versão>.json`
  e `/tmp/orbee-jobs/field/dem/`; `--refresh` refaz o OSM.

O contrato e o método completo estão em `docs/v5/05-modo-campo.md`; os testes
ficam em `backend/tests/test_field_mode.py` e cobrem acesso, lugar, áreas
protegidas, declive, GPX/GeoJSON, o artefato publicado e os hashes da v4.

## convergence_harness.py

Harness da Fase 0 da v5 (ticket #16): métricas de convergência puras, sem
rede/raster, com blocos espaciais, seed e IC por bootstrap. Não altera score
nem artefatos v1–v4; a análise real da v4 é o ticket #17.

```bash
# fixture sintética (12 trechos, 3 blocos)
python backend/jobs/convergence_harness.py \
  --fixture backend/tests/fixtures/convergence/synthetic_v4.json \
  --out /tmp/convergencia_sintetica.json --draws 200

# testes do harness
cd backend && python -m pytest tests/test_convergence.py -q
```

Entrada: JSON com `reaches` (`id`, `band`, `score`, `centroid`/`geometry`) e
`references` (`binary.labels` ou `continuous.values`). Saída: matriz de
confusão, IoU, precisão de Urgente/Alta e rank (Spearman/tau-b/top-k), com
bootstrap por bloco. O padrão é bloco de 5 km e seed 42; `--block-size-m`,
`--seed`, `--draws`, `--top-k` e `--reference-lat` sobrescrevem. A metodologia
e as limitações estão em `docs/v5/04-harness-convergencia.md`.

## build_v5_geometry.py

Geometria v5 (ticket #20): lê ANA/BHO 1:250.000, OSM e Copernicus DEM
GLO-30, monta um piloto no baixo Taquari + afluentes, mede buffer variável
pela largura do leito, HAND e máscaras de água/urbano/estrada/infraestrutura,
e publica `reaches.geojson`, `summary.json`, `methods.json`, `manifest.json`,
`coverage.json` e `ablation.json` em
`backend/data/basins/<bacia>/v5-geometria/`. A v4 não é recalculada; a
v5-geometria é `preview` (`latest` continua `v4`).

```bash
# insumos pesados (fora do repo): BHO250, tiles DEM, OSM do piloto
/tmp/orbee-jobs/bin/python /tmp/orbee-jobs/geometry/prep.py

# build real do piloto (104 trechos amostrados; S2 por trecho/janela)
/tmp/orbee-jobs/bin/python backend/jobs/build_v5_geometry.py \
  --basin taquari --max-main 64 --max-trib 40 --workers 2 \
  --out backend/data/basins/taquari/v5-geometria

# contrato sintético (sem rede/geo; usa o mesmo schema e o V14)
python backend/jobs/build_v5_geometry.py --synthetic 12 --seed 7 --out /tmp/v5

# validação (V1–V14; V13 convergência + V14 geometria) e publicação estática
/tmp/orbee-jobs/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v5-geometria \
  --out backend/data/basins/taquari/v5-geometria/validation.json
cp backend/data/basins/taquari/v5-geometria/validation.json \
  frontend/public/data/basins/taquari/v5-geometria/validation.json
```

- **Buffer variável**: `largura/2 + faixa` do art. 4º, I; fallback fixo de
  200 m (método, não faixa legal) quando a largura não foi medida.
- **Largura OSM**: área do polígono d'água ÷ comprimento no trecho; recorte
  local para lago grande não inflar. Sem polígono, fallback.
- **HAND**: Copernicus GLO-30 30 m, distância euclidiana sem roteamento;
  limiar default 5 m e sensibilidade 2/5/10 m.
- **Máscaras**: água/urbano/estrada/infraestrutura OSM; MapBiomas opcional
  (`--mapbiomas`). As estatísticas passam a ser relativas ao buffer
  restaurável.
- **Janela sem pixel válido**: `ndvi_mean/min/max=null` +
  `valid_status=no_valid_pixels`, nunca NaN/zero silencioso; V2 aceita só com
  o status declarado e `coverage.json` lista a janela.
- **Cobertura**: `coverage.json` declara bacia ANA, rede, piloto, APP legal,
  máscaras, completude OSM, HAND e limitações; nada é extrapolado.
- **Ablação**: `ablation.json` compara, no mesmo trecho/janela, buffer 200 m
  (v4) vs buffer variável ∩ HAND ∩ máscaras (v5).
- **Gate V14**: valida o bloco `geometry` (método do buffer por trecho:
  `variable_width` ou `fixed_fallback`, agregado sem mistura oculta),
  `coverage.json`, `ablation.json` e as contagens por trecho; a v4 mantém
  V1–V12 e não recebe V14.

## build_v5_signal.py

Sinal v5 (ticket #22): lê os trechos publicados da v5-geometria e mede, na
mesma máscara restaurável, Sentinel-2 L2A (NDVI/NDMI/EVI/SAVI), Sentinel-1
RTC (VV/VH → RVI/razão/dB) e a série anual 2019–2026 na estação seca. O
gap-fill é S2 → Landsat C2 L2 (30 m reamostrado para 10 m) → interpolação
linear curta; interpolação não conta como cena. Publica
`reaches.geojson`, `summary.json`, `methods.json`, `manifest.json`,
`coverage.json`, `ablation.json` e `signal_series.json` em
`backend/data/basins/<bacia>/v5-sinal/`. A v4 e a v5-geometria não são
recalculadas; a v5-sinal é `preview` (`latest` continua `v4`).

```bash
# insumos pesados do #20 em cache; build real do piloto (78 trechos)
/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_signal.py \
  --basin taquari --workers 4 \
  --out backend/data/basins/taquari/v5-sinal

# contrato sintético (sem rede/geo; usa o mesmo schema e o V15)
python backend/jobs/build_v5_signal.py --synthetic 12 --seed 7 \
  --out /tmp/v5/taquari/v5-sinal

# validação (V1–V15) e publicação estática
/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v5-sinal \
  --out backend/data/basins/taquari/v5-sinal/validation.json
python -c "from backend.jobs.build_v5_signal import parse_args, _publish; \
from pathlib import Path; a=parse_args(['--basin','taquari','--publish']); \
_publish(a, Path('backend/data/basins/taquari/v5-sinal'))"
```

- **Índices**: NDVI/NDMI/EVI/SAVI em reflectância 0..1; S2 com SCL 4/5 por
  cena (não mediana de SCL); Landsat usa `qa_pixel`.
- **SAR**: RTC em potência linear; RVI e razão; sem normalização por ângulo
  (o STAC não publica incidência) — declarado no `methods.json`.
- **Série**: 2019–2026 jun–ago; Theil–Sen + OLS/r²; quebra de degrau
  descritiva, sem p-valor; série curta → `sufficient=false`.
- **Gap-fill**: S2 completo, Landsat no que faltar, interpolação só em lacuna
  interna de até 2 anos; `source` por ano e contagem separada.
- **Confiança**: `n_cenas` = cenas ópticas S2 + Landsat com pixel válido na
  máscara; a regra low/médium/high é a mesma da v4.
- **Escore**: pesos/componentes v4 preservados; o sinal muda observações,
  não a fórmula. A ablação pareada publica delta, rank e migração de
  confiança.
- **Gate V15**: valida bloco `signal`, `coverage.json`, `ablation.json` e
  `signal_v5` por trecho; V14 continua valendo pela geometria herdada.

## build_v5_connectivity.py

Conectividade de paisagem v5 (ticket #23): lê os trechos da v5-sinal e a
imagem pública MapBiomas, mede floresta em 1/5 km, distância ao fragmento
(mancha 8-conectada ≥ 1 ha) e grafo de manchas (vão ≤ 500 m), substitui o
componente `connectivity` e publica `reaches.geojson`, `summary.json`,
`methods.json`, `manifest.json`, `coverage.json`, `ablation.json` e
`connectivity_graph.json` em `backend/data/basins/<bacia>/v5-conectividade/`.
A v4 continua `latest`; a v5-conectividade é `preview` e o gate é o V16.

```bash
/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_connectivity.py \
  --basin taquari --publish
/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v5-conectividade \
  --out backend/data/basins/taquari/v5-conectividade/validation.json
```

## build_v5_portfolio.py

Custo/acesso e portfólio v5 (ticket #24): lê os trechos da v5-conectividade e
o `field.json` (OSM + DEM), calcula a distância à via de acesso e o declive,
substitui o componente `cost` por um proxy transparente em unidades relativas
de esforço e otimiza o portfólio top-20 sob o orçamento do top-20 individual.
Publica `reaches.geojson`, `summary.json`, `methods.json`, `manifest.json`,
`coverage.json`, `ablation.json` (conectividade herdada),
`portfolio_ablation.json`, `portfolio.json` e `field.json` em
`backend/data/basins/<bacia>/v5-portfolio/`. A v4 continua `latest`; o gate
é o V17.

```bash
# 1) acesso/declive do piloto (rede; cacheia Overpass/DEM fora do repo)
/tmp/atesto-v5-venv/bin/python backend/jobs/build_field.py \
  --basin taquari --version v5-portfolio --margin-m 3000
# 2) portfólio (lê <out>/field.json)
/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_portfolio.py \
  --basin taquari --publish
# 3) validação (V1–V17) e contrato sintético
/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v5-portfolio \
  --out backend/data/basins/taquari/v5-portfolio/validation.json
python backend/jobs/build_v5_portfolio.py --synthetic 24 --seed 7 \
  --out /tmp/v5/taquari/v5-portfolio
```

- **Acesso**: via OSM mais próxima (`track`, `unclassified`, `service`,
  `residential`) e declive do trecho/caminho no DEM ~30 m; OSM é ODbL 1.0.
- **Custo**: `restore_ha × (1 + 0,75·d/5 km) × (1 + 0,50·declive/30%)`,
  em unidades relativas; sem tabela real, sem moeda. Componente
  `cost = 1 - min(1, custo/p90)` (maior = mais barato).
- **Portfólio**: benefício = área + área×isolamento×proximidade de
  fragmento; bônus de 10% para trechos adjacentes no mesmo rio; orçamento =
  custo do top-20 individual; guloso + busca local, não ótimo global.
- **Gate V17**: valida custo transparente, fontes/licenças, cobertura,
  portfólio/orçamento, `access_v5`/`cost_v5`/`portfolio_v5`, ablação que troca
  só `cost`, rank estável e V14/V15/V16 herdados.
