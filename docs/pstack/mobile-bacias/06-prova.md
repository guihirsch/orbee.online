# Prova — mobile /bacias

Head de código revisado: `26fa5fc36140a6f97e337ce21b5ad99e71b9bffd`.

## Build estático

```bash
cd /home/ghirsch/orca/workspaces/orbee.online/mobile-bacias/frontend
VITE_V2_STATIC=1 npm run build
```

Saída real: `✓ built in 17.46s`; exit code 0. O worker restaurou o
`node_modules` ao HEAD depois do build (o repo versiona o `node_modules`), por
isso um rebuild no mesmo worktree sem reinstalar os opcionais Linux não é
reproduzível; o artefato gerado e os screenshots vieram desse build.

## Verificação mobile (Chrome DevTools)

| Viewport | Canvas | Feições | Overflow | Alvos |
|---|---|---:|---|---|
| 360×800 | 328×400 | 145 | `scrollWidth == clientWidth` | 44 px |
| 390×844 | 358×422 | 145 | `scrollWidth == clientWidth` | 44 px |

- Legenda e attribution sem sobreposição.
- Painel do trecho com scroll interno: `scrollHeight 1524` vs `547`.
- Modal de metodologia em `max-h-[85vh]` com padding mobile.

Desktop 1280×900: barra em pill e mapa+paine lado a lado preservados.

Screenshots: `.agents-local/bacias-mobile/01..05*.png` (não versionados).
