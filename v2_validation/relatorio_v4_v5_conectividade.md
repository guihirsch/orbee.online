# Relatório v5-sinal × v5-conectividade — paisagem, fragmento e grafo

**Ticket:** #23 (Fase 4) · **Spec:** #15 · **Base:** `feat/metodologia-v5` · **Gerado de:** `backend/data/basins/taquari/v5-conectividade/`.

A v5-conectividade é uma versão **preview**: a v4 continua `latest` e
v1–v3, v5-geometria e v5-sinal seguem publicadas e intocadas. O
escore mantém os pesos e os outros quatro componentes da v4; só o
componente `connectivity` muda — sai o vizinho-de-rio, entra a
conectividade de paisagem MapBiomas.

## Resumo

- **78** trechos pontuados; escore médio **0.3579** (v5-sinal **0.4085**); bandas {'Urgente': 8, 'Alta': 17, 'Média': 33, 'Baixa': 20}; confiança {'low': 4, 'medium': 1, 'high': 73}.
- Floresta média em 1 km **27.1%** e em 5 km **32.4%**; distância média ao fragmento **129.0 m**.
- **78/78** trechos com fragmento (>= 1 ha) em 5 km; média de **98.0** manchas e **5.9** componentes por trecho.
- Grafo global: **10624** manchas, **371 479 ha** de floresta, **18751** arestas <= 500 m e **310** componentes; **98.5%** da área na maior componente (9668 manchas).
- Ablação v5-sinal × v5-conectividade: **78** pares; delta médio **-0.0506**; Spearman **0.956**, tau-b **0.822**, top-20 overlap **19**.
- Componente `connectivity`: média **0.6648 → 0.4119**; delta médio **-0.2529**; Spearman antigo×novo **0.087**.
- Gate V16: **PASS** (15 checagens); V15: **PASS** (sinal herdado); V14: **PASS**. Consistência V1–V16: **0** FAIL / **8** WARN (V7 é o crosscheck CBERS e fica declarado à parte).

## Dados e recorte

| Dataset | Versão/fonte | Licença | Papel |
|---|---|---|---|
| MapBiomas | Coleção 11, 2025, legenda `coverage-bypu14`, imagem pública renderizada | CC BY 4.0 | floresta, fragmentos e grafo |
| v5-sinal | artefato publicado no #22 | — | trechos, geometria, sinal, escore e confiança de referência |

Recorte: piloto de **78** trechos do baixo Taquari + afluentes, com a mesma máscara restaurável da v5-sinal.
A bacia inteira não é extrapolada. A imagem MapBiomas cobre o piloto
com 6 km de margem para não cortar os raios de 5 km.

Resolução efetiva da imagem: **[2800, 2778]** px, **~34.17 m (lon) × 39.07 m (lat)**; floresta no recorte **36.3%**. Não é o COG de 30 m.

## Método

### Floresta e fragmentos

