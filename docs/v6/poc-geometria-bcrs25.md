# PoC — geometria do canal e classe de APP (BCRS25)

**Data:** 2026-12-07 · **Branch:** `guihirsch/poc-geometria-bcrs25` ·
**PR draft:** #38 · **Issue:** #37 · **Tracking Orca:** item 72 ·
**Spec:** [`00-spec.md`](00-spec.md) · **Decisão:**
[`geometria.md`](geometria.md) · **Status:** PoC concluído; nada mergeado ou
deployado.

Este relatório executa o escopo de `/home/ghirsch/OpenBot/Shared/orbee-poc/escopo-poc.md`
com a **decisão do dono de 2026-12-07**: só **100 m** nos rios principais;
cursos pequenos **sem classe APP** e com buffer apenas exploratório. O teste
2 m independente do dono (Taquari, Antas, Castelhano) e o documento
[`geometria.md`](geometria.md) (branch `docs/v6-geometria`, `ba8b1cb0`) estão
incorporados.

## 1. Resultado em uma página

**5 rios principais — classe legal de 100 m:**

| # | Trecho | Largura mediana | p10–p90 | n | Classe | Status |
|---|---|---:|---:|---:|---:|---|
| R01 | Rio Taquari — Lajeado | **188,7 m** | 56,9–280,0 | 562 | **100 m** | estável |
| R02 | Rio Taquari — médio | **145,6 m** | 88,5–184,4 | 449 | **100 m** | estável |
| R03 | Rio das Antas | **116,6 m** | 72,1–144,2 | 476 | **100 m** | estável |
| R04 | Rio Forqueta | **72,1 m** | 44,7–100,0 | 461 | **100 m** | estável |
| R05 | Rio Taquari — Bom Retiro | **188,7 m** | 82,5–226,3 | 479 | **100 m** | estável |

As medianas ficam em 72–189 m, dentro da faixa 50–200 m. O documento de
decisão cita 72–235 m incluindo máximos locais (curvas/espelho); a classe usa
a **mediana**, não o máximo. O p90 de R01 (280 m) e R05 (226 m) cruza 200 m:
a classe alternativa (200 m) fica declarada como incerteza, mas o buffer usa
100 m, que é o escopo conservador aprovado. Nenhum trecho usou 30 m ou 50 m.

**5 cursos pequenos — sem classe APP:**

| # | Trecho | Largura medida | Área | Cobertura | Classe | Buffer | Status |
|---|---|---:|---:|---:|---|---:|---|
| R06 | Arroio Boa Vista | 28,3 m | 0,89 ha | 0,33 | **sem classe** | 25 m exploratório | parcial/baixo suporte |
| R07 | Arroio Coqueiro | 28,3 m | 1,23 ha | 0,05 | **sem classe** | 25 m exploratório | parcial/baixo suporte |
| R08 | Arroio Castelhano | 28,3 m | 0,24 ha | 0,01 | **sem classe** | 25 m exploratório | parcial/baixo suporte |
| R09 | Arroio da Seca | 28,3 m | 0,23 ha | 0,03 | **sem classe** | 25 m exploratório | parcial/baixo suporte |
| R10 | Arroio Estrela | — | 0,00 ha | 0,00 | **sem classe** | sem água | sem água |

A largura de 28,3 m é **diagnóstica**, não classe: a máscara cobre 1–33% do
trecho. Quatro pequenos têm máscara fragmentada (0,23–1,23 ha; o documento de
decisão resume ~0,3 ha como ordem de grandeza) e o Estrela não teve água
detectada. **Não se aplica 30 m nem 50 m**; o buffer de 25 m é só
visualização/exploração e não é faixa legal.

![Figura do PoC](../../v2_validation/poc-geometria-bcrs25/figura_poc_geometria_bcrs25.png)

*Figura: 10 trechos; azul = polígono do canal; verde = buffer legal de 100 m
nos grandes; laranja tracejado = buffer 25 m exploratório nos pequenos;
amarelo = linha BCRS25; estrela = teste 2 m do dono (R01 Taquari, R03 Antas,
R08 Castelhano).*

## 2. Dados e fontes

