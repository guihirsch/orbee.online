# PoC — geometria do canal e classe de APP (BCRS25)

**Data:** 2026-12-07 · **Branch:** `guihirsch/poc-geometria-bcrs25` ·
**Spec:** [`00-spec.md`](00-spec.md) · **Issue guarda-chuva:** #31 ·
**Status:** PoC concluído; nada publicado, mergeado ou deployado.

Este relatório executa o escopo de `/home/ghirsch/OpenBot/Shared/orbee-poc/escopo-poc.md`:
10 trechos (5 principais, 5 pequenos), máscara de água no Sentinel-2/CBERS,
polígono do canal, largura medida, classe de APP do art. 4º, buffer pelas duas
margens e validação da margem com CBERS-4A pancromático 2 m em 3 pontos.
A base de hidrografia é a **BCRS25**; `larguraMed` e o “30 m fixo” não foram
usados para classe.

## 1. Resultado em uma página

| # | Trecho | Tipo | Largura medida (mediana) | p10–p90 | Classe APP | Status |
|---|---|---|---:|---:|---:|---|
| R01 | Rio Taquari — Lajeado | principal | **188,7 m** | 56,9–280,0 | **100 m** | estável |
| R02 | Rio Taquari — médio | principal | **145,6 m** | 88,5–184,4 | **100 m** | estável |
| R03 | Rio das Antas | principal | **116,6 m** | 72,1–144,2 | **100 m** | estável |
| R04 | Rio Forqueta | principal | **72,1 m** | 44,7–100,0 | **100 m** | estável |
| R05 | Rio Taquari — Bom Retiro do Sul | principal | **188,7 m** | 82,5–226,3 | **100 m** | estável |
| R06 | Arroio Jacaré — trecho 1 | pequeno | **40,0 m** | 20,0–44,7 | **50 m** | estável |
| R07 | Arroio Forquetinha — trecho 1 | pequeno | **28,3 m** | 20,0–44,7 | **50 m** | estável |
| R08 | Arroio Jacaré — trecho 2 | pequeno | **28,3 m** | 28,3–44,7 | **50 m** | estável |
| R09 | Arroio Forquetinha — trecho 2 | pequeno | **40,0 m** | 20,0–40,0 | **50 m** | estável |
| R10 | Arroio Forquetinha — trecho 3 | pequeno | **28,3 m** | 20,0–28,3 | **50 m** | parcial |

Os 5 principais ficaram na classe de **100 m** (largura 72–189 m). Os 5
pequenos ficaram na classe de **50 m** (largura 28–40 m). **Nenhum trecho usou
30 m.** O `larguraMed` da BCRS25 (623 m no Taquari) foi ignorado: é planície/
espelho d'água, não calha.

### Validação com PAN CBERS-4A 2 m

| Ponto | Trecho | Largura | n perfis | Mediana | Média | p90 | Máximo | Aceite |
|---|---|---|---:|---:|---:|---:|---:|---|
| V01 | R01 — Taquari/Lajeado (principal) | 188,7 m | 12 | **6,0 m** | 7,2 m | 13,2 m | **15,1 m** | mediana/média/p90 < 15; máximo 0,1 m acima |
| V02 | R04 — Forqueta (médio) | 72,1 m | 12 | **9,1 m** | 8,7 m | 16,5 m | **17,0 m** | mediana/média < 15; p90/máximo acima |
| V03 | R06 — Jacaré (pequeno) | 40,0 m | 6 | **15,1 m** | 20,9 m | 40,5 m | **41,4 m** | **falha** |
| V04* | R09 — Forquetinha 2 (pequeno, extra) | 40,0 m | 8 | **42,9 m** | 43,5 m | 46,9 m | **47,8 m** | **falha** |

\* V04 é um teste extra de um segundo pequeno (R09), fora dos 3 pontos
principais; confirma que a falha não é exclusiva do Jacaré.