- **Floresta**: classes florestais da legenda MapBiomas (mesmo
  mapeamento de cores do #17). Cores fora da legenda são contadas
  como `unknown_color_pixels`; nesta build foram 0.
- **Fragmento**: mancha florestal 8-conectada com área >= 1 ha;
  pixels isolados e corredores muito estreitos não entram.
- **% de floresta em 1/5 km**: fração de pixels florestais dentro de
  um buffer circular de 1 km e 5 km ao redor da linha do trecho.

### Distância e grafo

- **Distância ao fragmento**: mínimo, em metros, entre os pixels do
  trecho e os pixels de um fragmento (>= 1 ha) dentro de 5 km. Sem
  fragmento no raio, `distance_to_fragment_m` fica `null` e o
  componente usa o pior caso; nada é inventado.
- **Grafo**: nós = fragmentos em 5 km; aresta quando o vão mínimo
  entre manchas é <= 500 m. O vão é estimado na fronteira de Voronoi
  da distância ao fragmento (erro <= 1 pixel), não é distância
  geodésica exata entre polígonos.
- Métricas por trecho: `n_fragments_1km/5km`, `n_edges_5km`,
  `n_components_5km`, `mean_degree_5km`, `largest_component_share`,
  área do fragmento mais próximo e do maior fragmento.

### Normalização do componente

O componente mantém a semântica v4: **0 = conectado, 1 = isolado**.

```
landscape = 0.40 * min(1, floresta_1km / 0.50)
          + 0.30 * min(1, floresta_5km / 0.60)
          + 0.20 * (1 - min(1, distancia_fragmento_m / 500))
          + 0.10 * largest_component_share

connectivity = 1 - landscape
```

As referências (50% em 1 km, 60% em 5 km, 500 m e a maior componente
0..1) são heurísticas declaradas para dar escala; não são limiares
legais, ecológicos ou validados em campo. A normalização soma 1 e é
publicada em `methods.json`/`manifest.json`.

### Escore, bandas e confiança

- Pesos v4 preservados: `severity 0,35 / no_regen 0,25 /
  connectivity 0,20 / risk 0,15 / cost 0,05`.
- Só `connectivity` muda; `severity`, `no_regen`, `risk`, `cost` e a
  fórmula de banda percentílica continuam iguais.
- O `score_ci` da v5-sinal é herdado e **deslocado** pelo delta
  determinístico do componente (`0,20 × (novo − antigo)`). A largura
  é preservada; a conectividade não tem incerteza de pixel no
  bootstrap. Essa limitação está declarada no `methods.json`.

## Cobertura

| Métrica | Valor |
|---|---|
| Trechos | 78 |
| Floresta média em 1 km | 27.1% |
| Floresta média em 5 km | 32.4% |
| Distância média ao fragmento | 129.0 m |
| Trechos com fragmento em 5 km | 78 (100.0%) |
| Manchas em 5 km (média) | 98.0 |
| Componentes em 5 km (média) | 5.9 |
| Maior componente (média da fração) | 84.6% |
| Componente connectivity médio | 0.4119 |

Distribuição (p10 / mediana / p90):

| Métrica | p10 | mediana | p90 |
|---|---:|---:|---:|
| Floresta 1 km | 6.3% | 20.4% | 62.3% |
| Floresta 5 km | 11.4% | 25.6% | 60.8% |
| Distância (m) | 0 | 78 | 338 |

## Ablação vizinho-de-rio × paisagem

Mesmos trechos, mesmas janelas e mesmos pesos; a única diferença é o
componente `connectivity`. O delta mede sensibilidade, não acurácia.

| Métrica | Valor |
|---|---|
| Pares | 78 |
| Escore médio v5-sinal | 0.4085 |
| Escore médio v5-conectividade | 0.3579 |
| Delta médio | -0.0506 |
| Delta mediano | -0.0336 |
| Delta mínimo / máximo | -0.1918 / 0.0448 |
| v5-conectividade maior / menor / igual | 18 / 60 / 0 |
| Spearman | 0.956 |
| Kendall tau-b | 0.822 |
| Top-20 overlap | 19 |
| Componente antigo → novo | 0.6648 → 0.4119 |
| Componente: delta médio | -0.2529 |
| Componente: Spearman antigo×novo | 0.087 |
| Low v5-sinal → v5-conectividade | 4 → 4 |

Migração de banda:

| Transição | n |
|---|---:|
| Alta->Alta | 13 |
| Alta->Média | 1 |
| Alta->Urgente | 3 |
| Baixa->Baixa | 18 |
| Baixa->Média | 2 |
| Média->Alta | 1 |
| Média->Baixa | 2 |
| Média->Média | 30 |
| Urgente->Alta | 3 |
| Urgente->Urgente | 5 |

Componentes (delta médio): `connectivity` -0.2529, `cost` +0.0000, `no_regen` +0.0000, `risk` +0.0000, `severity` +0.0000.

## Gate V16

O V16 valida o bloco `connectivity` (método, MapBiomas, raios,
fragmento, grafo, normalização e pesos v4), a cobertura, a ablação
pareada (escore, componente, rank estável, top-20) e
`connectivity_v5` por trecho.

| Status | Checagem |
|---|---|
| PASS | método de conectividade publicado em manifest/methods |
| PASS | MapBiomas declarado: Coleção 11, 2025, 2778×2800 px, ~34.2×39.1 m, CC BY 4.0 |
| PASS | raios 1/5 km; fragmento >= 1.0 ha; aresta <= 500.0 m |
| PASS | normalização declarada e soma 1 (connectivity = 1 - (0.40*min(1,f1/0.50) + 0.30*min(1,f5/0.60) + 0.20*(1-min(1,d/500)) + 0.10*graph)) |
| PASS | pesos v4 preservados; só o componente connectivity é substituído |
| PASS | cobertura de conectividade reconciliada em 78 trechos |
| PASS | trechos com/sem fragmento em 5 km reconciliam a cobertura |
| PASS | ablação v5-sinal×v5-conectividade: 78 pares, delta médio -0.0506 |
| PASS | componente connectivity medido: delta médio -0.2529, Spearman 0.087394 |
| PASS | rank da ablação: Spearman 0.955892, tau 0.821512, top-20 overlap 19 |
| PASS | rank estável: Spearman 0.955892 ≥ 0.8, overlap 19 ≥ 10 |
| PASS | confiança da ablação reconcilia os pares |
| PASS | componentes do escore presentes na ablação |
| PASS | connectivity_v5 coerente em 78/78 trechos (componente, floresta, distância, grafo) |
| PASS | escore = soma dos componentes com pesos v4 |

## v4 / v5-geometria / v5-sinal intocadas

A v4 continua com **144** trechos, bandas `{'Urgente': 15, 'Alta': 26, 'Média': 67, 'Baixa': 36}` e confiança `{'low': 140, 'medium': 1, 'high': 3}`; consistência V1–V12 **0** FAIL / **264** WARN. A v5-geometria continua com **78** trechos e a v5-sinal com **78** trechos; ambas seguem `preview: true` e não foram reescritas. O `basins.json` mantém
`latest: v4` e lista as três previews.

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
- imagem pública do MapBiomas renderizada em PNG; a resolução efetiva é publicada e não é o COG de 30 m
- classe anual 2025, não a série completa; mudança de uso entre anos não é medida nesta camada
- fragmento = mancha 8-conectada >= 1 ha; pixels isolados e corredores estreitos podem ficar de fora
- grafo estimado na fronteira de Voronoi da distância ao fragmento; erro <= 1 pixel, não é distância geodésica exata
- sem campo: conectividade de paisagem é contexto e hipótese, não acurácia

## Reprodutibilidade

```bash
# lê a v5-sinal publicada; baixa/cacheia a imagem MapBiomas
/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_connectivity.py \
  --basin taquari --publish
/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v5-conectividade \
  --out backend/data/basins/taquari/v5-conectividade/validation.json
/tmp/atesto-v5-venv/bin/python v2_validation/relatorio_v4_v5_conectividade.py
```

Contrato sintético (sem rede/geo):

```bash
python backend/jobs/build_v5_connectivity.py --synthetic 12 --seed 7 \
  --out /tmp/v5conectividade/taquari/v5-conectividade
python backend/jobs/validate_basin.py --basin taquari \
  --version v5-conectividade --data-root /tmp/v5conectividade \
  --out /tmp/v5conectividade/taquari/v5-conectividade/validation.json
```

## Arquivos

- `backend/app/services/v5_connectivity.py` — fragmentos, grafo,
  distância, normalização, ablação, cobertura e metadados.
- `backend/jobs/build_v5_connectivity.py` — build real/sintético.
- `backend/jobs/validate_basin.py` — gate V16.
- `backend/tests/test_v5_connectivity.py` e
  `backend/tests/test_build_v5_connectivity_contract.py`.
- `docs/v5/07-conectividade-v5.md` — método e limitações.
- `frontend/public/data/basins/taquari/v5-conectividade/` — preview.
