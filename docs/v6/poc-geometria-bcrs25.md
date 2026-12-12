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

O **adendo de regime (IN SEMA 06/2026)** está aplicado: o campo `Regime` da
Base Hídrica é consultado **antes** da classe; `Permanente ou Temporário`
segue para a classe por largura, `Desconhecido` é APP potencial/pendente e
`Efêmero comprovado` não tem APP. Nos 144 trechos da v4, o resultado é
**140 Permanente/Temporário, 4 desconhecidos e 0 efêmeros**; a classe dos 10
trechos do PoC não muda (5×100 m + 5 sem classe).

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
| BCRS25 — `Trecho_Drenagem` | v1.0, 2018 (DBF 2018-04) | 1:25.000 (RapidEye 5 m, 2011–2014) | CC BY-NC 4.0 BR (IEDE/RS) + Termo de Compromisso de Uso SEMA-RS; crédito obrigatório; vedada comercialização sem autorização | linha e nome do rio; seleção |
| Base Hídrica SEMA — `Trecho_drenagem_IN_SEMA_06_2026` | 2026-08 (consulta 2026-12-08) | 1:25.000 (BCRS25) | serviço sem `licenseInfo`: uso não comercial com crédito, sem redistribuir a camada bruta; licenciamento pendente | campo `Regime` por trecho (permanente/temporário ou desconhecido) |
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
- Base Hídrica: portal
  `https://geoportal.sema.rs.gov.br/portal/apps/instant/sidebar/index.html?appid=9f11701565a947bc9cbc3484fe30d07d`,
  serviço
  `https://geoportal.sema.rs.gov.br/server/rest/services/DRHS/Trecho_drenagem_IN_SEMA_06_2026/FeatureServer/0`
  (camada `Trecho_drenagem_IN_SEMA_06_2026`, campo `regime`).

**Licença da BCRS25.** O catálogo IEDE/RS declara **CC BY-NC 4.0 BR** para as
camadas de hidrografia da SEMA: uso não comercial, com crédito; permite
remixar, adaptar e criar derivados, que não precisam da mesma licença, mas não
podem ter uso comercial. O ZIP da BCRS25 anexa o Termo de Compromisso de Uso
da SEMA-RS: uso permitido em projetos, vedada locação/comercialização sem
autorização expressa e crédito obrigatório à SEMA-RS. A página do
`dados.rs.gov.br` declara “License not specified” e `isopen: false`, metadado
menos específico; prevalecem o IEDE para os serviços e o Termo para o ZIP. A
base bruta não é redistribuída; confirmar com o time antes de redistribuir
derivados em produto público. Textos e links em
[`CREDITOS.md`](../../CREDITOS.md).

**Base Hídrica (regime).** A consulta de 2026-12-08 ao FeatureServer da SEMA
devolveu 1.894 feições na janela dos 144 trechos; o campo `regime` tem dois
valores: `Permanente ou Temporário` e `Desconhecido`. O serviço não declara
`licenseInfo`: usar com crédito, sem uso comercial, e não redistribuir a
camada bruta; o licenciamento está pendente de confirmação da SEMA. O servidor
omite o intermediário Thawte TLS RSA CA G1; a consulta foi verificada com o
intermediário baixado da AIA. A camada bruta não é versionada: o repositório
guarda só a tabela derivada de atributos. A NT DRHS 001/2023 registra a regra
da base (ordem 1–2 = `Desconhecido`, ordem >= 3 = `Permanente ou Temporário`)
e que `Desconhecido` não define regime nem caracteriza efêmero.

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

### 3.6 Filtro de regime

- Universo: os **144 trechos da v4** (segmentos de 500 m do Rio Taquari),
  lidos de `frontend/public/data/basins/taquari/v4/reaches.geojson` em
  somente leitura e projetados para EPSG:31982.
- Consulta: FeatureServer da SEMA, janela do conjunto + 0,01°, campos
  `objectid`, `nome` e `regime`; 1.894 feições retornadas em 2026-12-08.
