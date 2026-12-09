# Teste 2 m do CBERS-4A nos cursos pequenos (10 trechos)

**Data:** 2026-12-08 · **Issue:** #39 · **Spec:** [`00-spec.md`](00-spec.md) ·
**Decisão:** [`geometria.md`](geometria.md) · **PoC:** [`poc-geometria-bcrs25.md`](poc-geometria-bcrs25.md) ·
**Artefatos:** `v2_validation/teste-2m-pequenos/`

Teste pré-registrado (spec v6, §9) do CBERS-4A/WPM pancromático de 2 m
(cena `CBERS_4A_WPM_20260719_207_150_L4`, 2026-07-19, CC BY 4.0 INPE/BDC)
em 10 cursos pequenos, para decidir se os pequenos ganham classe legal de
APP (30 m/50 m) ou se o escopo conservador continua valendo. Só satélite.
**Não altera** os números mergeados do PoC/regime (5×100 m; 5 pequenos sem
classe na máscara Sentinel-2 de 10 m; regime 140/4/0; APP devida
2534,95 ha e potencial 80,00 ha).

## Veredito

**O teste FALHOU: 0 de 10 trechos passaram (critério ≥ 8).** A decisão é
manter o escopo conservador: pequenos **sem classe APP**, buffer de 25 m
apenas exploratório e gargalos só acima de ~50 m. As causas são três,
todas medidas (não é um único ponto de falha):

1. **Nuvem na cena de 2026-07-19:** R08 Castelhano está sob cobertura
   total de nuvem (fração CMASK 1,000; 251/251 estações de cobertura
   excluídas) e R10 Estrela quase total (0,975; 201/201 excluídas). Em
   R07 Coqueiro, 80/201 estações foram excluídas e os três transectos de
   margem caíram sob sombra/nuvem difusa, sem leitura possível.
2. **Dossel florestal fechado nos 5 adicionais:** em R11–R15 nenhum fio
   d'água é distinguível no PAN nos transectos de 25/50/75% — a água está
   sob a copa. Não foram inventadas leituras: as 30 margens constam como
   “sem leitura” em `manual_margins.csv`.
3. **Máscara Otsu no corredor de 150 m classifica cobertura escura, não
   água**, onde o entorno é floresta/mosaico urbano: em R09 (céu limpo) a
   borda da máscara ficou a 85–150 m da margem lida (erro mediano
   85,8 m), e as larguras medianas de R07/R11/R14/R15 (145–300 m) são a
   largura da mancha de floresta/sombra dentro do corredor — são
   reportadas como o resultado do procedimento congelado, não como
   largura de canal. Nem no melhor caso (R06 Boa Vista, céu limpo e
   pastagem) o critério fecha: cobertura 100% e largura mediana
   plausível (36,9 m), mas erro de margem mediano 10,0 m e p90 18,8 m
   (p90 ≥ 15 m reprova).

![Figura do teste](../../v2_validation/teste-2m-pequenos/figura_teste_2m_pequenos.png)

*Figura: máscara PAN 2 m (azul), linha BCRS25 (amarelo) e margens lidas
manualmente às cegas (estrelas vermelhas, só R06 e R09). Inclui um
obrigatório (R06, R07, R08, R09, R10), adicionais (R11–R15) e trechos
que falharam por cada uma das três causas.*

## 1. Lista congelada (antes de qualquer máscara)

Registrada no item #39 antes da geração das máscaras; regra e lista em
`lista_congelada.csv/.json`, geometrias em `reaches_teste2m_input.gpkg`
(script `select_reaches.py`).

- **Obrigatórios (PoC):** R06 Arroio Boa Vista, R07 Arroio Coqueiro,
  R08 Arroio Castelhano, R09 Arroio da Seca, R10 Arroio Estrela.
- **Adicionais determinísticos:** segmentos BCRS25
  `Trecho_Drenagem_Ordem` de ordem Strahler 1–2, ≥ 1 km, dentro do
  polígono efetivo da cena PAN (STAC BDC), sem interseção com o buffer
  de 100 m de R06–R10; preferência Permanente/Temporário (Base Hídrica,
  amostragem a cada 10 m como no item de regime); ordenação final por
  regime e id estável crescente (fid do shapefile; nunca o nome).
  Contagens: 43.062 na bbox da pegada → 32.055 ordem 1–2 → 4.734 ≥ 1 km
  → 3.117 na pegada → 3.116 sem sobrepor o PoC. A varredura dos 3.116
  encontrou **zero** candidatos Permanente/Temporário (consistente com a
  NT DRHS 001/2023: ordem 1–2 = `Desconhecido`); a preferência não
  selecionou ninguém e valem os primeiros ids estáveis sem nuvem densa
  (fração CMASK ≤ 50%; 1.319 candidatos com nuvem densa registrados).
- Substituição só por nuvem densa documentada — nunca por máscara ruim
  (nenhum trecho foi substituído por resultado de máscara).

