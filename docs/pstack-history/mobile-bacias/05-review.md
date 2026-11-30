# Review — mobile /bacias

Revisão do diff `origin/main 059cf971 → 26fa5fc3` na branch
`guihirsch/mobile-bacias`. O head revisado é
`26fa5fc36140a6f97e337ce21b5ad99e71b9bffd` (commit de código); este diretório
`docs/pstack/` é o artefato de review adicionado depois, permitido por
`review_artifacts_paths`.

**Veredito:** APPROVED

## Escopo revisado

- `frontend/src/pages/Bacias.jsx` (barra de filtros, altura do mapa, hero,
  modal, scroll do painel);
- `frontend/src/components/basin/BasinMap.jsx` (altura/canvas/resize);
- `frontend/src/components/basin/ReachPanel.jsx` (scroll do painel).

## Verificação

- Chrome DevTools em 360×800 e 390×844: canvas 328×400 e 358×422, 145 feições,
  `scrollWidth == clientWidth`, alvos de 44 px, legenda e attribution sem
  sobreposição, painel com scroll interno.
- Desktop 1280×900: layout preservado.
- `VITE_V2_STATIC=1 npm run build` exit 0.

Screenshots e relatório detalhado ficaram em
`.agents-local/bacias-mobile/` (não versionado).

## Observações

- Rótulos do eixo X do gráfico “Fôlego da mata” ainda se sobrepõem em 390 px;
  pré-existente, fora do escopo.
- O painel desktop continua crescendo com o conteúdo; pré-existente.