- Correspondência: amostragem a cada 10 m do trecho; para cada ponto, o
  segmento nomeado `Rio Taquari` mais próximo. Conta-se o regime por ponto.
  Se **qualquer** ponto cair em `Desconhecido`, o trecho inteiro fica
  `desconhecido`/`pendente`; a APP devida não é rateada.
- Confiança: `alta` com >= 95% dos pontos no regime, distância média <= 20 m
  e máxima <= 50 m; `media` com >= 80%, média <= 50 m e máxima <= 100 m;
  `baixa` nos demais casos ou em trecho misto.
- APP: a base é o `area_ha` da v4 (buffer ripário de 200 m). O filtro só
  separa devida/potencial; a classe legal dos 10 trechos do PoC não é
  recalculada.
- Script: `v2_validation/poc-geometria-bcrs25/compute_regime.py`; saídas
  `poc_regime_144.csv` e `poc_regime_144.json`.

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

## 6. Filtro de regime (IN SEMA 06/2026)

### 6.1 Regras aplicadas

O filtro é **anterior** à classe de APP; ele decide se o trecho é curso
d'água para fins de APP. A classe por largura só se aplica depois.

- **R1.** Para cada trecho, consultar o campo `Regime` da Base Hídrica da SEMA.
- **R2.** `Permanente ou Temporário`: segue para a classe de APP por largura
  medida.
- **R3.** `Desconhecido`: não entra como APP devida; entra como APP potencial,
  `regime_status="desconhecido"` e pendência de estudo/campo.
- **R4.** `Efêmero comprovado` (estudo conforme a IN 06/2026): sem APP. A
  classificação vale só para o trecho analisado, nunca para o rio inteiro
  (Art. 5º).
- **R5.** Toda classificação carrega fonte, data e confiança. Sem isso, volta
  para `desconhecido`.

A Base Hídrica usa o valor combinado `Permanente ou Temporário` (não separa
perene de intermitente); ele é registrado como
`regime_status="permanente_ou_temporario"` e não é desdobrado sem estudo.
A NT DRHS 001/2023 registra a regra da base: ordem 1–2 = `Desconhecido`,
ordem >= 3 = `Permanente ou Temporário`; `Desconhecido` não define regime nem
caracteriza efêmero.

### 6.2 Fonte e acesso

| Item | Valor |
|---|---|
| Fonte | Base Hídrica SEMA — Trecho de Drenagem sem canais artificiais (BCRS25 1:25.000) |
| Portal | `https://geoportal.sema.rs.gov.br/portal/apps/instant/sidebar/index.html?appid=9f11701565a947bc9cbc3484fe30d07d` |
| Serviço | `https://geoportal.sema.rs.gov.br/server/rest/services/DRHS/Trecho_drenagem_IN_SEMA_06_2026/FeatureServer/0` |
| Campo | `regime` |
| Valores | `Permanente ou Temporário`, `Desconhecido` |
| Camada | atualizada em 2026-08; 1.342.671 feições no serviço |
| Consulta | 2026-12-08, HTTP 200, 1.894 feições na janela, 800.294 bytes |
| Licença | serviço sem `licenseInfo`: uso não comercial com crédito, sem redistribuir a camada bruta, licenciamento pendente; BCRS25 CC BY-NC 4.0 BR (IEDE) + Termo de Compromisso de Uso SEMA-RS |

O servidor não envia o intermediário Thawte TLS RSA CA G1; a consulta foi
verificada com o intermediário baixado da AIA. A camada bruta não é
versionada: o repositório guarda só a tabela derivada de atributos.

### 6.3 Resultado nos 144 trechos

| Regime | n | `app_devida` | Área |
|---|---:|---|---:|
| `Permanente ou Temporário` | **140** | `sim` | 2534,95 ha |
| `Desconhecido` (misto) | **4** | `pendente` | 80,00 ha |
| `Efêmero comprovado` | **0** | `nao` | 0,00 ha |
| **Total** | **144** | | **2614,95 ha** |

Confiança: **98 alta, 33 média, 13 baixa**. Os 4 desconhecidos são trechos
que cruzam segmento `Desconhecido`; a área deles é tratada como potencial
por inteiro (não se rateia a APP devida):

