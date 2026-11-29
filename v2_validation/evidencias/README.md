# Evidências da sessão Colab (Fase 0, 2026-09-06)

- `ndvi10m_series_colab.png` — série NDVI 10 m (pre/pos/regen), saída da Célula 3.
- `gates_intermediario_celula6.json` — gates após a Célula 6 **antes** do SR
  (só G5 PASS; G1–G3 aguardavam a Célula 4). Preservado como intermediário.
- `gates_final.json` — **veredito final transcrito da sessão** (G1/G2/G3 PASS
  após as Células 4c/4d/4e/4f-fix; ver `../README.md`). Transcrito porque o
  download do `gates.json` final não foi feito antes do fim da sessão.

Pendente (não resgatado): nada — resgate completo em 2026-09-06.

## Validação do build Taquari v1 (Lajeado/RS, 2026-09-24)

- `taquari_v1_validacao.json` — bateria V1–V6 (`backend/jobs/validate_basin.py`, só leitura):
  **PASS_WITH_WARNS, 31 checagens, 0 FAIL, 14 WARN**. Score/banda/componentes
  reexecutados nos 6 trechos, summary/manifest reconciliados, geometrias ~500 m
  com centroides no piloto, IDs estáveis reproduzidos, intervalos S2 íntegros,
  direção pre→pos→regen coerente com pós-enchente, tiles íntegros em disco,
  SHA dos pesos confere (`c895c7da…`). WARNs documentados: `pos` com 2 cenas
  (< top_n=3), `length_m`/centroide não publicados, ordens não-sequenciais
  (várias linhas OSM), IDs das cenas STAC não registrados, 0,05% dos pixels SR
  fora de [-1,1]. Limite: sem verdade de campo, veredito máximo = consistente +
  plausível + fiel (escore é prospecção, não diagnóstico).
- `taquari_sr_25m.png` — NDVI 10 m (coarsened) vs SR 2,5 m nos 3 trechos PASS
  (G1/G2): corredor do rio nítido, sem artefato de retalho.

## Fase A — crosscheck S2 × CBERS-4A (2026-09-24, segunda opinião)

- `taquari_crosscheck.json` — NDVI WPM-8 m (INPE STAC, janela regen,
  `backend/jobs/build_crosscheck.py`) vs S2 publicado, por trecho, com os IDs
  das cenas WPM usadas. Viés sistemático S2−CBERS ≈ −0,11 (DN sem correção
  atmosférica; causa conhecida e documentada), Spearman da ordenação 0,429
  (n=6, inconclusivo).
- `taquari_cbers_x_s2.png` — barras S2×CBERS por trecho + dispersão (y=x):
  offset sistemático visível, mesma direção nos 6 trechos.
- `taquari_v1_validacao.json` (atualizado) — bateria V1–**V7**: o V7 registra
  3 FAIL + 3 WARN no acordo absoluto inter-sensores; V1–V6 seguem íntegros.
  Veredito global honesto: **FAIL localizado no V7** — os valores absolutos
  entre sensores divergem por calibração; a ordenação é inconclusiva com n=6.
  Decisão: campo, não mais pixel.

## Expansão Tier 1 — Taquari v2 (18 trechos, 2026-09-24)

- Piloto ampliado Lajeado–Estrela–Arroio do Meio (`--sample 18` N→S sobre
  144 trechos OSM; `--river taquari`); 10 Alta + 8 Média, score médio 0,42.
- `taquari_v2_validacao.json` — bateria V1–V7: **67 checagens, 14 FAIL
  (todos no V7, acordo absoluto S2×CBERS), 31 WARN**; V1–V6 íntegros
  (scores reexecutados por id, geometrias, janelas, tiles, SHA).
- `taquari_v2_crosscheck.json` — CBERS WPM nos 18 trechos (com triagem de
  nuvens e backoff 429): viés sistemático S2−CBERS ≈ −0,14, **Spearman da
  ordenação 0,70** (moderado, melhor que v1) — ranking parcialmente robusto,
  absolutos não comparáveis (DN sem correção atmosférica).
