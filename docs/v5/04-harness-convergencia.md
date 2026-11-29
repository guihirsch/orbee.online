# Harness de convergência — métricas, blocos e seed

**Ticket:** #16 (Fase 0) · **Código:**
`backend/app/services/convergence.py` · **CLI:**
`backend/jobs/convergence_harness.py` · **Testes:**
`backend/tests/test_convergence.py` · **Fixture:**
`backend/tests/fixtures/convergence/synthetic_v4.json`.

O harness mede a concordância entre o ranking publicado e referências
independentes **sem tocar no score**. Ele é a base do ticket #17
(`convergencia_v4.json` + relatório) e das fases seguintes: a mesma interface
serve para v4, v5, cenários sintéticos e testes de regressão.

## O que ele calcula

As funções são agnósticas à unidade: aceitam sequências binárias de **pixels,
trechos ou blocos** (a fixture usa trechos). A escolha da unidade é declarada
no relatório que consome o harness.

| Métrica | Função | Definição |
|---|---|---|
| Matriz de confusão | `confusion_matrix(y_true, y_pred)` | tp/fp/tn/fn para 0/1; erro se tamanhos ou rótulos forem inválidos |
| IoU | `iou(y_true, y_pred)` | `tp / (tp + fp + fn)`; união vazia = 1,0 |
| Precisão de alerta | `alert_precision(reaches, labels)` | `tp / n_predicted` para Urgente+Alta; reporta `n_predicted` e `n_positive`; 0,0 quando não há positivo previsto |
| Rank | `rank_agreement(scores, reference)` | Spearman (ranks com média em empates), tau-b de Kendall e sobreposição do top-k; `direction=-1` inverte referências em que maior = melhor |
| Blocos | `spatial_blocks(reaches, block_size_m)` | agrupa trechos por grade métrica local; devolve ids, bandas e centroide do bloco |
| IC por bloco | `block_bootstrap(reaches, metric, ...)` | reamostra blocos com reposição e devolve estimativa, média e IC percentílico |
| Relatório | `evaluate_convergence(reaches, references, ...)` | compõe tudo, com referências binárias e contínuas |

Convenções publicadas:

- **IoU** é de conjuntos (não de raster): se a unidade for pixel, passe as
  máscaras binárias; se for trecho, passe o indicador por trecho. Não misture
  unidades no mesmo relatório.
- **Precisão de alerta** é deliberadamente só precisão. Alerta é um positivo
  enviesado (eventos visíveis), não verdade completa; recall contra alerta
  seria enganoso. Para o desfecho de campo (amostra probabilística), o
  protocolo mede precisão **e** recall (`01-protocolo-campo.md`).
- **Referência ausente é erro**, nunca zero. O harness falha com o id faltante
  para impedir que “sem alerta” vire “não degradado” por acidente.
- **Top-k** usa ordenação estável (valor decrescente, depois ordem de entrada);
  empates não são sorteados. O relatório publica o `top_k` efetivo
  (`min(k, n)`).
- **Série constante** tem Spearman/tau = 0,0 (sem informação), não 1,0.

## Blocos espaciais

Trechos de ~500 m com buffer de 200 m se sobrepõem; tratar cada trecho como
observação independente infla o n. O harness agrupa por uma grade de
**5 km por padrão** (`DEFAULT_BLOCK_SIZE_M = 5000`) e reamostra **blocos
inteiros**.

- Projeção: equiretangular local, `x = R·lon·cos(lat_ref)`,
  `y = R·lat`; `lat_ref` é a mediana da entrada ou um valor fixo passado em
  `reference_lat`. É adequada para dezenas de km; não é limite administrativo
  nem projeção cartográfica de precisão.
- `block_id = b{ix}:{iy}`; a ordem do relatório é `(iy, ix)` (sul → norte,
  oeste → leste) e os ids dentro do bloco são ordenados.
- Na v4 real (144 trechos, 5 km): **15 blocos**, mediana de 10 trechos por
  bloco, máximo de 18. Com 2,5 km: 30 blocos; com 10 km: 7. A escolha de 5 km
  é o padrão do relatório; a sensibilidade a 2,5/10 km é obrigatória no
  relatório final (ver protocolo).
- `reference_lat` fixo (ex.: `-30.0` para o Taquari) estabiliza a grade entre
  execuções; sem ele, a mediana da entrada define a escala.

## Bootstrap e determinismo

- `block_bootstrap(..., draws=1000, seed=42, ci_level=0.95)` reamostra
  `n_blocks` blocos com reposição, empilha os trechos sorteados e recalcula a
  métrica no conjunto. O IC é percentílico (2,5%/97,5%).
- A estimativa pontual usa **todos** os trechos; a média dos draws é
  diagnóstica, não substitui a estimativa.