| Trecho | Permanente | Desconhecido | Distância média | Área | `app_devida` |
|---|---:|---:|---:|---:|---|
| `reach_6a888cfc28` | 80,4% | 19,6% | 20,0 m | 20,00 ha | `pendente` |
| `reach_42e089c6ad` | 94,1% | 5,9% | 9,2 m | 20,00 ha | `pendente` |
| `reach_8925310867` | 86,3% | 13,7% | 25,7 m | 20,00 ha | `pendente` |
| `reach_344a2809b6` | 51,0% | 49,0% | 58,8 m | 20,00 ha | `pendente` |

A tabela completa, com fonte, data, confiança, distâncias e `objectid` da
Base Hídrica, está em `poc_regime_144.csv` e `poc_regime_144.json`.

### 6.4 APP devida vs APP potencial

A base APP é o `area_ha` da v4 (buffer ripário de 200 m já publicado), **não**
a faixa legal do art. 4º, I. O filtro só separa devida/potencial; não
recalcula a classe:

- **APP devida:** 140 trechos `Permanente ou Temporário` → **2534,95 ha**.
- **APP potencial:** 4 trechos `Desconhecido` → **80,00 ha**.
- **Efêmero:** 0,00 ha (nenhum caso comprovado).
- **Base total:** 2614,95 ha.

O resultado não altera a classe dos 10 trechos do PoC: 5 rios principais
continuam com **100 m** e 5 pequenos continuam **sem classe** (buffer 25 m
exploratório). O filtro é anterior à classe; a área de 144 trechos é uma
base existente da v4, não a faixa legal medida no PoC.

### 6.5 Cobertura e limites

- Dos 104 segmentos nomeados `Rio Taquari` na janela consultada (77,42 km),
  **79 são cobertos** pelos 144 trechos e **25 não são** (11,02 km): 19
  `Permanente ou Temporário` e 6 `Desconhecido` (2,84 km). A tabela de 144
  não representa o rio inteiro; a cobertura é pendência declarada.
- A linha BCRS25 pode estar deslocada da linha do trecho: a distância média
  chegou a 90,6 m e a máxima a 167,2 m. Por isso há 13 trechos com confiança
  baixa; eles continuam classificados pela fonte, mas são revisáveis.
- O campo `Regime` não separa perene de intermitente e não classifica
  efêmero. Efêmero exige estudo específico da IN 06/2026, válido só para o
  trecho analisado.

## 7. Limitações e incerteza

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
- **Licença:** BCRS25 com CC BY-NC 4.0 BR (IEDE) + Termo de Compromisso de
  Uso SEMA-RS; uso não comercial com crédito e base bruta não redistribuída.
  A Base Hídrica não declara `licenseInfo`; licenciamento pendente, uso não
  comercial com crédito e sem redistribuir a camada bruta. Detalhes em
  [`CREDITOS.md`](../../CREDITOS.md).

## 8. Reprodutibilidade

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
- `poc_regime_144.csv` — 144 trechos da v4 com `regime_status`,
  `regime_source`, `regime_date`, `regime_confidence`, `app_devida`,
  `app_devida_ha`, `app_potencial_ha`, distâncias e `objectid` da Base
  Hídrica.
- `poc_regime_144.json` — método, fonte/consulta da Base Hídrica, resumo,
  lacunas de cobertura, checagem dos 10 trechos do PoC e as 144 linhas.
- `build_poc.py`, `fetch_bcrs.py`, `compute_regime.py`, `verify_poc.py`.

### Comandos

