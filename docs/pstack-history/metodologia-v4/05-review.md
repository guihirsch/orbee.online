# Review — metodologia v4 (correções do code review)

Revisão do diff `origin/main 1bd4981d → 9457fe66` na branch
`feat/metodologia-v4`, com foco nos achados de Standards e Spec do review
anterior. O head revisado é `9457fe665f7a85cd9579cd3e5394f22898433d65`
(commit de código); este diretório `docs/pstack/` é o artefato de review
adicionado depois, permitido por `review_artifacts_paths`.

**Veredito:** APPROVED

## Escopo revisado

- `backend/app/services/confidence.py`, `bands.py`, `buffer_stats.py`,
  `reaches_service.py`, `s2_service.py`, `sensitivity.py`;
- `backend/jobs/build_basin.py`, `build_crosscheck.py`, `build_sr.py`,
  `refresh_sensitivity.py`, `validate_basin.py`;
- `frontend/src/pages/Bacias.jsx` e
  `frontend/src/components/basin/ReachPanel.jsx`;
- dados v4 publicados (reaches/validation/SR) e relatório v3→v4.

## Achados corrigidos

### 1. `valid_fraction` usava fallback `pos`/`pre` (MAJOR, C2)

O README promete a fração válida da janela `regen`, mas `confidence.py`
iterava `regen → pos → pre`. Agora `valid_fraction_from_stats` lê apenas
`regen`, o metadado `valid_fraction_window: regen` é publicado na regra e um
teste cobre a ausência de `frac_validos` em `regen`. O comportamento v1–v3
não muda porque esses artefatos publicam `frac_validos` em `regen`.

### 2. V12 não reconciliava `rank_stability` por trecho (MAJOR, C3)

O README dizia que o V12 falha se o `rank_stability` divergir, mas o gate só
checava faixa e contagem. O build e o `refresh_sensitivity.py` agora publicam
`rank_stability`, `rank_unstable` e `baseline_rank` em cada feature do
`reaches.geojson`; o V12 recomputa o relatório e compara os três campos por
id, além do resumo do `methods.json`. Testes cobrem o caminho feliz e um
`rank_stability` adulterado.

### 3. UI de versões antigas mostrava metodologia v4 (MAJOR, C4)

`formatWindows` caía em janelas hard-coded 2023/2026 e o painel sempre
renderizava baseline/confiança. Agora as janelas vêm de
`manifest.windows`/`methods.windows`; baseline, confiança e bandas relativas
só aparecem quando o payload declara os campos. A série do painel deriva dos
`stats_*` presentes (v1–v3: pré/pós/regen 2025; v4: baseline + regen 2026).
O branch morto de `preview` e os nomes `splitValidation`/`v16` foram
removidos.

### 4. Janela sem cena publicava zeros silenciosos (MAJOR, C5)

`build_basin` publicava `ndvi_mean=0`, frações 0 e `n_pixels_buffer=0` em
`S2NoScenes`, e o build seguia. Agora a janela recebe
`no_scenes`/`status: no_scenes` sem valores fabricados; o V2 falha se o
marcador aparecer ou se `n_cenas=0` vier sem status. Teste de contrato cobre
o artefato marcado.

### 5. SR v4 ausente (MAJOR, C1)

A v4 era `latest` sem `sr/`/`sr_summary.json`, enquanto a v3 publicava os
dois. `build_sr.py` passou a resolver a janela do `manifest.windows.regen`
(recusando o default 2025 para v4), rodou o top-5 na janela 2026 e publicou
5/5 PASS no payload estático. O V4 saiu de WARN para 11/11 PASS e o V6 passou
a conferir o SHA dos pesos.

### 6. Gate advisory sem artefatos pstack (MAJOR, C8)

O diff toca `backend/jobs/build_basin.py` e `frontend/src/pages/Bacias.jsx`,
que são `risk_paths`. Este diretório adiciona review, blast radius, prova e
decisões; o checker advisory foi executado contra `origin/main`.

## Smells corrigidos

- predicado único de baseline (`usable_baseline_stats`) usado por `score` e
  `confidence`;
- contagem de pixels e bbox calculados uma vez no serviço/build;
- `BAND_PERCENTILES` derivado de `BAND_SHARES` e cutoff ausente virou erro;
- `_retry` usa `isinstance` para erros não transitórios;
- `_pseudo_pixels` removido: bootstrap usa pixels reais ou o valor pontual;
- `apply_ci_downgrade` mantém o alvo Média e documenta a ambiguidade do
  story 11, com teste.

## Evidência

- `pytest backend/tests -q`: 95 passed.
- `VITE_V2_STATIC=1` build do frontend: concluído.
- `validate_basin.py --version v4`: 456 checagens, 143 FAIL (todos V7),
  266 WARN; consistência V1–V6 + V8–V12 com 0 FAIL.
- `build_sr.py --version v4 --top-n 5`: 5/5 PASS na janela 2026.
- `v2_validation/relatorio_v3_v4.py`: regenerou o diff v3→v4.

## Histórico

- 2026-11-29: revisão do head `9457fe66` após as correções; APPROVED.