| Dado | Versão / data | Resolução | Licença | Papel |
|---|---|---|---|---|
| BCRS25 — `Trecho_Drenagem` | v1.0, 2018 (DBF 2018-04) | 1:25.000 (RapidEye 5 m, 2011–2014) | Termo de Compromisso de Uso SEMA-RS; crédito obrigatório; vedada comercialização sem autorização | linha e nome do rio; seleção |
| Sentinel-2 L2A | 2026-08-01 | 10 m | Copernicus (acesso livre) | máscara de água e polígono |
| CBERS-4A/WPM PAN | 2026-07-19 | 2 m | CC BY 4.0 (INPE BDC) | validação da margem (worker) |
| CBERS-4A/MUX L4-SR | 2026-07-19 (207_150) | 8 m | CC BY 4.0 (INPE BDC) | avaliado; 48,2% de nuvem, não usado |

**URLs/IDs**

- BCRS25: `http://ww2.fepam.rs.gov.br/bcrs25/Secao_1_Hidrografia.zip`
  (documentação `Documentacao_Tecnica%20_v01_20180810.pdf`; camada
  `Trecho_Drenagem`; SIRGAS 2000; PEC classe C, erro médio 20 m).
- S2: Planetary Computer STAC, coleção `sentinel-2-l2a`, cenas
  `S2A_MSIL2A_20260801T133241_R081_T22JDN_20260802T003114` (0,66% nuvem) e
  `S2A_MSIL2A_20260801T133241_R081_T22JCN_20260802T003114` (4,73% nuvem).
- PAN: INPE BDC STAC, coleção `CB4A-WPM-L4-DN-1`, cena
  `CBERS_4A_WPM_20260719_207_150_L4`, banda `BAND0`, EPSG:32722,
  `https://data.inpe.br/bdc/data/CB4A-WPM-L4-DN/2026_07/CBERS_4A_WPM_RAW_2026_07_19.13_02_04_ETC2/207_150_0/4_BC_UTM_WGS84/CBERS_4A_WPM_20260719_207_150_L4_BAND0.tif`.

**Licença da BCRS25.** O portal `dados.rs.gov.br` declara “licença não
especificada” e anexa o Termo de Compromisso de Uso da SEMA-RS: uso permitido
em projetos, vedada locação/comercialização sem autorização expressa e crédito
obrigatório à SEMA-RS. Não é CC. Confirmar com o time antes de redistribuir a
base ou derivados em produto público.

**Escala/acurácia.** BCRS25 1:25.000, PEC classe C (erro médio admitido 20 m),
linha extraída de RapidEye 5 m (mosaicos de 2013). A linha pode seguir a
margem, não o eixo — visível no R01, onde a linha amarela corre na margem sul
do Taquari.

## 3. Método

### 3.1 Seleção

Os 4 trechos-âncora já medidos (Taquari em Lajeado, Taquari médio, Antas,
Forqueta) e mais o Taquari em Bom Retiro formam os 5 principais. Cada trecho
é um segmento contínuo de 4 km da linha BCRS25 do rio nomeado.

Os 5 pequenos são os candidatos originais do PoC: **Boa Vista, Coqueiro,
Castelhano, Seca e Estrela** (2–2,5 km). Eles foram escolhidos para testar a
máscara de 10 m em canais < 50 m, não para completar uma amostra com
polígonos fechados. O resultado é o do documento de decisão: 4 fragmentados
e 1 sem água.

### 3.2 Máscara e polígono

- S2 L2A 10 m, composição mediana de 2026-08-01, `SCL` válida {4,5,6,7};
  nuvem/sombra mascaradas antes da mediana.
- `MNDWI = (B03−B11)/(B03+B11) > 0` **ou** `NDWI = (B03−B08)/(B03+B08) > 0,05`.
- Fechamento/abertura de 1 pixel; componentes < 0,1 ha removidos; mantidos
  os que intersectam o corredor de 100 m (principal) ou 60 m (pequeno);
  buracos preenchidos; recorte a 350 m/150 m.
- Polígono único por trecho; se não há água, `status_geom="sem_agua"` e
  `geometry=NULL` (R10).

### 3.3 Largura