**Leitura do aceite (< 15 m):** o erro representativo (mediana/média) fica
dentro de 15 m nos dois canais maiores; o pior perfil do Forqueta chega a
17,0 m e os pequenos falham (R06: mediana 15,1 m, máximo 41,4 m, 6 perfis;
R09: mediana 42,9 m, máximo 47,8 m, 8 perfis). O aceite **não** é declarado
cumprido no máximo para nenhum ponto; nos pequenos, nem a mediana passa. A
decisão conservadora da seção 6 é adotada.

![Figura do PoC](../../v2_validation/poc-geometria-bcrs25/figura_poc_geometria_bcrs25.png)

*Figura: 10 trechos, polígono do canal (azul), buffer da classe nas duas
margens (verde), linha BCRS25 (amarelo) e os 3 pontos de validação PAN
principais (estrela: R01, R04 e R06). O teste extra R09 está no JSON/CSV.*

## 2. Dados e fontes

| Dado | Versão / data | Resolução | Licença | Papel |
|---|---|---|---|---|
| BCRS25 — `Trecho_Drenagem` | v1.0, 2018 (arquivo de 2018-04) | 1:25.000 (RapidEye 5 m, 2011–2014) | Termo de Compromisso de Uso SEMA-RS; crédito obrigatório; vedada comercialização sem autorização | linha e nome do rio; seleção dos trechos |
| Sentinel-2 L2A | 2026-08-01 | 10 m | Copernicus (acesso livre) | máscara de água e polígono do canal |
| CBERS-4A/WPM L4-DN — PAN | 2026-07-19 | 2 m | CC BY 4.0 (INPE BDC) | validação da margem |
| CBERS-4A/MUX L4-SR | 2026-07-19 (207_150) | 8 m | CC BY 4.0 (INPE BDC) | avaliado; 48,2% de nuvem, não usado na máscara |

**URLs e IDs**

- BCRS25: `http://ww2.fepam.rs.gov.br/bcrs25/Secao_1_Hidrografia.zip`
  (documentação: `Documentacao_Tecnica%20_v01_20180810.pdf`; camada
  `Trecho_Drenagem`; SIRGAS 2000; PEC classe C, erro médio 20 m).
- S2: Microsoft Planetary Computer STAC, coleção `sentinel-2-l2a`, cenas
  `S2A_MSIL2A_20260801T133241_R081_T22JDN_20260802T003114` (0,66% nuvem) e
  `S2A_MSIL2A_20260801T133241_R081_T22JCN_20260802T003114` (4,73% nuvem).
  As cenas usadas por trecho estão em `poc_geometria_bcrs25.json`.
- CBERS-4A/WPM PAN: INPE BDC STAC, coleção `CB4A-WPM-L4-DN-1`, cena
  `CBERS_4A_WPM_20260719_207_150_L4`, banda `BAND0`, EPSG:32722,
  `https://data.inpe.br/bdc/data/CB4A-WPM-L4-DN/2026_07/CBERS_4A_WPM_RAW_2026_07_19.13_02_04_ETC2/207_150_0/4_BC_UTM_WGS84/CBERS_4A_WPM_20260719_207_150_L4_BAND0.tif`.
- CBERS-4A/MUX L4-SR: coleção `CB4A-MUX-L4-SR-1`, cena
  `CBERS_4A_MUX_20260719_207_150_L4` (48,2% de nuvem). A cena seca de
  2026-09-24 (206_151) tem 2,4% de nuvem, mas cobre só o setor leste; não
  cobre Lajeado/Forqueta. Por isso a máscara primária é o S2.

**Licença da BCRS25.** O portal `dados.rs.gov.br` declara “licença não
especificada” e anexa o Termo de Compromisso de Uso da SEMA-RS: uso permitido
em projetos, vedada locação/comercialização sem autorização expressa e
crédito obrigatório à SEMA-RS. Não é CC. Antes de redistribuir a base ou
derivados em produto público, confirmar com o time.

**Escala e acurácia.** A BCRS25 é 1:25.000, PEC classe C (erro médio admitido
20 m). A linha foi extraída de RapidEye 5 m (mosaicos de 2013). Ela pode
seguir a margem, não o eixo — visível no R01, onde a linha amarela corre na
margem sul do Taquari.

## 3. Método

### 3.1 Seleção dos 10 trechos