| id | origem | fid Ordem | nome | ordem | comp. (m) | regime | nuvem CMASK |
|---|---|---:|---|---:|---:|---|---:|
| R06 | poc | — | Arroio Boa Vista | 6 | 2000 | permanente_ou_temporario | 0,000 |
| R07 | poc | — | Arroio Coqueiro | 5 | 2000 | permanente_ou_temporario | 0,358 |
| R08 | poc | — | Arroio Castelhano | 6 | 2500 | permanente_ou_temporario | 1,000 |
| R09 | poc | — | Arroio da Seca | 5 | 2000 | permanente_ou_temporario | 0,000 |
| R10 | poc | — | Arroio Estrela | 5 | 2000 | permanente_ou_temporario | 0,975 |
| R11 | adicional | 568 | — | 1 | 1230 | desconhecido | 0,000 |
| R12 | adicional | 595 | — | 1 | 1147 | desconhecido | 0,000 |
| R13 | adicional | 607 | — | 1 | 1456 | desconhecido | 0,000 |
| R14 | adicional | 620 | — | 2 | 1004 | desconhecido | 0,000 |
| R15 | adicional | 632 | — | 2 | 1332 | desconhecido | 0,000 |

Ordem dos obrigatórios: maioria ponderada por comprimento das
interseções com `Trecho_Drenagem_Ordem` (share 1,0 nos cinco).

## 2. Método (congelado antes das máscaras)

Reproduzível em `v2_validation/teste-2m-pequenos/build_teste2m.py`
(o script lê as janelas PAN locais `<id>.npy/.json` de `--pan-dir` ou
baixa a janela que faltar de `--pan-url`; raster grande não versionado).

- **Máscara:** Otsu por trecho sobre os pixels PAN (DN > 0; DN 0 é
  nodata declarado) dentro de `linha.buffer(150 m)`; água = DN < limiar;
  fechamento disco-2 e abertura disco-1 (como em
  `build_poc.py:otsu_pan_water`); mantidos os componentes que
  intersectam `linha.buffer(60 m)` (corredor de seleção dos pequenos no
  PoC); buracos preenchidos; recorte a 150 m. Mesmo procedimento nos
  10, sem ajuste de limiar por trecho. Limiares: 137,7–218,5 DN
  (R08 sob nuvem: 677,4).
- **Nuvem/sombra:** CMASK da cena MUX `CBERS_4A_MUX_20260719_207_150_L4`
  (mesma data; 0 = fora da cena, 127 = limpo, 255 = nuvem — conferido
  contra a banda MUX B6: medianas 898 × 3164 DN). Estação/perfil com
  ≥ 50% de amostras 255 no perfil perpendicular (±75 m) é excluído,
  contado à parte e sai do denominador.
- **Cobertura:** amostras a cada 10 m; coberta se o ponto cai no
  polígono expandido em 20 m (erro admissível PEC-C da linha). A fração
  sem tolerância também é gravada no CSV.
- **Largura:** perfis perpendiculares a cada 25 m; largura do segmento
  de água mais próximo da estação (≤ 40 m). Mediana/p10/p90.
- **Erro de margem:** transectos a 25/50/75%, lidos no PAN **sem a
  máscara por cima** (`--render-margin-crops` gera os recortes cegos;
  leituras em `manual_margins.csv`, com `obs` por lado) e comparados
  com a borda da máscara no mesmo perfil. Onde a margem não é legível
  (nuvem ou dossel), a leitura é vazia — nenhum valor inventado.
- **Critério (pré-registrado, sem mover a trave):** trecho passa com
  cobertura ≥ 80%, erro mediano < 10 m e p90 < 15 m; teste passa com
  ≥ 8/10. Secundário: faixa 40–60 m discutida abaixo.

## 3. Tabela dos 10

| id | nome | ordem | regime | cov. % (n; excl.) | largura med/p10/p90 (m) | n | erro med/p90 (m) | passou |
|---|---|---:|---|---:|---|---:|---:|---|
| R06 | Arroio Boa Vista | 6 | permanente_ou_temporario | 100,0 (201; 0) | 36,9 / 26,2 / 73,6 | 81 | 10,0 / 18,8 | não — p90 ≥ 15 |
| R07 | Arroio Coqueiro | 5 | permanente_ou_temporario | 100,0 (121; 80) | 299,7 / 237,0 / 300,0 | 48 | — (sem leitura) | não |
| R08 | Arroio Castelhano | 6 | permanente_ou_temporario | 0,0 (0; 251) | — | 0 | — | não — nuvem total |
| R09 | Arroio da Seca | 5 | permanente_ou_temporario | 100,0 (201; 0) | 186,7 / 17,2 / 299,8 | 81 | 85,8 / 144,2 | não — erro de margem |
| R10 | Arroio Estrela | 5 | permanente_ou_temporario | 0,0 (0; 201) | — | 0 | — | não — nuvem total |
| R11 | — | 1 | desconhecido | 100,0 (124; 0) | 174,5 / 15,3 / 228,3 | 50 | — (sem leitura) | não — dossel |
| R12 | — | 1 | desconhecido | 96,5 (115; 0) | 58,0 / 7,7 / 167,3 | 43 | — (sem leitura) | não — dossel |
| R13 | — | 1 | desconhecido | 100,0 (146; 0) | 39,1 / 1,1 / 154,4 | 58 | — (sem leitura) | não — dossel |
| R14 | — | 2 | desconhecido | 100,0 (101; 0) | 144,3 / 8,4 / 175,2 | 41 | — (sem leitura) | não — dossel |
| R15 | — | 2 | desconhecido | 100,0 (134; 0) | 174,7 / 56,1 / 300,0 | 54 | — (sem leitura) | não — dossel |

