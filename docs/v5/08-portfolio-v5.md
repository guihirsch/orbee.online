# Portfólio v5 — custo/acesso, orçamento e top-20

**Ticket:** #24 (Fase 4) · **Spec:** #15 · **Base:**
`feat/metodologia-v5` · **Fonte:** v5-conectividade + `field.json` (OSM/DEM) ·
**Código:** `backend/jobs/build_v5_portfolio.py` · **Serviço:**
`backend/app/services/v5_portfolio.py` · **Testes:**
`backend/tests/test_v5_portfolio.py` e
`backend/tests/test_build_v5_portfolio_contract.py` · **Gate:** V17.

A v5-portfolio é uma **preview**: a v4 continua `latest`; v1–v3,
v5-geometria, v5-sinal e v5-conectividade seguem publicadas e intocadas. O
escore mantém os pesos e os outros quatro componentes da v5-conectividade; só
o componente `cost` muda — sai a heurística `1 - área/25`, entra o custo
transparente de acesso/declive/área. O portfólio top-20 é uma decisão de
planejamento, não um ótimo global nem um orçamento executável.

## O que o build publica

`backend/data/basins/<bacia>/v5-portfolio/`:

| Arquivo | Conteúdo |
|---|---|
| `reaches.geojson` | trechos com `access_v5` (OSM/DEM), `cost_v5` (custo relativo), `portfolio_v5` (seleção/rank/benefício), `cost` recalculado e conectividade/sinal/geometria herdados |
| `summary.json` | bandas, confiança, resumo do acesso/custo, portfólio × top-20 individual, ablação e cobertura |
| `methods.json` | texto v4 + método da v5-portfolio, bloco `portfolio` (custo, orçamento, fontes, limitações) e metadados herdados |
| `manifest.json` | proveniência, `preview: true`, `source_version: v5-conectividade`, `portfolio`, `portfolio_coverage`, ablações |
| `coverage.json` | cobertura herdada + bloco `portfolio` (acesso, declive, custo, orçamento e distribuições) |
| `ablation.json` | ablação de conectividade herdada (V16) |
| `portfolio_ablation.json` | ablação pareada v5-conectividade × v5-portfolio (só `cost` muda) |
| `portfolio.json` | portfólio completo: orçamento, top-20 individual, top-20 otimizado, ganho, seleção e limitações |
| `field.json` | acesso, declive, lugar e áreas protegidas OSM/DEM (aditivo do modo campo) |

O `frontend/public/data/basins/<bacia>/v5-portfolio/` recebe os mesmos JSONs
e o `basins.json` lista as quatro previews (`v5-geometria`, `v5-sinal`,
`v5-conectividade`, `v5-portfolio`). A API v2 exclui todas do `latest`; o
seletor abre na v4.

## Dados e recorte

| Dataset | Versão/fonte | Licença | Papel |
|---|---|---|---|
| OpenStreetMap | Overpass `out geom`, snapshot de 2026-11-30 | ODbL 1.0 | vias `track`, `unclassified`, `service` e `residential`; distância de acesso |
| DEM | Mapzen Terrain Tiles (Terrarium) / SRTM, ~30 m | CC-BY 4.0 | declive do trecho e do caminho de acesso |
| v5-conectividade | artefato publicado no #23 | — | trechos, geometria, sinal, conectividade, escore e confiança de referência |

**Recorte.** Os 78 trechos pontuados da v5-conectividade (baixo Taquari +
afluentes), com a mesma máscara restaurável. O `field.json` foi gerado com
margem de 3 km e busca de acesso até 20 km; o custo satura a distância em
5 km. A bacia inteira não é extrapolada.

## Método

### Acesso e declive

- **Acesso**: menor distância entre a linha do trecho e a linha da via OSM
  mais próxima; o ponto de acesso é o par mais próximo. Sem via no raio,
  `distance_m=null` e o fator de acesso vai ao pior caso (1,75).
- **Declive**: maior declive mediano entre o trecho (`slope.median_pct`) e o
  caminho reto até a via (`access.slope.median_pct`), amostrado no DEM ~30 m.
  Sem DEM, o fator de declive é neutro (1,0) e o custo registra
  `missing=true`.
- OSM é contexto de acesso, não verdade ecológica; DEM é indicativo, não
  topografia de projeto. `residential` entra como acesso urbano secundário,
  herdado do modo campo.

### Custo transparente

```
restore_ha = severity × area_ha (buffer restaurável)
cost_units = restore_ha × (1 + 0,75·min(d,5 km)/5 km)
                       × (1 + 0,50·min(declive,30%)/30%)
cost = 1 - min(1, cost_units / referência)
referência = p90 de cost_units entre os trechos com área > 0
```