`largura = 2 × distância medial` no polígono rasterizado em 10 m, no
esqueleto, excluindo 60 m nas extremidades; mediana, média, p10, p90, mínimo,
máximo e `n`. `área/comprimento` é conferência. Em R01 a mediana é 188,7 m e a
área/comprimento 271,8 m: a diferença é a seção larga/confluência, não a
calha típica.

### 3.4 Classe e buffer

- **Principal:** classe 100 m (faixa legal 50–200 m). Buffer =
  `polígono.buffer(100 m)`.
- **Pequeno:** **sem classe APP**. Buffer = `polígono.buffer(25 m)`, marcado
  `buffer_tipo="exploratorio_25m_nao_legal"` e `classe_app_m=NULL`. O valor
  25 m não coincide com nenhuma faixa legal e não entra em cálculo de APP.
- `buffer_left/right` = `buffer − canal`, dividido pela linha de centro do
  polígono; quando a divisão falha, `buffer` cobre as duas margens e o
  `split_status` declara (`reach_line` ou `nao_dividido`).

### 3.5 Validação 2 m

Duas fontes independentes:

1. **Teste do dono** (documento de decisão), em Taquari, Antas e Castelhano;
   números fornecidos: 2,0/p90 20; 2,0/35; 107/123 m.
2. **PoC do worker**, em Taquari (R01) e Forqueta (R04), com PAN 2 m de
   2026-07-19: Otsu local nos pixels a até 40 m do polígono S2, perfis
   perpendiculares à linha de centro, erro `|d_S2 − d_PAN|` em segmento de
   300 m de margem nítida (12 perfis, 6 por lado).

## 4. Validação — números

**Teste 2 m independente do dono:**

| Trecho | Largura aprox. | Mediana | p90 | Resultado |
|---|---:|---:|---:|---|
| Taquari | ~200 m | **2,0 m** | 20 m | aprovado |
| Antas | ~140 m | **2,0 m** | 35 m | aprovado |
| Castelhano | ~36 m | **107 m** | 123 m | **falhou** |

O teste confirma: a máscara de 10 m reproduz a margem nos rios largos e perde
o canal nos pequenos.

**Validação do PoC (worker, PAN 2 m):**

| Ponto | Trecho | n | Mediana | Média | p90 | Máximo | Veredito |
|---|---|---:|---:|---:|---:|---:|---|
| V01 | R01 — Taquari (188,7 m) | 12 | **6,0 m** | 7,2 m | 13,2 m | **15,1 m** | mediana/média/p90 < 15; máximo 0,1 m acima |
| V02 | R04 — Forqueta (72,1 m) | 12 | **9,1 m** | 8,7 m | 16,5 m | **17,0 m** | mediana/média < 15; p90/máximo acima |

**Leitura do aceite (`< 15 m`):**

- **Teste do dono:** Taquari e Antas passam (mediana 2,0 m); Castelhano falha
  (107/123 m). É a evidência mais forte de que o pequeno não tem classe.
- **PoC do worker:** a mediana/média passa nos dois canais maiores; o máximo
  fica marginal (15,1 m e 17,0 m). O número do dono para o Taquari (2,0 m) é
  melhor que o do worker (6,0 m) porque usa outro ponto/segmento e outra
  implementação de Otsu; ambos convergem para “margem boa no rio largo”.
- **Conclusão:** o aceite de 15 m é cumprido na mediana/média dos grandes, é
  marginal no máximo e **falha nos pequenos**. A classe de 100 m é robusta a
  um erro de ~20 m (72→92 m ou 52 m ainda em 50–200 m); os pequenos não têm
  classe.

## 5. Decisão de fallback (aplicada)

1. **Grandes (5):** **somente 100 m** pela largura medida (72–189 m). Nada de
   30/50 m; 200 m fica declarado como classe alternativa apenas nas seções
   com p90 > 200 m (R01/R05), sem trocar o buffer.
2. **Pequenos (5):** **sem classe APP**. O buffer de **25 m** é exploratório,
   não legal; não prometer 30 m nem 50 m.
3. **Gargalos:** só acima de ~50 m; abaixo disso o erro de geometria domina.
4. **Operação:** o PoC não altera mapa público, frontend, deploy, DNS/TLS,
   priorização nem dados consumidos pelo site. A integração no build v6 fica
   pendente de decisão do time.

## 6. Limitações e incerteza