Cena PAN `CBERS_4A_WPM_20260719_207_150_L4`, data 2026-07-19, URL no
JSON de saída. Larguras de R07/R09/R11–R15 são a largura da mancha
escura classificada como água (floresta/sombra/nuvem), reportadas para
não esconder o resultado do procedimento; **não são larguras de canal**
e não sustentam classe legal alguma (ver §4).

**Faixa secundária 40–60 m:** pelas medianas da máscara, 1 trecho
(R12, 58,0 m) cai em 40–60 m. Como as medianas dos trechos florestados
medem mancha de cobertura e não canal, a contagem não resolve a faixa
40–60 m onde 50 m ↔ 100 m muda a área — a pendência continua aberta
(leitura de campo ou outra fonte, §9 da spec).

## 4. Decisão

O teste **falhou** (0/10 < 8). Vale o ramo de falha da spec:

- Pequenos **sem classe APP**; buffer de 25 m apenas exploratório
  (não legal); gargalos só acima de ~50 m.
- Os números mergeados não mudam: PoC 5×100 m + 5 sem classe (máscara
  S2 10 m), regime 140/4/0, APP devida 2534,95 ha e potencial 80,00 ha.
- A Fase 1 dos 500 **não** inclui pequenos com classe legal por largura
  medida no PAN 2 m. Validação de campo segue opcional/futura para
  resolver a faixa 40–60 m (spec §9) — não é pré-requisito deste teste,
  que é só satélite, mas é o único caminho restante para classe nos
  pequenos sob dossel.

Leitura complementar: o PAN 2 m **funciona onde o canal está aberto**
(R06: cobertura contínua e largura plausível), mas falha como fonte
geral de máscara para os pequenos desta amostra — nuvem na cena escolhida
derruba R08/R10 (≈100% CMASK) e R07 parcialmente, e o dossel fecha os
cinco adicionais. Uma nova tentativa exigiria outra cena sem nuvem e
outro desenho de amostra (p. ex. cursos em área aberta); não foi feita
porque o protocolo pré-registrado fixa a cena 207_150 de 2026-07-19 e
proíbe trocar trecho por máscara ruim.

## 5. Pendências registradas (sem recalcular APP)

- **Cobertura dos 144:** 25 segmentos nomeados `Rio Taquari` fora dos
  144 trechos da v4 (11,02 km; 19 Permanente/Temporário e 6
  Desconhecido/2,84 km) — já registrados na spec §9 e no PoC §6.5; nada
  recalculado aqui.
- **Desconhecidos do regime (4):** `reach_6a888cfc28`,
  `reach_42e089c6ad`, `reach_8925310867`, `reach_344a2809b6`
  (APP potencial 80,00 ha; pendência de estudo/campo, IN SEMA 06/2026).
- **Licença da Base Hídrica** (`Trecho_drenagem_IN_SEMA_06_2026`):
  reverificada em 2026-12-08 — a metadata do serviço continua **sem**
  `licenseInfo`. Mantido o tratamento atual: uso não comercial com
  crédito, sem redistribuir a camada bruta, sem afirmar CC em
  `CREDITOS.md`/spec (ver `CREDITOS.md`).

## 6. Arquivos

- `select_reaches.py` — seleção determinística e lista congelada.
- `build_teste2m.py` — máscara/medições (`--render-margin-crops` para
  os recortes cegos de margem).
- `manual_margins.csv` — leituras cegas (vazias onde não legível).
- `teste_2m_pequenos.csv` (por trecho), `teste_2m_pequenos_transectos.csv`
  (por perfil/transecto), `teste_2m_pequenos.gpkg` (reaches, channel,
  margin_points, margin_profiles), `teste_2m_pequenos.json` (cena,
  limiares, CMASK, critério, veredito), `figura_teste_2m_pequenos.png`.
- `verify_teste2m.py` — verificação read-only (evidência Atesto):
  confere lista congelada × CSV, critério recomputado, veredito,
  ausência de raster versionado e que PoC/regime mergeados não mudaram.