- `taquari_v2_sr_25m.png` (SR 5/5 PASS G1/G2) e `taquari_v2_cbers_x_s2.png`.

## v4 — crosscheck CBERS-4A na janela 2026 (2026-11-28)

- `taquari_v4_cbers_x_s2.png` — barras S2×CBERS por trecho (144) + dispersão
  (y=x), janela 2026-06..2026-08, ambos recortados pelo buffer de 200 m. O
  offset DN-vs-reflectância é visível e sistemático.
- `crosscheck.json` da v4 (backend e payload estático) — **144/144 trechos**,
  janela `regen` 2026-06-01..2026-08-31 lida do manifest (a mesma do score),
  máscara `rasterized_buffer_polygon` (buffer 200 m), com os IDs WPM por
  trecho. **0 PASS / 1 WARN / 143 FAIL absolutos**; Spearman 0,226 (ordenação
  fraca, inconclusiva); viés mediano S2−CBERS −0,2441.
- Disponibilidade 2026: 4 cenas CBERS-4A/WPM na bacia; 130 trechos com 1 cena
  e 14 com 2 (composição mediana do que existe na janela). **Não houve
  fallback para 2025**; o job falharia com WARN explícito se não houvesse cena
  2026.
- `taquari_v4_validacao.json` — bateria final **V1–V12 publicada**
  (`backend/jobs/validate_basin.py`, só leitura): **446 checagens, 143 FAIL
  (todos no V7 por trecho), 268 WARN; veredito global FAIL**. O documento
  separa `verdicts.consistency` (V1–V6 + V8–V12: **299 checagens, 0 FAIL,
  266 WARN → PASS_WITH_WARNS**) de `verdicts.crosscheck_v7` (**147 checagens,
  143 FAIL, 2 WARN → FAIL**). V1/V3/V8/V9/V10/V11/V12 sem FAIL; V2 tem 262
  WARN de `n_cenas`/`frac_validos` baixos; V4 WARN por ausência de SR na v4;
  V5 WARN de ordens não-sequenciais; V6 WARN de proveniência. O V7 registra
  PASS na janela 2026 e na cobertura 144/144, WARN na ordenação (Spearman
  0.226 < 0.5) e os 143 FAIL absolutos — DN sem correção atmosférica domina
  o absoluto; o crosscheck não é prova de acurácia.
- `taquari_v3_v4_impacto.json` — diff machine-readable dos 144 trechos
  (score/rank/banda/confiança/estabilidade), com resumo de migração de
  bandas, contadores de confiança e o V7. A média do escore vai de 0.4266
  (v3) para 0.5220 (v4); Spearman entre versões 0.2676 e apenas 6/20 trechos
  do top-20 em comum.
- `../relatorio_v3_v4.md` — relatório narrativo v3→v4 com o top-20, a
  distribuição **140 low / 1 medium / 3 high** (e por que o corte de
  `valid_fraction` 0.60 precisa de recalibração) e o **V7 2026 com 0 PASS /
  1 WARN / 143 FAIL absolutos e Spearman 0.226**, sem maquiar.
- Checkpoint/resume em `.agents-local/crosscheck_taquari_v4_2026.jsonl`
  (23,4 min, sem 429 persistente); retomada recusa janela diferente.

## Sessão completa do Colab (canônica)

- `fase0_sessao_colab.ipynb` — notebook executado, 28 células (14 de código,
  todas com outputs): Células 0–6 + 4b/4c/4d/4e/4f-fix (correção do bug de
  borda do `predict_large`, máscara válida do NDVI-SR, correção de CRS na
  amostragem dos pontos). Este arquivo substitui `../fase0_ndvi_sr_validacao.ipynb`
  como registro fiel do que rodou; o da raiz segue como template limpo.
- `ndvi_sr_25m.png` — histograma + mapa NDVI 2,5 m da Célula 4d (1440×480).