Nesta build a referência é **11,499** unidades. Não há tabela de custo real no
repositório: o valor é **relativo** (1 unidade = esforço de 1 ha em acesso
imediato e declive plano), **sem moeda** e **não é orçamento executável**. O
componente mantém a semântica v4: maior = mais barato. A escolha fica
declarada em `methods.json`/`manifest.json` (`cost.real_table=false`).

### Portfólio

```
proximidade = 1 até 500 m do fragmento, decai até 0 em 5 km
benefício = restore_ha + restore_ha × isolamento × proximidade
valor = soma(benefício) + 0,10 × soma(benefício de trechos
        adjacentes no mesmo rio)
orçamento = custo do top-20 individual por escore
```

O otimizador é guloso por valor marginal por unidade de custo, seguido de
busca local determinística (troca/adição). **Não é ótimo global.** O orçamento
é o custo do top-20 individual, para comparação justa; o portfólio pode gastar
menos. O top-20 individual é o ranking publicado da v5-conectividade.

### Escore, bandas e confiança

- Pesos v4 preservados: `severity 0,35 / no_regen 0,25 / connectivity 0,20 /
  risk 0,15 / cost 0,05`.
- Só `cost` muda; `severity`, `no_regen`, `connectivity`, `risk` e a fórmula
  de banda percentílica continuam iguais.
- O `score_ci` herdado é deslocado por `0,05 × (novo − antigo)`; a largura é
  preservada. O CI é ajustado para conter o escore pontual quando o
  arredondamento a 4 casas o deixa 1e-4 fora. A incerteza do custo não é
  propagada — limitação declarada.

## Resultados desta build

| Métrica | Valor |
|---|---|
| Trechos | 78 |
| Com acesso OSM | 78 (100%) |
| Com declive DEM | 78 (100%) |
| Distância de acesso (mediana / p90) | 144,4 m / 547,5 m |
| Custo relativo (mediana / p90 / máx.) | 1,17 / 11,26 / 31,50 |
| Área restaurável total | 267,2 ha |
| Portfólio | 20 trechos, 147,5 ha, 171,65 de 171,83 unidades |
| Top-20 individual | 20 trechos, 144,4 ha, 171,83 unidades |
| Valor (portfólio × individual) | 271,6 × 248,5 (**+9,3%**) |
| Área (portfólio × individual) | +2,2% |
| Área ponderada por conectividade | +19,7% |
| Pares adjacentes no mesmo rio | 13 × 8 |
| Top-20 overlap | 9/20 |
| Ablação (delta médio do escore) | -0,0066; Spearman 0,9986; top-20 overlap 18 |
| Gate V17 | PASS_WITH_WARNS (0 FAIL; 9 WARN) |

O ganho vem de escolher trechos maiores e mais conectáveis por unidade de
esforço, não de aumentar o orçamento. O custo fica praticamente igual
(-0,1%). A ablação troca somente o componente `cost`: os demais componentes
têm delta 0. O delta do escore é sensibilidade, não acurácia.

## Gate V17

O V17 valida o bloco `portfolio` (método, custo transparente sem tabela real,
fontes/licenças, orçamento e benefício), a cobertura de acesso/declive,
`portfolio.json` (seleção, orçamento, ganho e overlap),
`access_v5`/`cost_v5`/`portfolio_v5` por trecho e a ablação que troca só
`cost`. O V16 continua validando a conectividade herdada; V14/V15 seguem
herdados da geometria/sinal.

## Limitações

- O custo não é orçamento: não há tabela real, moeda ou cotação de insumos; o
  proxy serve para comparar esforço relativo, não para executar um edital.
- O portfólio é heurístico (guloso + busca local), não ótimo global; outro
  otimizador pode achar seleção melhor sob o mesmo orçamento.
- OSM é esparso/desatualizado no rural; a distância à via é uma aproximação,
  não um levantamento de acesso.
- DEM ~30 m inclui dossel/edificações; o declive é indicativo.
- Sem campo, o ganho de área/conectividade é uma hipótese de planejamento;
  não é acurácia nem prova de sucesso ecológico.
- O `cost` não propaga incerteza: o CI herdado é deslocado pelo delta
  determinístico do componente.
- Piloto de 78 trechos; não extrapolar para a bacia inteira.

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

## Testes e evidências

- `backend/tests/test_v5_portfolio.py`: fatores de acesso/declive, referência
  p90, componente, override do escore, otimizador, adjacência, cobertura,
  metadados e ablação.
- `backend/tests/test_build_v5_portfolio_contract.py`: build sintético,
  artefatos, `access_v5`/`cost_v5`/`portfolio_v5`, portfólio × individual,
  cobertura, V17 passando e falhando em custo/orçamento/acesso/ganho/ablação/
  artefato ausente, v4/previews intocadas e API com quatro previews.
- Relatório: [`v2_validation/relatorio_v4_v5_portfolio.md`](../../v2_validation/relatorio_v4_v5_portfolio.md)
  e evidências em `v2_validation/evidencias/taquari_v5_portfolio_*.json`.