Foram usados os 4 trechos-âncora já medidos (Taquari em Lajeado, Taquari
médio, Antas e Forqueta) e mais 6 trechos. Cada trecho é um segmento contínuo
de 2 ou 4 km da linha BCRS25 do rio nomeado, centrado em um ponto escolhido
para ter água e margem visíveis na cena S2. A seleção não usa `larguraMed`
para decidir principal/pequeno: o tipo é definido pela **largura medida**.

Os 5 pequenos foram os únicos que produziram polígono contínuo com o limiar
fixo: Jacaré (2 trechos) e Forquetinha (3 trechos, um parcial). Outros
candidatos foram testados e rejeitados:

| Candidato pequeno | Resultado | Motivo |
|---|---|---|
| Arroio Boa Vista | rejeitado | polígono de lagoa/espelho, não acompanha a linha; cobertura 0,25 |
| Arroio Coqueiro | rejeitado | idem; cobertura 0,04 |
| Arroio Castelhano | rejeitado | sem água contínua; sob dossel |
| Arroio Estrela | rejeitado | sem sinal de água no S2 |
| Arroio da Seca | rejeitado | 0,23 ha, 9 perfis; suporte baixo |
| Arroio Sampaio | rejeitado como pequeno | mediana 50,6 m > 50 m (classe 100 m) |
| Arroio Capivara | rejeitado como pequeno | mediana 56,6 m (classe 100 m) |
| Arroio Bonito | rejeitado como pequeno | mediana 84,9 m (classe 100 m) |

Isso é um resultado do PoC, não uma amostra aleatória: o S2 10 m só resolve
de forma contínua 2 arroios distintos na cena seca. Para completar os 5
pequenos, foram usados 2 trechos adicionais do Jacaré e 3 do Forquetinha
(um parcial). A limitação está declarada na seção 6.

### 3.2 Máscara de água e polígono

- S2 L2A 10 m, composição mediana das cenas de 2026-08-01, com `SCL` válida
  em {4,5,6,7} (vegetação, solo exposto, água, não classificado). Nuvem,
  sombra e snow são mascarados antes da mediana.
- `MNDWI = (B03−B11)/(B03+B11) > 0` **ou** `NDWI = (B03−B08)/(B03+B08) > 0,05`.
  O MNDWI separa melhor a água turva do Taquari (mediana 0,23 na água vs
  −0,29 na vegetação); o NDWI entra como complemento. Limiar único para os
  10 trechos.
- Fechamento/abertura de 1 pixel; componentes < 0,1 ha removidos; mantidos
  os componentes que intersectam o corredor de 100 m (principal) ou 60 m
  (pequeno); buracos preenchidos; recorte a 350 m/150 m do trecho.
- Polígono único por trecho (Polygon ou MultiPolygon). A linha BCRS25 não é
  o eixo do polígono.

### 3.3 Largura

`largura = 2 × distância medial` no polígono rasterizado em 10 m, amostrada
no esqueleto; exclui 60 m nas extremidades; mediana, média, p10, p90, mínimo,
máximo e `n`. `área / comprimento` é a conferência. Em R01 a mediana é 188,7 m
e a área/comprimento 271,8 m: a diferença é a seção larga/confluência
(p90 280 m), não a calha típica.

### 3.4 Classe e buffer

Classe pela mediana, tabela do art. 4º, I, limite exato para a classe maior.
Buffer = `polígono_do_canal.buffer(classe)`, sem linha central e sem 30 m
fixo. `buffer_left/right` = `buffer − canal`, dividido pela linha de centro
do polígono (deslocada da linha BCRS25). Todos os 10 trechos tiveram divisão
`centerline`.

### 3.5 Validação PAN 2 m

Para cada ponto: janela PAN de 2 km (R01: 2,4 km) em EPSG:32722, máscara de
água por **Otsu local** nos pixels a até 40 m do polígono S2, fechamento/
abertura, componente com maior sobreposição ao polígono S2. Em seguida,
perfis perpendiculares à linha de centro do polígono S2 a cada 50 m; a
distância até a borda S2 e até a borda PAN é medida dos dois lados; o erro é
`|d_S2 − d_PAN|`. O ponto reportado é o centro de um segmento de 300 m com
margem nítida e sem confluência/ilha; R01 e R04 têm 12 perfis (6 por lado),
R06 tem 6 (3 por lado). A janela PAN e o ponto estão em `build_poc.py`
(`PAN_WINDOWS`).