- Mesma entrada + mesma seed + mesmo `block_size_m` + mesmo `reference_lat`
  produzem o mesmo JSON. O relatório não tem timestamp; o CLI grava bytes
  idênticos em duas execuções.
- A seed padrão é 42; o relatório da v4 deve declarar a seed usada. Para o
  campo, a seed é a do protocolo (`v5-campo-bootstrap-2026-11`).

## Entrada e saída

### Entrada

```json
{
  "block_size_m": 2000,
  "seed": 42,
  "top_k": 4,
  "reaches": [
    {"id": "r01", "band": "Urgente", "score": 0.90,
     "centroid": [-52.001, -29.501]}
  ],
  "references": {
    "mapbiomas": {"type": "binary", "labels": {"r01": 1}},
    "alertas": {"type": "binary", "labels": {"r01": 1}},
    "hansen": {"type": "continuous", "values": {"r01": 0.40}}
  }
}
```

- `band` precisa ser uma de `Urgente`, `Alta`, `Média`, `Baixa`.
- `centroid` é `[lon, lat]`; se ausente, o harness usa o centroide aproximado
  da `geometry` (Point/LineString/Polygon/Multi*).
- Referência binária: `labels` cobre **todos** os ids; 1 = positivo.
- Referência contínua: `values` cobre todos os ids; números finitos. O
  `direction` opcional (`1` padrão, `-1` para referência em que maior = melhor,
  ex.: ganho florestal) inverte a referência antes do rank.
- `score` é obrigatório para referência contínua (rank); não é usado para
  IoU/precisão.

### Saída

O relatório tem:

```text
method, harness_version, seed, draws, ci_level, block_size_m, top_k,
positive_bands, n_reaches, band_counts, blocks[],
references.<nome> = {
  type, n,
  confusion_matrix, iou{estimate,mean,ci,...}, precision{...},
  by_block[],                         # binária
  rank{spearman,kendall_tau,top_k_overlap}, bootstrap{...}  # contínua
}
```

Referências contínuas trazem também `direction` (1 ou -1). Cada métrica com
IC traz `estimate`, `mean`, `ci`, `ci_level`, `draws`, `seed`, `n_blocks` e
`n_units`. A precisão binária acrescenta `tp`, `fp`, `n_predicted` e
`n_positive`. `by_block` traz a matriz, IoU e precisão de cada bloco
(descritivo; o IC primário é o bootstrap).

## Como rodar

```bash
# fixture sintética (não é dado real)
python backend/jobs/convergence_harness.py \
  --fixture backend/tests/fixtures/convergence/synthetic_v4.json \
  --out /tmp/convergencia_sintetica.json \
  --draws 200

# testes do harness (e da suíte inteira)
cd backend
python -m pytest tests/test_convergence.py -q
python -m pytest tests -q
```

O ambiente do repo que tem numpy/geo é `/tmp/orbee-jobs` nesta máquina; o
harness em si só precisa de `numpy` (não usa rasterio/shapely).

## Como o ticket #17 usa isto

1. Construir a tabela por trecho: `id`, `band`, `score`, geometria/centroide.
2. Para cada referência (MapBiomas, alertas, Hansen, SOS, CAR/APP, OSM
   `landuse`), gerar `labels`/`values` por trecho, documentando a regra de
   agregação espacial e a data.
3. Rodar `evaluate_convergence` com bloco de 5 km, seed 42, 1000 draws e
   `reference_lat=-30.0`.
4. Publicar `v2_validation/convergencia_v4.json`, o relatório e a figura; citar
   limitações e não alterar o score.

Referências que não cobrem um trecho devem ser tratadas como **não
avaliáveis** (subconjunto declarado), não como zero. O harness atual exige
cobertura total; o ticket #17 pode filtrar o subconjunto antes de chamar e
registrar quantos trechos ficaram fora.

## Limitações declaradas

- É concordância **categórica/por unidade**, não uma estimativa de acurácia
  de área. Para IoU de área, o ticket #17 deve rasterizar as duas máscaras na
  mesma grade e passar os pixels; o harness não faz reamostragem de raster.
- O bootstrap por bloco assume que blocos são permutáveis; blocos com
  tamanhos muito diferentes (1 vs 18 trechos) pesam igualmente. O relatório
  deve mostrar a distribuição de tamanho e a sensibilidade a 2,5/10 km.
- A grade equiretangular é aproximada; para escalas regionais, usar
  `reference_lat` fixo e declarar.
- A referência é tratada como verdade para a métrica; enviesamentos da
  referência (alerta, MapBiomas, CAR) são limitações do resultado, não do
  cálculo.
- Sem campo, o harness mede convergência, não acurácia. A frase permitida é
  “concorda com X em Y”, nunca “acerta Y%”.
