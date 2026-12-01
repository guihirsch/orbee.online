# Relatório v5-geometria × v5-sinal — S1, NDMI, série e gap-fill

**Ticket:** #22 (Fase 3) · **Spec:** #15 · **Base:** `feat/metodologia-v5` · **Gerado de:** `backend/data/basins/taquari/v5-sinal/`.

A v5-sinal é uma versão **preview**: a v4 continua `latest` e a
v5-geometria continua publicada e intocada. O escore mantém os pesos
e componentes da v4; o sinal muda as **observações** (mais cenas S2,
Sentinel-1, Landsat e série longa), não a fórmula do índice.

## Resumo

- **78** trechos pontuados; escore médio **0.4085**; bandas {'Urgente': 8, 'Alta': 17, 'Média': 33, 'Baixa': 20}; confiança {'low': 4, 'medium': 1, 'high': 73}.
- Sinal: **390/390** janelas observadas; cobertura válida média **99.9%**; preenchimento Landsat médio **1.7%**.
- Série 2019–2026: **624** observações ópticas, **0** anos interpolados (0.0% da matriz trecho×ano) e **0** ausências não preenchidas.
- Sentinel-1 RTC: **78** trechos com VV/VH (100.0%); **578** cenas nas janelas e **1274** na série anual.
- Tendência suficiente em **78** trechos; quebra de degrau detectada em **52**.
- Correção do offset de baseline 04.00 na janela regen: NDVI corrigido − ponte v4 = **0.2378**.
- Ablação v5-geometria × v5-sinal: **78** pares; delta médio **-0.0327**; Spearman **0.912**, tau-b **0.781**, top-20 overlap **14**.
- Confiança menos saturada: low **31 → 4** (27 trechos saíram de low).
- Gate V15: **PASS** (19 checagens); V14: **PASS**. Consistência V1–V15: **0** FAIL / **8** WARN (V7 é o crosscheck CBERS e fica declarado à parte).

## Dados e recorte

| Dataset | Versão/fonte | Licença | Papel |
|---|---|---|---|
| Sentinel-2 L2A | Planetary Computer STAC, `sentinel-2-l2a`, bandas B02/B04/B08/B11 + SCL | ESA/Copernicus (dados abertos) | NDVI, NDMI, EVI, SAVI; top-5 cenas, nuvens <20% |
| Sentinel-1 RTC | Planetary Computer STAC, `sentinel-1-rtc`, VV/VH em potência linear | ESA/Copernicus (dados abertos) | SAR estrutural: RVI, razão VH/VV e dB; top-3 cenas |
| Landsat C2 L2 | Planetary Computer STAC, `landsat-c2-l2`, bandas blue/red/nir08/swir16 + `qa_pixel` | USGS/NASA (domínio público) | gap-fill óptico; 30 m reamostrado para 10 m |
| ANA/BHO, OSM, Copernicus GLO-30 | herdados da v5-geometria | dados abertos ANA / ODbL 1.0 © OSM / © DLR-Airbus | unidade restaurável, máscaras e HAND |
| MapBiomas | não usado nesta build | CC BY 4.0 | declarado como opcional na v5-geometria |

Recorte: piloto de **78** trechos do baixo Taquari + afluentes da v5-geometria. A bacia inteira não é extrapolada; a fração de cobertura é a do piloto declarado no `coverage.json`. Janelas: baseline 2023-06-01..2023-08-31; pre 2024-01-01..2024-03-31; pos 2024-06-01..2024-08-31; regen_2025 2025-06-01..2025-08-31; regen 2026-06-01..2026-08-31.

## Método

### Índices ópticos (interpretáveis)

- **NDVI** = `(NIR-RED)/(NIR+RED)`; **NDMI** = `(NIR-SWIR1)/(NIR+SWIR1)`; **EVI** = `2.5*(NIR-RED)/(NIR+6*RED-7.5*BLUE+1)`; **SAVI** = `((NIR-RED)/(NIR+RED+0.5))*1.5`.
- Reflectância S2 em 0..1 (DN/10000), SCL válido 4/5 por cena. Baseline de processamento ≥ 04.00 (2022+) tem +1000 DN de offset descontado antes de /10000 nas camadas de sinal e na série; o STAC do Planetary Computer não aplica esse offset nos assets S2. Sem a correção, a série 2019–2021 (sem offset) quebra artificialmente contra 2022+ (com offset). O **escore** usa a ponte v4: NDVI sem o offset + gap-fill Landsat, para preservar fórmula/limiares v4. Landsat C2 L2 já vem em reflectância de superfície (escala/offset do STAC), com `qa_pixel` mascarando nuvem/sombra/neve/preenchimento.
- Cada pixel usa todas as bandas de uma mesma fonte; não se mistura banda S2 com banda Landsat no mesmo índice.

