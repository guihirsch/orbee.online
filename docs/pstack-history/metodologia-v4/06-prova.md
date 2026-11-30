# Prova — metodologia v4 (correções do review)

Head de código revisado: `9457fe665f7a85cd9579cd3e5394f22898433d65`
(branch `feat/metodologia-v4`). Comandos executados no worktree
`t12-review-fixes`, com `/tmp/orbee-jobs/bin/python` para as dependências geo.

## Testes backend

```bash
cd /home/ghirsch/orca/workspaces/orbee.online/t12-review-fixes
/tmp/orbee-jobs/bin/python -m pytest backend/tests -q
```

Saída real: `95 passed, 36 warnings in 16.22s` — exit code 0.

## Build estático do frontend

```bash
cd frontend
VITE_V2_STATIC=1 npm run build
```

Saída real: `✓ built in 17.46s`; único aviso é o chunk de 1.802 kB acima do
limite de 500 kB, já existente. Exit code 0.

## SR v4 (top-5, janela 2026)

```bash
cd /home/ghirsch/orca/workspaces/orbee.online/t12-review-fixes
PYTHONPATH=backend /tmp/orbee-jobs/bin/python backend/jobs/build_sr.py \
  --basin taquari --version v4 --top-n 5
```

Saída real: `trechos SR: 5 (top-5 de 144)`, `janela SR:
2026-06-01..2026-08-31 (manifest.windows.regen)`, `OK: 5/5 PASS → .../v4/sr`.
Exit code 0. `sr_summary.json` registra a janela e o SHA dos pesos
`c895c7da8a8d…`.

## Validação v4

```bash
cd /home/ghirsch/orca/workspaces/orbee.online/t12-review-fixes
/tmp/orbee-jobs/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v4 \
  --out backend/data/basins/taquari/v4/validation.json \
  --fig v2_validation/evidencias/taquari_v4_sr_25m.png
```

Saída real: `FAIL: 456 checagens, 143 FAIL, 266 WARN`. Exit code 1 porque o
V7 (CBERS) falha no absoluto por desenho; a consistência V1–V6 + V8–V12 tem
309 checagens, 0 FAIL e 264 WARN (`PASS_WITH_WARNS`). O V4 tem 11/11 PASS e
o V6 confere o SHA dos pesos SR. O JSON publicado está em
`frontend/public/data/basins/taquari/v4/validation.json` e em
`v2_validation/evidencias/taquari_v4_validacao.json`.

## Diff v3→v4 versionado

```bash
cd /home/ghirsch/orca/workspaces/orbee.online/t12-review-fixes
/tmp/orbee-jobs/bin/python v2_validation/relatorio_v3_v4.py
```

Saída real: `rank 0.2676 top20 overlap 6`; regenerou
`v2_validation/evidencias/taquari_v3_v4_impacto.json`. Exit code 0.

## Gate advisory pstack

```bash
cd /home/ghirsch/orca/workspaces/orbee.online/t12-review-fixes
python3 tools/check-consumer.py --root . --config pstack-advisory.json \
  --base origin/main
```

O checker lê a política da base, encontra os requisitos `proof`, `review`,
`blast_radius` e `decisions` e valida o `review.json` com head
`9457fe665f7a`. A saída completa do run local está registrada abaixo e o
mesmo comando foi repetido após o commit dos artefatos.

```text
pstack-gate: head=3cb1c5917bef base=origin/main changed=1010 stateful=False risk=True local=False
pstack-gate: requisitos=proof, review, blast_radius, decisions
pstack-gate: artefatos=/home/ghirsch/orca/workspaces/orbee.online/t12-review-fixes/docs/pstack/metodologia-v4
pstack-gate: ok
```

Exit code 0. O run final usa a política da base e valida o review contra
`9457fe665f7a` (commit de código revisado); o head corrente é o commit dos
artefatos, permitido por `review_artifacts_paths`. O checker advisory não é
required check.

## Notas

- Nenhum push, merge ou deploy foi feito.
- v1–v3 não foram rebuildados.
- O `sr/` v4 fica só no payload estático para não duplicar 73 MB no backend;
  o `sr_summary.json` fica nos dois lados, como na v3.
