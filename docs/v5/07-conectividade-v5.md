# Conectividade v5 — paisagem, fragmento e grafo de manchas

**Ticket:** #23 (Fase 4) · **Spec:** #15 · **Base:** `feat/metodologia-v5`
(`c536830e`) · **Fonte:** v5-sinal · **Código:**
`backend/jobs/build_v5_connectivity.py` · **Serviço:**
`backend/app/services/v5_connectivity.py` · **Testes:**
`backend/tests/test_v5_connectivity.py` e
`backend/tests/test_build_v5_connectivity_contract.py` · **Gate:** V16.

A v5-conectividade é uma **preview**: a v4 continua `latest`; v1–v3,
v5-geometria e v5-sinal seguem publicadas e intocadas. O escore mantém os
pesos e os outros quatro componentes da v4; só o componente `connectivity`
muda — sai o vizinho-de-rio, entra a conectividade de paisagem MapBiomas.

## O que o build publica

`backend/data/basins/<bacia>/v5-conectividade/`:

| Arquivo | Conteúdo |
|---|---|
| `reaches.geojson` | trechos com score/banda/confiança recalculados, `components.connectivity` da paisagem, `connectivity_v5` (floresta, distância, grafo, normalização), `geometry_v5`, `signal_v5` herdados |
| `summary.json` | contagens de banda/confiança, resumo da conectividade e da ablação |
| `methods.json` | texto v4 + método da v5-conectividade + bloco `connectivity` (fontes, normalização, score, ablação, limitações) |
| `manifest.json` | proveniência, `preview: true`, `source_version: v5-sinal`, `connectivity`, `connectivity_coverage`, `ablation` e `signal_ablation` (herdada) |
| `coverage.json` | cobertura da geometria/sinal herdadas + bloco `connectivity` por trecho |
| `ablation.json` | ablação pareada v5-sinal × v5-conectividade: escore, componente, bandas, rank, top-20 e confiança |
| `connectivity_graph.json` | resumo global do grafo de manchas (nós, arestas, componentes e maiores componentes) |

O `frontend/public/data/basins/<bacia>/v5-conectividade/` recebe os mesmos
JSONs e o `basins.json` lista as três previews:

```json
[{"basin":"taquari",
  "versions":["v1","v2","v3","v4","v5-geometria","v5-sinal","v5-conectividade"],
  "latest":"v4","preview":"v5-conectividade",
  "previews":["v5-geometria","v5-sinal","v5-conectividade"]}]
```

A API v2 exclui todas as previews do `latest`; o seletor abre na v4. O
`ReachPanel` mostra o bloco “Conectividade da paisagem” quando
`properties.connectivity_v5` existe.

## Dados e recorte

| Dataset | Versão/fonte | Licença | Papel |
|---|---|---|---|
| MapBiomas | Coleção 11, ano 2025, legenda `coverage-bypu14`, imagem pública renderizada | CC BY 4.0 | floresta, fragmentos e grafo de manchas |
| v5-sinal | artefato publicado no #22 | — | trechos, geometria, sinal, escore e confiança de referência |

**Recorte.** Os 78 trechos pontuados da v5-sinal (baixo Taquari + afluentes),
com a mesma máscara restaurável. A bacia inteira não é extrapolada. A imagem
MapBiomas cobre o piloto + 6 km de margem, para que os raios de 5 km não
sejam cortados.

**Resolução efetiva.** A API pública do MapBiomas devolve uma imagem
renderizada; nesta build ela veio em 2778×2800 px, ~34,2 m (lon) × 39,1 m
(lat), com 36,3% de floresta no recorte. **Não é o COG de 30 m** e não
substitui a leitura oficial por classe. A resolução e o tamanho da imagem
vão no `coverage.json`/`manifest.json`.

## Método

### Floresta e fragmentos

- **Floresta**: pixels cuja cor pertence às classes florestais da legenda
  MapBiomas (mesmo mapeamento de cores do #17: `#1F8D49`, `#007785`,
  `#7DC975`, `#228C70`, `#04381D`, `#02D659`). Cores fora da legenda são
  contadas como `unknown_color_pixels`; nesta build foram 0.
- **Fragmento**: mancha florestal **8-conectada** com área ≥ **1 ha**. Pixels
  isolados e corredores muito estreitos não são fonte de semente e ficam
  fora do grafo. O limiar é declarado, não é uma verdade ecológica.
- **% de floresta em 1 km e 5 km**: fração de pixels florestais dentro de um
  buffer circular de 1 km e 5 km ao redor da linha do trecho (não do
  centroide). A distância é medida na grade da imagem, com tamanho de pixel
  em metros na latitude média do piloto.

### Distância e grafo

- **Distância ao fragmento mais próximo**: mínimo, em metros, entre os
  pixels do trecho e os pixels de um fragmento (≥ 1 ha) dentro de 5 km.
  Quando não há fragmento no raio, publica `distance_to_fragment_m: null` e
  `distance_status: beyond_search_radius`; a normalização usa 0 (pior caso),
  sem inventar distância.
