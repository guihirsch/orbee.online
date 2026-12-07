# Metodologia v6 — índice

**Status:** decisão técnica da Fase 1 aplicada ao PoC; v6 não congelada.
**Issue guarda-chuva:** #31 · **PR draft do PoC:** #38 · **Branch:**
`guihirsch/poc-geometria-bcrs25` · **Tracking Orca:** item 72.

Esta pasta reúne a spec v6, a decisão de geometria e o PoC que a fundamenta.
Nada aqui altera score, priorização, mapa público, frontend ou deploy; a v5
continua a candidata congelada e a v4 continua `latest`.

| Documento | Conteúdo |
|---|---|
| [`geometria.md`](geometria.md) | Decisão de geometria (origem: branch `docs/v6-geometria`, `ba8b1cb0`): BCRS25, polígono do canal, buffer por margem, só 100 m nos grandes, pequenos sem classe, teste 2 m do dono |
| [`00-spec.md`](00-spec.md) | Spec v6 candidata que aplica a decisão: 100 m nos grandes, pequenos sem classe, buffer 25 m exploratório, incerteza e testes |
| [`poc-geometria-bcrs25.md`](poc-geometria-bcrs25.md) | PoC em 10 trechos: método, resultados, teste 2 m do dono + validação do worker, fallback, limitações |

## Entregáveis do PoC

- `v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.gpkg`
- `v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.csv`
- `v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25_validacao_dono.csv`
- `v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.json`
- `v2_validation/poc-geometria-bcrs25/figura_poc_geometria_bcrs25.png`
- `v2_validation/poc-geometria-bcrs25/build_poc.py`, `fetch_bcrs.py`, `verify_poc.py`
- `docs/atesto/poc-geometria-bcrs25/` (proof + review)

## Regras de mudança

- A v6 só congela depois de revisão do time e, se o resultado operacional
  mudar, de nova validação; o PoC não congela a v6.
- A BCRS25 tem Termo de Compromisso de Uso (SEMA-RS), não licença CC:
  confirmar com o time antes de redistribuir a base ou derivados.
- Não editar `docs/v5/` para “corrigir” a v5; a mudança de base e método é v6.
