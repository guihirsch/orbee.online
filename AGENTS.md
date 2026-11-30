# orbee.online

## Agent skills

### Issue tracker

GitHub Issues in `guihirsch/orbee.online`, via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical labels, same strings as the roles (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Evidence gate (Atesto)

O domínio de aprovação está em `atesto-gate-paths.txt` (API v2,
`backend/services`/`core`, `backend/jobs`, `frontend/src/lib`,
`components/basin`, `Bacias.jsx` e `frontend/public/data`, deploy do Pages e
os arquivos do gate). PR que toca esse domínio exige `docs/atesto/<slug>/proof.json` +
`review.json`. O workflow roda em todo PR; para PR fora do domínio o check
`gate` passa sem evidência. O check `gate` é **required** na branch
protection da `main` e push direto é bloqueado: toda mudança entra por PR.

- Gere a prova com `atesto proof <slug> -- <comando>` e o review com
  `atesto review <slug> --head HEAD --verdict APPROVED --reviewer <nome>`
  (Atesto 0.3.1).
- O CI roda `atesto check --ci --base origin/main`; o job pós-merge revalida
  o squash com `--allow-squash` (tree-bound).
- Se a `main` andar depois da prova, rebase e rode proof/review de novo: o
  tree hash muda e o pós-merge acusa stale.
- Push direto na `main` que toca o domínio sem artefato falha no pós-merge;
  o caminho normal é PR (main deve ser PR-only).
- Evidência velha não vale: rode a prova depois do último commit de código.