- **Grafo**: nós = fragmentos dentro de 5 km; aresta quando o vão mínimo
  entre duas manchas é ≤ **500 m**. O vão é estimado na fronteira de Voronoi
  da distância ao fragmento (`d(p)+d(q)+passo`), com erro ≤ 1 pixel; não é
  uma distância geodésica exata entre polígonos.
- **Métricas por trecho**: `n_fragments_1km`, `n_fragments_5km`,
  `n_edges_5km`, `n_components_5km`, `mean_degree_5km`,
  `largest_component_share` (fração da área de floresta na maior componente
  conectada), área do fragmento mais próximo e do maior fragmento.
- **Resumo global** em `connectivity_graph.json`: 10 624 fragmentos,
  371 479 ha de floresta, 18 751 arestas ≤ 500 m, 310 componentes e 98,47%
  da área na maior componente (9 668 fragmentos, 365 785 ha). Há 186
  fragmentos isolados (grau 0) e grau médio 3,53.

### Normalização do componente

O componente mantém a semântica da v4: **0 = conectado, 1 = isolado**.

```
landscape = 0.40 * min(1, floresta_1km / 0.50)
          + 0.30 * min(1, floresta_5km / 0.60)
          + 0.20 * (1 - min(1, distancia_fragmento_m / 500))
          + 0.10 * largest_component_share

connectivity = 1 - landscape
```

As referências (**50%** de floresta em 1 km, **60%** em 5 km, **500 m** e a
maior componente 0..1) são heurísticas declaradas para dar escala ao
componente; não são limiares legais, ecológicos ou validados em campo. A
fórmula e os pesos da normalização somam 1 e são publicados em
`methods.json`/`manifest.json`. O valor final é arredondado a 4 casas e o
`components.connectivity` é exatamente esse valor.

### Escore, bandas e confiança

- Pesos v4 preservados: `severity 0,35`, `no_regen 0,25`,
  `connectivity 0,20`, `risk 0,15`, `cost 0,05`.
- Só `connectivity` muda; `severity`, `no_regen`, `risk`, `cost` e a fórmula
  de banda percentílica continuam iguais. As bandas são recalculadas nos
  cortes da própria versão (top 10/25/40/25).
- **CI**: o `score_ci` da v5-sinal é herdado e **deslocado** pelo delta
  determinístico do componente (`0,20 × (connectivity_novo − antigo)`). A
  largura é preservada; a conectividade de paisagem não tem incerteza de
  pixel no bootstrap. Essa escolha está declarada em
  `connectivity.score.ci` e é uma limitação: a incerteza da conectividade
  não é propagada.
- A confiança não mudou nesta build (4 low, 1 medium, 73 high) porque a
  largura do CI e as janelas de cenas são as mesmas.

## Resultados desta build

Build real do piloto (78 trechos; MapBiomas 2025 em cache):

| Métrica | Valor |
|---|---|
| Trechos pontuados | 78 |
| Bandas | Urgente 8 · Alta 17 · Média 33 · Baixa 20 |
| Confiança | low 4 · medium 1 · high 73 |
| Escore médio v5-sinal | 0,4085 |
| Escore médio v5-conectividade | 0,3579 |
| Floresta média em 1 km | 27,1% |
| Floresta média em 5 km | 32,4% |
| Distância média ao fragmento | 129,0 m |
| Trechos com fragmento em 5 km | 78/78 |
| Manchas em 5 km (média) | 98,0 |
| Componentes em 5 km (média) | 5,87 |
| Maior componente (média da fração de área) | 84,6% |
| Componente connectivity médio (v5-sinal → v5-conectividade) | 0,6648 → 0,4119 |
| V16 | PASS |

### Ablação vizinho-de-rio × paisagem

Mesmos trechos, mesmas janelas de escore, mesmos pesos; a única diferença é
o componente `connectivity`.

| Métrica | Valor |
|---|---|
| Pares | 78 |
| Delta médio de escore | **−0,0506** |
| Delta mediano / mín / máx | −0,0336 / −0,1918 / +0,0448 |
| Trechos com escore maior / menor / igual | 18 / 60 / 0 |
| Spearman / Kendall tau-b | **0,9559 / 0,8215** |
| Top-20 overlap | **19/20** |
| Migração de banda | 66 iguais · 6 melhoraram · 6 pioraram |
| Componente connectivity: média v5-sinal → v5-conectividade | 0,6648 → 0,4119 |
| Componente connectivity: delta médio | **−0,2529** |
| Componente connectivity: Spearman (antigo × novo) | 0,0874 |
| Confiança low | 4 → 4 (nenhuma mudança) |

O rank final é estável (Spearman 0,956; top-20 19/20), apesar de o
componente antigo e o novo serem fracamente correlacionados (Spearman
0,087): a troca muda o valor absoluto de `connectivity` (o vizinho-de-rio
marcava quase todos os trechos como isolados), mas a posição relativa é
preservada porque os outros quatro componentes carregam 80% do peso. O delta
mede **sensibilidade**, não acurácia.

## Gate V16

