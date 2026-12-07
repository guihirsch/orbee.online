# Metodologia v6 — índice

**Status:** rascunho (PoC de geometria concluído; v6 não congelada).
**Issue guarda-chuva:** #31 · **Branch do PoC:** `guihirsch/poc-geometria-bcrs25`.

Esta pasta reúne a spec v6 e os documentos do PoC que a fundamentam. Nada aqui
altera score, priorização, mapa público, frontend ou deploy; a v5 continua a
candidata congelada e a v4 continua `latest`.

| Documento | Conteúdo |
|---|---|
| [`00-spec.md`](00-spec.md) | Spec v6 candidata: BCRS25 como base, classe por largura medida, buffer por margem, incerteza declarada; aposenta o “30 m fixo” e o `larguraMed` |
| [`poc-geometria-bcrs25.md`](poc-geometria-bcrs25.md) | PoC em 10 trechos: método, resultados, 3 validações PAN 2 m, decisão de fallback, limitações e reprodutibilidade |

## Entregáveis do PoC

- `v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.gpkg`
- `v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.csv`
- `v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.json`
- `v2_validation/poc-geometria-bcrs25/figura_poc_geometria_bcrs25.png`
- `v2_validation/poc-geometria-bcrs25/build_poc.py`

## Regras de mudança

- A v6 só congela depois de revisão do time e, se o resultado operacional
  mudar, de nova validação; o PoC não congela a v6.
- A BCRS25 tem Termo de Compromisso de Uso (SEMA-RS), não licença CC:
  confirmar com o time antes de redistribuir a base ou derivados.
- Não editar `docs/v5/` para “corrigir” a v5; a mudança de base e método é v6.