## 4. Resultados por trecho

| # | Arquivo / camada | Comprimento | Área do canal | Cobertura | n perfis | Split |
|---|---|---:|---:|---:|---:|---|
| R01 | Taquari/Lajeado | 4,0 km | 108,72 ha | 1,00 | 562 | centerline |
| R02 | Taquari/médio | 4,0 km | 74,42 ha | 1,00 | 449 | centerline |
| R03 | Antas | 4,0 km | 60,60 ha | 1,00 | 476 | centerline |
| R04 | Forqueta | 4,0 km | 35,60 ha | 1,00 | 461 | centerline |
| R05 | Taquari/Bom Retiro | 4,0 km | 96,31 ha | 1,00 | 479 | centerline |
| R06 | Jacaré 1 | 2,0 km | 7,21 ha | 1,00 | 176 | centerline |
| R07 | Forquetinha 1 | 2,0 km | 5,46 ha | 0,92 | 127 | centerline |
| R08 | Jacaré 2 | 2,0 km | 5,86 ha | 0,93 | 151 | centerline |
| R09 | Forquetinha 2 | 2,0 km | 2,40 ha | 0,64 | 75 | centerline |
| R10 | Forquetinha 3 | 2,0 km | 0,76 ha | 0,31 | 31 | centerline |

`cobertura` = fração do comprimento da linha BCRS25 a até 50 m do polígono
detectado. R10 é o único `parcial` (0,31); R09 tem 0,64 e os demais ≥ 0,92.

### 4.1 Sobre a linha BCRS25

No R01 a linha corre sobre a margem sul do Taquari (figura). Se o buffer
fosse `largura/2 + faixa` a partir da linha, a faixa sul ficaria deslocada
para dentro do canal e a norte, para fora. O buffer do polígono evita esse
viés; a linha serve só para selecionar o trecho e orientar a divisão
esquerda/direita. O mesmo padrão aparece no Antas, como já registrado no
contexto do escopo.

### 4.2 Largura vs `larguraMed`

| Trecho | `larguraMed` BCRS25 | Largura medida (mediana) | Classe |
|---|---:|---:|---:|
| R01 Taquari/Lajeado | 622,9 m | 188,7 m | 100 m |
| R02 Taquari/médio | 142,5 m | 145,6 m | 100 m |
| R03 Antas | 116,5 m | 116,6 m | 100 m |
| R04 Forqueta | 61,0 m | 72,1 m | 100 m |
| R05 Taquari/Bom Retiro | 622,9 m | 188,7 m | 100 m |

O `larguraMed` de 622,9 m no Taquari é planície/espelho d'água; a calha
medida é 188,7 m. Em R02/R03/R04 o `larguraMed` é próximo da mediana, mas não
foi usado para classe. **`larguraMed` está aposentado para classe.**

O p90 de R01 (280,0 m) e R05 (226,3 m) cruza a classe de 200 m; a **mediana**
(188,7 m) define a classe de 100 m. A seção mais larga é confluência/espelho
d'água, não a calha típica; o range e a classe alternativa (200 m) ficam
declarados como incerteza, e o buffer usa 100 m. Se o time preferir a leitura
mais conservadora, o buffer desses dois trechos pode ser recalculado em 200 m
sem mudar o polígono.

## 5. Validação — números e interpretação

| Ponto | Mediana | Média | p90 | Máximo | n | Viés (mediano) | Veredito |
|---|---:|---:|---:|---:|---:|---:|---|
| V01 R01 principal | 6,0 m | 7,2 m | 13,2 m | 15,1 m | 12 | −6,0 m | mediana/média/p90 passam; máximo 0,1 m acima |
| V02 R04 médio | 9,1 m | 8,7 m | 16,5 m | 17,0 m | 12 | +3,0 m | mediana/média passam; p90/máximo acima |
| V03 R06 pequeno | 15,1 m | 20,9 m | 40,5 m | 41,4 m | 6 | +7,0 m | **falha** |