O V16 só se aplica a manifests com bloco `connectivity` (v5-conectividade).
Ele exige:

- método `mapbiomas_landscape_patch_graph` em `manifest` e `methods`;
- fonte MapBiomas Coleção 11/2025, legenda e cores florestais, licença
  CC BY 4.0, imagem e resolução efetiva positivas;
- raios `[1000, 5000]`, fragmento mínimo > 0 e 8-conectividade, aresta
  ≤ 500 m;
- normalização com pesos `forest_1km/forest_5km/distance/graph` somando 1 e
  referências positivas;
- pesos v4 preservados e fórmula `v4_weights_connectivity_replaced`;
- `coverage.connectivity` reconciliado (trechos, com/sem fragmento,
  frações em [0,1], imagem/resolução);
- `ablation.json` com método pareado, pares, delta de escore e do
  componente, rank em [-1,1], top-k coerente, confiança reconciliada e
  **rank estável** (Spearman ≥ 0,8 e top-20 overlap ≥ 10, quando houver 20);
- `connectivity_v5` coerente por trecho: componente = normalização
  recalculada = `components.connectivity` = `connectivity_component`;
  floresta em [0,1], distância nula ou ≥ 0, contagens do grafo coerentes e
  `source` 11/2025;
- escore = soma dos componentes com os pesos v4.

Os testes de contrato corrompem fração de floresta, componente, rank,
cobertura e distância para garantir que o V16 pega regressão. O V15 continua
validando a coerência do sinal herdado, mas não reexecuta a ablação de sinal
na v5-conectividade (ela fica em `signal_ablation` no manifest e no
`validation.json` da v5-sinal); a ablação de conectividade é do V16.

## Como rodar

Insumo MapBiomas em cache (`/tmp/orbee-jobs/connectivity`):

```bash
# build real (lê a v5-sinal publicada; baixa/cacheia o PNG MapBiomas)
/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_connectivity.py \
  --basin taquari --publish

# validação V1–V16
/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v5-conectividade \
  --out backend/data/basins/taquari/v5-conectividade/validation.json

# relatório
/tmp/atesto-v5-venv/bin/python v2_validation/relatorio_v4_v5_conectividade.py
```

Modo sintético (sem rede/geo; mesmo contrato e V16):

```bash
python backend/jobs/build_v5_connectivity.py --synthetic 12 --seed 7 \
  --out /tmp/v5conectividade/taquari/v5-conectividade
python backend/jobs/validate_basin.py --basin taquari \
  --version v5-conectividade --data-root /tmp/v5conectividade \
  --out /tmp/v5conectividade/taquari/v5-conectividade/validation.json
```

Sem rede, use `--offline` com o PNG já em cache ou
`--mapbiomas-png <arquivo> --mapbiomas-bounds MINX MINY MAXX MAXY`. Se o
MapBiomas não estiver acessível e não houver cache, o build falha com
mensagem explícita; **não inventa números**.

Testes:

```bash
cd backend
python -m pytest tests/test_v5_connectivity.py \
  tests/test_build_v5_connectivity_contract.py -q
python -m pytest tests -q
```

## Limitações

- **Sem campo**: conectividade de paisagem é contexto e hipótese; a
  alegação máxima é validade convergente, robustez e reprodutibilidade.
- **Piloto**: 78 trechos do baixo Taquari + afluentes; não extrapolar para a
  bacia.
- **MapBiomas renderizado**: a imagem pública não é o COG de 30 m; a
  resolução efetiva (~34×39 m) e a classe anual 2025 são declaradas. Uma
  mudança anual de uso não é medida aqui.
- **Fragmento ≥ 1 ha e aresta ≤ 500 m**: limiares heurísticos; mudam o
  grafo e o componente. A normalização também é heurística e precisa de
  calibração/validação de campo antes de virar diagnóstico.
- **Grafo raster**: vão estimado na fronteira de Voronoi, erro ≤ 1 pixel;
  não é distância geodésica exata.
- **CI**: herdado da v5-sinal e deslocado; a incerteza da conectividade não
  é propagada. A Fase 4 (portfólio/incerteza) deve tratar isso.
- **Não substitui** a validação convergente da v4 (#17) nem o sinal (#22):
  a v5-conectividade só troca um componente do índice.

## Testes e evidências

- `backend/tests/test_v5_connectivity.py`: fragmentos 8-conectados, área
  mínima, arestas, frações 1/5 km, distância, grafo, normalização, ablação,
  cobertura, metadados e override do componente.
- `backend/tests/test_build_v5_connectivity_contract.py`: build sintético,
  sete artefatos, `connectivity_v5`, grafo global, cobertura, ablação, V16
  passando e falhando em fração/componente/rank/cobertura/distância, v4/
  v5-geometria/v5-sinal intocadas e API com três previews.
- Relatório: [`v2_validation/relatorio_v4_v5_conectividade.md`](../../v2_validation/relatorio_v4_v5_conectividade.md)
  e evidências em `v2_validation/evidencias/taquari_v5_conectividade_*.json`.
