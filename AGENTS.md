# orbee.online

## Agent skills

### Issue tracker

GitHub Issues in `guihirsch/orbee.online`, via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical labels, same strings as the roles (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Evidence gate (Atesto)

PRs que tocam os paths do gate (`.github/workflows/atesto-gate.yml`: API v2,
`build_basin`, `apiV2.js`, `Bacias.jsx`, deploy do Pages e os arquivos do
próprio gate) exigem `docs/atesto/<slug>/proof.json` + `review.json`.

- Gere a prova com `atesto proof <slug> -- <comando>` e o review com
  `atesto review <slug> --head HEAD --verdict APPROVED --reviewer <nome>`
  (Atesto 0.3.1).
- O CI roda `atesto check --ci --base origin/main`; o job pós-merge revalida
  o squash com `--allow-squash` (tree-bound).
- Evidência velha não vale: rode a prova depois do último commit de código.
