# Metodologia v5 — índice de documentação

**Spec pai:** #15 · **Base:** `feat/metodologia-v5` · **Status:** fases 0–4
documentadas; v5 congelada como candidata; v4 `latest`; campo pendente.

Esta pasta reúne os entregáveis do programa v5: inventário de dados e
licenças, harness de convergência, protocolo de campo pré-registrado,
template de kit, notas de congelamento, métodos por fase e o relatório
técnico consolidado. Nada aqui altera score, dados, backend da API ou v1–v4.

## Índice

| Documento | Conteúdo |
|---|---|
| [`00-inventario-dados.md`](00-inventario-dados.md) | Fonte, licença, cobertura, limitação e papel de cada dataset (MapBiomas, alertas, Hansen/SOS, CAR, ANA/BHO, DEM, Sentinel-1/2, Landsat, OSM) |
| [`01-protocolo-campo.md`](01-protocolo-campo.md) | Protocolo pré-registrado: estratos por banda, amostra aleatória, cego à banda, métricas, tamanho e cronograma |
| [`02-kit-campo.md`](02-kit-campo.md) | Template do kit por trecho: coordenadas, acesso, o que medir, ficha, fotos e QA |
| [`03-congelamento-v4.md`](03-congelamento-v4.md) | Nota de congelamento da v4 com hashes, contagens, validação e regras de mudança |
| [`04-harness-convergencia.md`](04-harness-convergencia.md) | Métricas, blocos espaciais, seed, entrada/saída e uso do harness |
| [`05-geometria-riparia.md`](05-geometria-riparia.md) | Fase 2 (prefactor): faixa marginal do Código Florestal, buffer variável por largura, recorte de linha, HAND e máscaras |
| [`05-modo-campo.md`](05-modo-campo.md) | Modo campo (ticket #18): bases HOT/Topo, acesso, `place`, áreas protegidas, declive, export GPX/GeoJSON e kit |
| [`06-convergencia-v4.md`](06-convergencia-v4.md) | Convergência da v4 (ticket #17): MapBiomas, alertas, Hansen/GFW, CAR agregado, OSM contexto; `convergencia_v4.json`, figura e nota de validade convergente |
| [`06-geometria-v5.md`](06-geometria-v5.md) | Geometria v5 (ticket #20): HAND, buffer variável, ANA/OSM, máscaras, cobertura, ablação e gate V14 |
| [`06-sinal-v5.md`](06-sinal-v5.md) | Sinal v5 (ticket #22): Sentinel-1, NDMI/EVI/SAVI, série 2019–2026, gap-fill, cobertura, ablação e gate V15 |
| [`07-conectividade-v5.md`](07-conectividade-v5.md) | Conectividade v5 (ticket #23): floresta 1/5 km, distância a fragmento, grafo de manchas MapBiomas, normalização, ablação e gate V16 |
| [`08-portfolio-v5.md`](08-portfolio-v5.md) | Custo/acesso e portfólio v5 (ticket #24): OSM+DEM, custo relativo, orçamento, top-20, ablação e gate V17 |
| [`09-congelamento-v5.md`](09-congelamento-v5.md) | Incerteza e congelamento da v5 (ticket #25): Monte Carlo de pesos/insumos/geometria, rank stability, hashes, V18 e regras de mudança |
| [`10-relatorio-tecnico-v5.md`](10-relatorio-tecnico-v5.md) | Relatório técnico/preprint consolidado (ticket #26): sumário executivo, métodos, resultados por fase, limitações, protocolo de campo e reprodutibilidade |

O relatório consolidado é o ponto de entrada para revisão externa; os
documentos de fase continuam sendo a fonte detalhada. O pacote de
reprodutibilidade (manifest, seeds e checksums) fica em
[`v2_validation/repro_v5/`](../../v2_validation/repro_v5/).


## Código e testes

- `backend/app/services/convergence.py` — métricas puras e relatório.
- `backend/jobs/convergence_harness.py` — CLI para fixture/JSON.
- `backend/tests/test_convergence.py` — 21 testes (métricas, blocos,
  bootstrap, fixture, determinismo, CLI).
- `backend/tests/fixtures/convergence/synthetic_v4.json` — fixture de 12
  trechos em 3 blocos, com valores conferíveis à mão.

Convergência da v4 (ticket #17):

- `backend/app/services/convergence_v4.py` — agregação MapBiomas/alerta/
  Hansen/CAR, limiares, subconjuntos e contrato do artefato.
- `backend/jobs/convergence_v4.py` — aquisição e geração de
  `convergencia_v4.json`, relatório e figura.
- `backend/tests/test_convergence_v4.py` — cálculo, supressão CAR k≥5,
  determinismo e contrato/privacidade.
- `v2_validation/convergencia_v4.json` e
  `v2_validation/evidencias/convergencia_v4.png` — artefato e figura.
- `docs/v5/06-convergencia-v4.md` — relatório e nota de validade convergente.

Fase 3 (sinal, ticket #22):

- `backend/app/services/v5_signal.py` — índices S2, SAR, gap-fill S2→Landsat,
  série longa, tendência/quebra, ablação e cobertura do sinal.
- `backend/jobs/build_v5_signal.py` — build real/sintético da v5-sinal.
- `backend/tests/test_v5_signal.py` e
  `backend/tests/test_build_v5_signal_contract.py` — funções puras, contrato e
  V15.
- `docs/v5/06-sinal-v5.md` — método, cobertura, ablação e limitações.

Fase 2 (prefactor de geometria, ticket #19) e integração v5-geometria
(ticket #20):

- `backend/app/services/riparian_geometry.py` — faixa marginal do Código
  Florestal, buffer variável por largura, recorte de linha, HAND e máscaras.
- `backend/app/services/v5_geometry.py` — máscara restaurável, APP legal,
  largura OSM, casamento v4↔v5, ablação e cobertura.
- `backend/jobs/build_v5_geometry.py` — build real/sintético da v5-geometria.
- `backend/tests/test_v5_geometry.py` e
  `backend/tests/test_build_v5_contract.py` — funções puras, contrato e V14.
- `backend/tests/test_riparian_geometry.py` — DEM 3×3 e grade UTM sintéticos,
  incluindo máscara vazia, buffer fora do raster, DEM com NaN e rio sem
  largura.

Conectividade da v5 (ticket #23):

- `backend/app/services/v5_connectivity.py` — manchas florestais, grafo,
  distância, normalização, ablação, cobertura e metadados.
- `backend/jobs/build_v5_connectivity.py` — build real/sintético da
  v5-conectividade a partir da v5-sinal.
- `backend/tests/test_v5_connectivity.py` e
  `backend/tests/test_build_v5_connectivity_contract.py` — funções puras,
  contrato e V16.
- `docs/v5/07-conectividade-v5.md` — método, normalização, cobertura,
  ablação e limitações.

Custo/acesso e portfólio da v5 (ticket #24):

- `backend/app/services/v5_portfolio.py` — custo de acesso/declive,
  referência p90, otimizador top-20, cobertura, metadados e ablação.
- `backend/jobs/build_v5_portfolio.py` — build real/sintético da v5-portfolio
  a partir da v5-conectividade + `field.json` (OSM/DEM).
- `backend/tests/test_v5_portfolio.py` e
  `backend/tests/test_build_v5_portfolio_contract.py` — funções puras,
  contrato e V17.
- `docs/v5/08-portfolio-v5.md` — método, orçamento, resultados, ablação e
  limitações.

Incerteza e congelamento da v5 (ticket #25):

- `backend/app/services/v5_freeze.py` — Monte Carlo de pesos/insumos/
  geometria, intervalos, rank stability, cenários e hashes do freeze.
- `backend/jobs/build_v5_freeze.py` — congela a v5-portfolio em `v5`,
  valida V1–V18 (V13 convergência + V14–V18) e publica como candidata
  (v4 continua latest).
- `backend/tests/test_v5_freeze.py` e
  `backend/tests/test_build_v5_freeze_contract.py` — funções puras, contrato,
  V18 e corrupção proposital.
- `docs/v5/09-congelamento-v5.md` e
  `v2_validation/relatorio_v5_final.md` — hashes, incerteza, validação e
  regras de mudança.

```bash
cd backend
python -m pytest tests/test_convergence.py -q
python -m pytest tests/test_riparian_geometry.py -q
python -m pytest tests/test_v5_geometry.py tests/test_build_v5_contract.py -q
python -m pytest tests/test_v5_portfolio.py \
  tests/test_build_v5_portfolio_contract.py -q
python -m pytest tests -q
```

## Mapa de gates (V13–V18)

O spec #15 pedia V13–V16; a implementação separou conectividade, portfólio e
incerteza em V16–V18. Os gates antigos (V1–V12 + V7 separado) não foram
renumerados. O `validation.json` da v5 publica o mapa em `gate_map`.

| Gate | Tema | Artefato principal |
|---|---|---|
| V13 | Convergência da v4: schema, n, fontes, limitações e hashes | `v2_validation/convergencia_v4.json` |
| V14 | Geometria/cobertura: buffer variável ou fallback por trecho, HAND, máscaras, APP | `manifest.geometry`, `coverage.json`, `reaches.geojson` |
| V15 | Sinal/ablação: S1, NDMI/EVI/SAVI, série, gap-fill | `manifest.signal`, `coverage.json` |
| V16 | Conectividade: MapBiomas, floresta 1/5 km, grafo | `manifest.connectivity`, `connectivity_graph.json` |
| V17 | Custo/acesso e portfólio top-20 sob orçamento | `manifest.portfolio`, `portfolio.json` |
| V18 | Incerteza e congelamento: Monte Carlo, hashes, v4 `latest` | `uncertainty.json`, `freeze.json` |

## O que fica para as próximas fases

- **#17 (feito):** convergência da v4 contra MapBiomas, alertas, Hansen/GFW,
  CAR agregado e OSM contexto; `convergencia_v4.json`, relatório, figura e
  nota de validade convergente. SOS ficou de fora sem autorização; GLAD/RADD
  sem chave/footprint. O score da v4 não mudou.
- **#18 (feito):** modo campo com bases HOT/Topo, acesso/distância, `place`,
  áreas protegidas, declive, export GPX/GeoJSON e kit imprimível no portal.
  O artefato aditivo é `field.json`; a v4 e o score não mudaram. Ver
  [`05-modo-campo.md`](05-modo-campo.md).
- **#20 (feito, preview):** integra o prefactor do #19 ao build da v5:
  ANA/BHO + OSM, Copernicus GLO-30, buffer variável/HAND/máscaras, cobertura
  da bacia + piloto do baixo Taquari, ablação v4×v5 e gate V14. A v4 continua
  `latest`; a v5-geometria é `preview`. Ver
  [`06-geometria-v5.md`](06-geometria-v5.md).
- **#22 (feito, preview):** sinal com S1 RTC, NDMI/EVI/SAVI, série
  2019–2026, gap-fill S2→Landsat→interpolação, ablação v5-geometria×v5-sinal
  e gate V15. A v4 continua `latest`; `v5-geometria` e `v5-sinal` são
  previews. Ver [`06-sinal-v5.md`](06-sinal-v5.md).
- **#23 (feito, preview):** conectividade de paisagem MapBiomas (floresta
  1/5 km, distância ao fragmento e grafo de manchas) substituindo o
  vizinho-de-rio no componente `connectivity`; ablação v5-sinal×v5-conectividade
  e gate V16. A v4 continua `latest`; as três versões v5 são previews. Ver
  [`07-conectividade-v5.md`](07-conectividade-v5.md).
- **#24 (feito, preview):** custo/acesso por trecho (OSM + DEM), substituição
  do componente `cost` por um proxy transparente em unidades relativas e
  portfólio top-20 sob o orçamento do top-20 individual; ablação
  v5-conectividade×v5-portfolio e gate V17. A v4 continua `latest`; as quatro
  versões v5 são previews. Ver [`08-portfolio-v5.md`](08-portfolio-v5.md).
- **#25 (feito, congelada):** Monte Carlo de pesos/insumos/geometria,
  intervalos p5–p95, rank stability, top-20 instável sinalizado, hashes do
  freeze e gate V18. A v5 fica publicada como candidata congelada; a v4
  continua `latest`. Nenhum ajuste de pesos/cortes sem v6. Ver
  [`09-congelamento-v5.md`](09-congelamento-v5.md).
- **#26 (feito):** relatório técnico/preprint consolidado com sumário
  executivo, métodos, resultados por fase, incerteza, limitações, protocolo
  de campo e pacote de reprodutibilidade. É um relatório para revisão, não
  uma submissão a periódico. Ver
  [`10-relatorio-tecnico-v5.md`](10-relatorio-tecnico-v5.md) e
  [`v2_validation/repro_v5/`](../../v2_validation/repro_v5/).
- **Campo (restante):** sorteio/selagem da amostra, campanha, data lock e
  análise pré-registrada. O campo valida a v5 congelada; não se ajusta o
  alvo depois.
- **Fase 4 (restante):** revisão interna/externa do relatório e decisão de
  promoção. Potencial de regeneração no escore, integração de S1/EVI no
  escore e APP legal no crosscheck CAR ficam para a **v6** (mudam modelo ou
  alvo; ver §6.6 do relatório técnico). A v5 permanece candidata até o campo.


## Decisões pendentes

Ver a seção final de [`00-inventario-dados.md`](00-inventario-dados.md):
licença do MapBiomas Alerta, autorização SOS, k mínimo do CAR, uso comercial do
FABDEM, provedor de tiles, escala ANA e footprint GLAD/RADD. Nenhuma delas
bloqueia o harness ou o protocolo; todas precisam ser fechadas antes de
publicar camadas derivadas ou o relatório final.