- **Pequenos:** S2 10 m não resolve de forma contínua; 4 máscaras
  fragmentadas (0,23–1,23 ha) e 1 sem água. O teste 2 m do dono no Castelhano
  (107/123 m) mostra que a borda de 10 m não serve para esses canais.
- **Linha BCRS25:** PEC classe C (~20 m) e extração de RapidEye 5 m; pode
  seguir a margem. O polígono e o buffer não dependem do eixo da linha, mas a
  seleção e o split dependem.
- **S2 10 m:** borda com quantização de 1 pixel (10 m); a mediana de
  centenas de perfis reduz ruído, não a quantização.
- **Datas:** S2 2026-08-01 e PAN 2026-07-19 (13 dias); a posição inclui
  variação de nível, não só geolocalização.
- **PAN/Otsu:** máscara automatizada (Otsu local + morfologia), não
  digitalização manual; limiar/janela documentados, incerteza ~2–4 m.
- **Datum:** PAN em EPSG:32722 (WGS84), polígonos em EPSG:31982 (SIRGAS
  2000); diferença < 1 m na região.
- **Licença:** BCRS25 com Termo de Compromisso de Uso (não CC); verificar
  antes de redistribuir.

## 7. Reprodutibilidade

### Arquivos entregues

- `v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.gpkg` — camadas
  `reaches`, `channel`, `buffer`, `buffer_left`, `buffer_right`,
  `validation_points`, `validation_profiles` (EPSG:31982).
- `poc_geometria_bcrs25.csv` — 10 trechos com classe (100 m ou vazio),
  buffer, status e as colunas do teste 2 m do dono.
- `poc_geometria_bcrs25_validacao_dono.csv` — os 3 pontos do teste do dono.
- `poc_geometria_bcrs25.json` — método, fontes, cenas, resultados,
  `validation_owner` e limitações.
- `figura_poc_geometria_bcrs25.png` — 10 painéis; verde = 100 m legal,
  laranja tracejado = 25 m exploratório.
- `reaches_input.gpkg` — 10 linhas de entrada derivadas da BCRS25.
- `build_poc.py`, `fetch_bcrs.py`, `verify_poc.py`.

### Comandos

```bash
# dependências (venv fora do repo)
uv venv /tmp/opencode/poc-venv --python 3.13
uv pip install --python /tmp/opencode/poc-venv/bin/python \
  numpy rasterio geopandas shapely pyproj pyogrio pystac-client \
  planetary-computer stackstac rioxarray xarray dask scipy scikit-image \
  matplotlib pandas requests tqdm remotezip

# 1) BCRS25 -> reaches_input.gpkg
python v2_validation/poc-geometria-bcrs25/fetch_bcrs.py \
  --raw-dir /caminho/para/poc-geometria-bcrs25

# 2) PoC (S2 via STAC; PAN local em --pan-dir)
/tmp/opencode/poc-venv/bin/python v2_validation/poc-geometria-bcrs25/build_poc.py \
  --raw-dir /caminho/para/poc-geometria-bcrs25 \
  --pan-dir /caminho/para/poc-geometria-bcrs25/work

# 3) verificação e gate
/tmp/opencode/poc-venv/bin/python v2_validation/poc-geometria-bcrs25/verify_poc.py
atesto check --slug poc-geometria-bcrs25
```

As janelas PAN de 2 m não são versionadas; o script lê `pan_*.npy` do
`--pan-dir` e o JSON registra a cena/URL. O teste 2 m do dono é incorporado
como números fornecidos (não reexecutado neste repo).

### Atesto

A evidência fica em `docs/atesto/poc-geometria-bcrs25/` (proof + review). O
`verify_poc.py` confere 5×100 m + 5 sem classe, buffers 100/25 m, ausência de
30/50 m legais, 2 validações do worker e os 3 números do teste do dono. O
resultado do `atesto check --slug` e do CI fica no corpo do PR #38.

## 8. O que não foi feito

- Sem merge, push para `main` ou deploy.
- Sem alteração no mapa público, frontend, DNS/TLS, `frontend/public/data` ou
  no método de priorização.
- Sem classe APP nos pequenos; sem 30 m e sem 50 m legal.
- Sem validação de campo; o erro é contra a PAN 2 m, não GNSS/RTK.