```bash
# dependências (venv durável fora do repo; /tmp some entre sessões)
POC_VENV="${POC_VENV:-$HOME/.cache/orbee-poc/venv}"
uv venv "$POC_VENV" --python 3.13
uv pip install --python "$POC_VENV/bin/python" \
  numpy rasterio geopandas shapely pyproj pyogrio pystac-client \
  planetary-computer stackstac rioxarray xarray dask scipy scikit-image \
  matplotlib pandas requests tqdm remotezip

# 1) BCRS25 -> reaches_input.gpkg
python v2_validation/poc-geometria-bcrs25/fetch_bcrs.py \
  --raw-dir /caminho/para/poc-geometria-bcrs25

# 2) PoC (S2 via STAC; PAN local em --pan-dir)
"$POC_VENV/bin/python" v2_validation/poc-geometria-bcrs25/build_poc.py \
  --raw-dir /caminho/para/poc-geometria-bcrs25 \
  --pan-dir /caminho/para/poc-geometria-bcrs25/work

# 3) filtro de regime (144 trechos; consulta a Base Hídrica da SEMA)
"$POC_VENV/bin/python" v2_validation/poc-geometria-bcrs25/compute_regime.py

# 4) verificação e gate (em main depois de squash, use --allow-squash)
"$POC_VENV/bin/python" v2_validation/poc-geometria-bcrs25/verify_poc.py
atesto check --slug poc-geometria-bcrs25 --allow-squash
```

As janelas PAN de 2 m não são versionadas; o script lê `pan_*.npy` do
`--pan-dir` e o JSON registra a cena/URL. O teste 2 m do dono é incorporado
como números fornecidos (não reexecutado neste repo).

### Atesto

A evidência fica em `docs/atesto/poc-geometria-bcrs25/` (proof + review). O
`verify_poc.py` confere 5×100 m + 5 sem classe, buffers 100/25 m, ausência de
30/50 m legais, 2 validações do worker e os 3 números do teste do dono. Para
o regime, confere 144 trechos, 140 Permanente/Temporário, 4 desconhecidos,
0 efêmeros, a área devida/potencial, a fonte/data/confiança e a checagem de
que os 10 trechos do PoC não mudaram. O resultado do `atesto check --slug` e
do CI fica no corpo do PR #38.

## 9. O que não foi feito

- Sem merge, push para `main` ou deploy.
- Sem alteração no mapa público, frontend, DNS/TLS, `frontend/public/data` ou
  no método de priorização.
- Sem classe APP nos pequenos; sem 30 m e sem 50 m legal.
- Sem validação de campo; o erro é contra a PAN 2 m, não GNSS/RTK.
- **Regime:** a consulta cobre os 144 trechos da v4; 25 segmentos nomeados
  `Rio Taquari` (11,02 km) ficam fora da tabela, 4 trechos mistos ficam
  pendentes e não há efêmero comprovado. Resolver cobertura e mistos por
  estudo/campo conforme a IN 06/2026.
- **Base Hídrica bruta:** não versionada; o serviço não declara `licenseInfo`
  e o licenciamento está pendente de confirmação da SEMA. Uso não comercial
  com crédito, sem redistribuir a camada bruta; só a tabela derivada de
  atributos entra no repo. A BCRS25 tem CC BY-NC 4.0 BR (IEDE) + Termo de
  Compromisso de Uso.

## 10. Adendo — teste 2 m nos cursos pequenos (2026-12-08)

O teste pré-registrado (CBERS-4A/WPM PAN 2 m, cena
`CBERS_4A_WPM_20260719_207_150_L4`) foi executado nos 5 pequenos do PoC
(R06–R10) mais 5 adicionais determinísticos (ordem Strahler 1–2,
≥ 1 km, na pegada PAN, sem sobrepor o PoC, por id estável crescente):
**0 de 10 trechos passaram** (cobertura ≥ 80% + erro de margem mediano
< 10 m e p90 < 15 m; ≥ 8/10 para passar). Causas: nuvem total sobre
R08/R10 na cena (CMASK), margens ilegíveis sob sombra em R07 e sob o
dossel florestal nos cinco adicionais, e máscara Otsu do corredor de
150 m classificando floresta/sombra como água (erro mediano 85,8 m em
R09). Relatório e artefatos em [`teste-2m-pequenos.md`](teste-2m-pequenos.md)
e `v2_validation/teste-2m-pequenos/`. Vale o ramo de falha: **escopo
conservador mantido** (pequenos sem classe APP, buffer 25 m exploratório,
gargalos só > ~50 m). **Nada muda neste PoC:** 5×100 m nos principais,
5 pequenos sem classe na máscara de 10 m, regime 140/4/0 e áreas APP
devida/potencial de 2534,95/80,00 ha permanecem como mergeados.
