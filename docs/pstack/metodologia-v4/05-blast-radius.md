# Blast radius — metodologia v4 (correções do review)

O diff revisado toca `risk_paths` da política pstack:
`backend/jobs/build_basin.py` (gera score, banda e metodologia publicados) e
`frontend/src/pages/Bacias.jsx` (página principal do portal). Também altera
serviços puros, jobs offline, payload v4 e o relatório.

## Superfícies afetadas

| Superfície | Risco | Mitigação |
|---|---|---|
| `build_basin.py` | score/banda/CI publicados e janelas sem cena | testes sintéticos de contrato (`test_build_v4_contract.py`), V1–V3 e V12 sobre o artefato real |
| `Bacias.jsx` / `ReachPanel.jsx` | versões antigas e v4 no mesmo componente | janelas/confiança/bandas condicionais ao payload; build estático verde |
| `confidence.py` / `bands.py` | rótulo de confiança e rebaixamento por CI | testes de regra, bootstrap e cutoff ausente; V10/V11 no artefato |
| `s2_service.py` / `buffer_stats.py` | máscara, contagem de pixels e bbox | testes puros de máscara e buffer; V8 compara `n_pixels_buffer`/`frac_validos` |
| `validate_basin.py` | veredito de consistência e V7 separado | validação real executada; consistência com 0 FAIL e V7 FAIL explícito |
| `build_sr.py` | janela do SR e tamanho do payload | janela lida do manifest; 5/5 PASS; SR só no payload estático |
| `reaches.geojson` v4 | três campos aditivos por trecho | ids/geometrias/score preservados; V1 reexecuta o score |
| relatório e evidências | números e diff v3→v4 | gerador versionado em `v2_validation/relatorio_v3_v4.py` |

## Dados preservados

- v1, v2 e v3 não foram rebuildados nem reescritos.
- `basins.json` continua `latest: v4`, sem `preview`.
- O `reaches.geojson` v4 recebeu apenas `rank_stability`, `rank_unstable` e
  `baseline_rank`; score, banda, componentes e stats não mudaram.
- O `validation.json` v4 foi regerado com SR e V12 reconciliado; o veredito
  global continua FAIL por causa do V7 absoluto.

## O que pode quebrar fora do repo

- Consumidores do `reaches.geojson` que validem schema fechado precisam
  aceitar os três campos aditivos; o contrato v2 é aditivo.
- `sr/` v4 adiciona cerca de 73 MB ao payload estático, o mesmo padrão da v3.
- `valid_fraction` agora é 0 quando `regen` não publica o campo; o rótulo
  `low` é o fallback conservador, não um valor de `pos`/`pre`.
- Nenhuma migração, deploy ou push foi executado.
