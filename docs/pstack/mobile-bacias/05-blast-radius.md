# Blast radius — mobile /bacias

O diff revisado toca `risk_paths` da política pstack:
`frontend/src/pages/Bacias.jsx` (página principal do portal). Também altera
`BasinMap.jsx` e `ReachPanel.jsx`, que não estão na lista de risco.

## Superfícies afetadas

| Superfície | Risco | Mitigação |
|---|---|---|
| `Bacias.jsx` (layout) | barra de filtros, altura do mapa e painel no mobile | build estático verde; verificação em 360×800 e 390×844 sem overflow |
| `BasinMap.jsx` | canvas do MapLibre sem altura em `flex-col` | altura explícita no card + root `absolute inset-0` + `ResizeObserver`; tiles e 145 feições renderizados |
| `ReachPanel.jsx` | painel longo empurrando a página no mobile | `max-h-[65vh]` com scroll e scroll-into-view; desktop inalterado |

## Dados preservados

- Nenhum dado, backend, v1–v4 ou `basins.json` alterado.
- O layout desktop (1280×900) foi verificado e mantém a barra em pill e o
  mapa+paine lado a lado.

## O que pode quebrar fora do repo

Nada além da apresentação da página `/bacias` no navegador. Rollback: reverter
o commit `26fa5fc3` (ou o merge) restaura o layout anterior.