### Sentinel-1 RTC

- VV/VH em potência linear; **RVI** = `4*VH/(VV+VH)` e razão `VH/VV`; dB = `10*log10`. VV ≤ 0, VH < 0 e NaN não entram.
- RTC é corrigido por terreno, mas o STAC não publica ângulo de incidência; a normalização por ângulo do prefactor **não** é aplicada nesta build. C-band satura em dossel muito denso: SAR é complemento ao óptico, não substituto.

### Série longa e gap-fill

- Série anual **2019–2026**, estação seca jun–ago (mesma estação da baseline); uma composição por ano.
- Ordem do preenchimento: **S2 → Landsat C2 L2 → interpolação linear** só em lacuna interna de até 2 anos. Interpolação **não** conta como cena nem como observação; fica marcada em `source`.
- Tendência: Theil–Sen (slope) + OLS (intercepto/r²); quebra de degrau descritiva por mediana, sem p-valor. Séries curtas ou constantes devolvem `sufficient=false`/`null`, sem reta inventada.

### Escore e confiança

- Pesos e componentes **v4 preservados** (`severity 0,35 / no_regen 0,25 / connectivity 0,20 / risk 0,15 / cost 0,05`). A v5-sinal não cria pesos novos; NDMI/EVI/SAVI/SAR entram como camadas e diagnóstico.
- **Duas calibrações declaradas**: o escore usa NDVI na escala v4 (S2 sem offset de baseline 04.00 + gap-fill Landsat em reflectância nativa, só onde falta S2); a série e as camadas de sinal usam reflectância corrigida. `signal_v5.calibration` declara a distinção; recalibrar o índice fica para a Fase 4.
- `n_cenas` passa a contar **cenas ópticas S2 + Landsat** com ao menos um pixel válido na máscara restaurável. A regra low/médium/high é a mesma da v4; a contagem mais completa reduz a saturação de low.
- `score_ci` continua sendo o bootstrap semeado dos pixels NDVI válidos (1000 reamostragens), agora incluindo os pixels preenchidos por Landsat.

## Cobertura

| Métrica | Valor |
|---|---|
| Trechos | 78 |
| Janelas observadas | 390/390 (100.0%) |
| Cobertura válida média | 99.9% |
| Preenchimento Landsat médio | 1.7% |
| Observações anuais | 624 |
| Anos interpolados | 0 (0.0%) |
| Ausências não preenchidas | 0 |
| Trechos com S1 | 78 (100.0%) |
| Tendência suficiente | 78 |
| Quebra detectada | 52 |

Por janela:

| Janela | n | S2 | Landsat | S1 | válida média | fill Landsat |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 78 | 390 | 119 | 0 | 99.8% | 0.0% |
| pre | 78 | 390 | 144 | 0 | 99.8% | 2.5% |
| pos | 78 | 266 | 152 | 110 | 99.9% | 2.2% |
| regen_2025 | 78 | 382 | 140 | 234 | 99.8% | 1.2% |
| regen | 78 | 331 | 147 | 234 | 100.0% | 2.4% |

## Ablação v5-geometria × v5-sinal

Mesmos trechos e mesmas janelas de escore. O escore usa a ponte v4
(NDVI sem offset de baseline + gap-fill Landsat); a diferença é a
observação de sinal: mais cenas S2, Landsat e a série longa. O delta
mede sensibilidade, não ganho de acurácia. A correção radiométrica
do offset 04.00 fica nas camadas de sinal e na série, não no escore.

| Métrica | Valor |
|---|---|
| Pares | 78 |
| Escore médio v5-geometria | 0.4412 |
| Escore médio v5-sinal | 0.4085 |
| Delta médio | -0.0327 |
| Delta mediano | -0.0013 |
| v5-sinal maior / menor / igual | 38 / 40 / 0 |
| Spearman | 0.912 |
| Kendall tau-b | 0.781 |
| Top-20 overlap | 14 |
| Low v5-geometria → v5-sinal | 31 → 4 |

Migração de confiança:

| Transição | n |
|---|---:|
| high->high | 40 |
| high->low | 2 |
| high->medium | 1 |
| low->high | 29 |
| low->low | 2 |
| medium->high | 4 |

Componentes (delta médio): `connectivity` -0.0250, `cost` +0.0380, `no_regen` -0.1047, `risk` +0.0789, `severity` -0.0437.

## Gate V15

O V15 valida o bloco `signal` (índices, S1 VV/VH, série 2019–2026,
gap-fill), o `coverage.json` do sinal, a ablação (escore, rank
estável e confiança menos saturada) e `signal_v5` por trecho.