- **V01 (principal):** a margem S2 e a PAN coincidem na maior parte do
  segmento; o máximo de 15,1 m é um perfil isolado. Para a classe de 100 m,
  um erro de 15 m não muda a faixa.
- **V02 (médio, 72,1 m):** há um viés positivo de ~3 m (PAN um pouco mais
  larga) e p90 de 16,5 m. Mesmo com +20 m, a largura ficaria em 92 m, ainda
  classe 100 m; com −20 m, 52 m, ainda classe 100 m (logo acima de 50 m).
  A classe é robusta; o máximo de 17 m não cumpre o aceite estrito.
- **V03 (pequeno, 40,0 m):** a máscara S2 só cobre parte do trecho e a
  margem PAN está deslocada; o erro mediano já é 15,1 m e o máximo 41,4 m.
  O polígono de 40 m não é confiável para garantir 30 m nem 50 m. Este é o
  caso que aciona o fallback.
- **V04 (segundo pequeno, R09):** também falha (mediana 42,9 m, máximo
  47,8 m, 8 perfis). A falha dos pequenos não é um caso isolado do Jacaré.

**Aceite:** `< 15 m` na mediana/média: V01 e V02 passam; V03 (15,1 m) e V04
(42,9 m) falham. `< 15 m` no máximo: nenhum ponto passa (V01 15,1 m; V02
17,0 m; V03 41,4 m; V04 47,8 m). O campo `aceite_15m` do CSV usa o máximo e
por isso é `False` em todos. O relatório não arredonda para “aprovado”: o
aceite estrito no máximo não foi cumprido. A decisão conservadora abaixo
cobre o risco.

## 6. Decisão de fallback (conservadora)

Adotada porque o pequeno falhou e o médio é marginal no pior perfil:

1. **Grandes (5):** classe **100 m** pela largura medida (72–189 m). O buffer
   de 100 m é robusto a erros de margem de até ~20 m; nenhum grande usou 30 m.
2. **Pequenos (5):** classe **50 m** onde há polígono; **não prometer 30 m**.
   R10 é parcial (cobertura 0,31) e não deve entrar em cálculo operacional
   sem validação de campo/PAN. Não há gargalo < 10 m declarado.
3. **Gargalos:** só acima de ~50 m; abaixo disso, o S2 10 m não tem suporte
   para declarar a classe.
4. **Operação:** o PoC não altera o mapa público, o frontend, o deploy, o
   DNS/TLS, o método de priorização nem os dados consumidos pelo site. A
   integração no build v6 fica pendente de decisão do time.

## 7. Limitações e incerteza

- **Pequenos:** o S2 10 m não resolve de forma contínua arroios sob dossel ou
  com < 40 m. Dos 10 candidatos pequenos testados (8 rejeitados + 2 aceitos), só 2 rios distintos
  produziram polígono contínuo; os 5 “pequenos” do PoC usam 2 trechos do
  Jacaré e 3 do Forquetinha (um parcial). Não é uma amostra aleatória.
- **Linha BCRS25:** PEC classe C (~20 m) e extração de RapidEye 5 m; a linha
  pode seguir a margem. O polígono e a largura não dependem do eixo da linha,
  mas a seleção do trecho e o split esquerda/direita dependem.
- **S2 10 m:** a borda do polígono tem quantização de 1 pixel (10 m); a
  largura tem incerteza de ~10 m. A mediana de 562/449/... perfis reduz o
  ruído, mas não a quantização da borda.
- **Datas:** S2 2026-08-01 e PAN 2026-07-19 (13 dias). A posição da margem
  inclui variação de nível; não é um erro de geolocalização puro.
- **PAN/Otsu:** a máscara PAN é automatizada (Otsu local + morfologia), não
  digitalização manual. O limiar e a janela estão documentados; a incerteza
  do Otsu é ~1–2 pixels (2–4 m).
- **Datum:** PAN em EPSG:32722 (WGS84) e polígonos em EPSG:31982
  (SIRGAS 2000); a diferença de datum é < 1 m na região, mas está declarada.
- **Licença:** a BCRS25 tem Termo de Compromisso de Uso (não CC); verificar
  antes de redistribuir a base ou derivados.

## 8. Reprodutibilidade

### Arquivos entregues

- `v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.gpkg` — camadas
  `reaches`, `channel`, `buffer`, `buffer_left`, `buffer_right`,
  `validation_points`, `validation_profiles` (EPSG:31982).
- `v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.csv` — 10 linhas
  com id, nome, tipo, largura, classe, datas, erro e status.
- `v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.json` — método,
  fontes, cenas, resultados e limitações.
- `v2_validation/poc-geometria-bcrs25/figura_poc_geometria_bcrs25.png` —
  10 painéis + 3 pontos.
- `v2_validation/poc-geometria-bcrs25/reaches_input.gpkg` — as 10 linhas de
  entrada derivadas da BCRS25 (pequeno, versionável).
- `v2_validation/poc-geometria-bcrs25/build_poc.py` — pipeline completo.

### Comandos

```bash
# dependências (venv fora do repo)
uv venv /tmp/opencode/poc-venv --python 3.13
uv pip install --python /tmp/opencode/poc-venv/bin/python \
  numpy rasterio geopandas shapely pyproj pyogrio pystac-client \
  planetary-computer stackstac rioxarray xarray dask scipy scikit-image \
  matplotlib pandas requests tqdm remotezip

# 1) BCRS25: baixar/extrair Trecho_Drenagem e gerar reaches_input.gpkg
#    (script fetch_bcrs.py; fonte e licença na seção 2)
# 2) rodar o PoC (S2 via Planetary Computer; PAN local em --pan-dir)
/tmp/opencode/poc-venv/bin/python v2_validation/poc-geometria-bcrs25/build_poc.py \
  --raw-dir /caminho/para/poc-geometria-bcrs25 \
  --pan-dir /caminho/para/work

# 3) conferir o gate
atesto check
```

As janelas PAN de 2 m não são versionadas (são grandes); o script lê
`pan_*.npy` do `--pan-dir` e o JSON registra a cena/URL. Para reproduzir a
validação, baixar a `BAND0` da cena `CBERS_4A_WPM_20260719_207_150_L4` e
recortar as janelas de `PAN_WINDOWS` com `rasterio` (2 m, EPSG:32722).

### Atesto

O domínio do gate (`atesto-gate-paths.txt`) não inclui `docs/v6/` nem
`v2_validation/`; a mudança não toca API v2, services/core, jobs, frontend,
`frontend/public/data`, deploy ou os arquivos do gate. Resultados:

```text
$ atesto check
atesto: FAIL: mais de um artefato com prova (atesto-adoption, atesto-data-gate,
home-bacias, metodologia-v5, metodologia-v5-t25, posicionamento-2,
posicionamento-link-card, site-publico-bacias, v4-campo-caveat); use --slug

$ bin/atesto-gate-required --base origin/main
exit 1   # diff fora do domínio; evidência não exigida

$ python3 tests/test_atesto_config.py &&   python3 tests/test_atesto_gate_required.py &&   python3 tests/test_atesto_postmerge_slugs.py
7 tests OK; 11 tests OK; 9 tests OK
```

O `atesto check` local falha por ambiguidade de slug (o repo tem vários
artefatos), não por esta mudança. O helper do workflow confirma que o diff
está fora do domínio; o job `gate` do CI imprime “PR fora do domínio de
risco; evidência não exigida”. Não foi criado proof/review e `atesto.json`
não foi editado. Se o time quiser evidência mesmo fora do domínio, criar
`docs/atesto/poc-geometria-bcrs25/` e rodar `atesto check --slug
poc-geometria-bcrs25`.

## 9. O que não foi feito

- Não houve merge, push para `main` ou deploy.
- Não houve alteração no mapa público, frontend, DNS/TLS, `frontend/public/data`
  ou no método de priorização.
- Não foi usada a MUX 8 m na máscara por falta de cena seca limpa cobrindo
  todos os trechos; a PAN 2 m foi usada só na validação.
- Não foi feita validação de campo; o erro de margem é contra a PAN 2 m, não
  contra GNSS/RTK.