| Status | Checagem |
|---|---|
| PASS | método de sinal publicado em manifest/methods |
| PASS | índices ópticos declarados: ['ndvi', 'ndmi', 'evi', 'savi'] |
| PASS | SAR declarado: Sentinel-1 RTC VV/VH |
| PASS | série declarada: 2019–2026, jun–ago |
| PASS | gap-fill declarado: S2 → Landsat → interpolação (máx. 2 anos) |
| PASS | escore v4 preservado (NDVI na calibração v4; sinal muda observações, não pesos) |
| PASS | cobertura do sinal reconciliada em 78 trechos |
| PASS | janelas esperadas = 78×5 |
| PASS | S1 em 78 trechos; 624 observações anuais |
| PASS | cobertura por janela reconcilia o manifest |
| PASS | janelas sem pixel válido declaradas (0) |
| PASS | ablação pareada v5-geometria×v5-sinal: 78 pares, delta médio -0.0327 |
| PASS | rank da ablação: Spearman 0.91181, tau 0.780886, top-20 overlap 14 |
| PASS | rank estável: Spearman 0.91181 ≥ 0.8, overlap 14 ≥ 10 |
| PASS | confiança da ablação reconcilia os pares |
| PASS | confiança menos saturada: low 31 → 4 |
| PASS | componentes do escore presentes na ablação |
| PASS | confiança publicada reconciliada: {'high': 73, 'low': 4, 'medium': 1} |
| PASS | signal_v5 coerente em 78/78 trechos (série, gap-fill, janelas, SAR) |

## v4 e v5-geometria intocadas

A v4 continua com **144** trechos, bandas `{'Urgente': 15, 'Alta': 26, 'Média': 67, 'Baixa': 36}` e confiança `{'low': 140, 'medium': 1, 'high': 3}`; consistência V1–V12 **0** FAIL / **264** WARN. A v5-geometria continua com **78** trechos e `preview: true`; nenhum artefato dela foi reescrito. O
`basins.json` mantém `latest: v4` e lista as duas previews.

## Limitações

- piloto de pontuação no baixo Taquari + afluentes; a bacia inteira entra na cobertura da rede ANA, não no HAND/score por trecho
- ANA/BHO é unifilar e não traz largura; a largura medida no OSM cobre só trechos com polígono d'água
- HAND euclidiano (sem roteamento de fluxo), DEM GLO-30 (DSM) inclui dossel/edificações; limiar publicado e sensibilidade 2/5/10 m
- máscaras OSM/ANA; MapBiomas não entrou nesta build (COG público indisponível sem credencial), declarado no manifest
- sem verdade de campo: cobertura e ablação não são acurácia
- janelas sem pixel válido (ex.: pos de reach_ec0fa7ec87) publicam NDVI null + valid_status=no_valid_pixels; o escore trata a ausência como sem sinal e a confiança cai para low
- piloto de 78 trechos do baixo Taquari + afluentes; não extrapolar para a bacia inteira
- Landsat C2 L2 (30 m) reamostrado para a grade de 10 m; não é uma segunda cena de 10 m e carrega incerteza de mistura de pixel
- interpolação linear só em lacunas internas curtas; não é observação e não entra na contagem de cenas
- Sentinel-1 RTC não publica ângulo de incidência no STAC; a normalização por ângulo do prefactor não é aplicada nesta build
- sem verdade de campo: cobertura, tendência e ablação não são acurácia

## Reprodutibilidade

```bash
# insumos pesados do #20 em cache (~/.cache/orbee-jobs/geometry e
# /tmp/orbee-jobs/geometry); depois:
/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_signal.py \
  --basin taquari --workers 4 \
  --out backend/data/basins/taquari/v5-sinal
/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v5-sinal \
  --out backend/data/basins/taquari/v5-sinal/validation.json
/tmp/atesto-v5-venv/bin/python v2_validation/relatorio_v4_v5_sinal.py
```

Contrato sintético (sem rede/geo):

```bash
python backend/jobs/build_v5_signal.py --synthetic 12 --seed 7 \
  --out /tmp/v5sinal/taquari/v5-sinal
python backend/jobs/validate_basin.py --basin taquari \
  --version v5-sinal --data-root /tmp/v5sinal \
  --out /tmp/v5sinal/taquari/v5-sinal/validation.json
```

## Arquivos

- `backend/app/services/v5_signal.py` — índices, gap-fill, série,
  tendência/quebra, ablação e cobertura do sinal.
- `backend/jobs/build_v5_signal.py` — build real/sintético.
- `backend/jobs/validate_basin.py` — gate V15.
- `backend/tests/test_v5_signal.py` e
  `backend/tests/test_build_v5_signal_contract.py`.
- `docs/v5/06-sinal-v5.md` — método e limitações.
- `frontend/public/data/basins/taquari/v5-sinal/` — preview.
