# Metodologia v5 — relatório técnico consolidado

**Ticket:** #26 · **Spec pai:** #15 · **Branch de integração:**
`feat/metodologia-v5` · **Base:** `6d5dfa4f` · **Data de consolidação:**
2026-11-30 · **Status:** candidata congelada, pré-campo.

> **Alegação máxima, sem campo:** a v5 alega **validade convergente,
> reprodutibilidade e robustez do ranking** — não acurácia. A v5 é uma
> **candidata congelada**; a v4 continua `latest` no portal. A promoção
> depende da campanha de campo e de decisão explícita do responsável pelo
> produto, nunca de reajuste do alvo depois de ver os dados.

Este é um relatório técnico/preprint **consolidado** da v5, preparado para
revisão interna e externa. Ele não é uma submissão a periódico, não cria
modelo, dado ou score novo e não altera código de produção. Todo número
abaixo vem dos artefatos congelados ou das evidências versionadas; os
relatórios parciais continuam sendo a fonte detalhada de cada fase.

## Sumário executivo

- **Escopo:** piloto de **78 trechos** do baixo Taquari + afluentes
  (37,4% da área da bacia ANA Taquari/Antas); a bacia inteira entra na
  cobertura da rede ANA, não no score por trecho.
- **Base congelada:** v4 com **144 trechos**, `latest`; v5 é uma pasta nova,
  `frozen: true` e `candidate: true`, sem virar `latest`.
- **Convergência externa da v4:** fraca a moderada. MapBiomas classe IoU
  **0,255** [0,149; 0,337]; alertas no buffer de 200 m precisão **0,024**;
  Hansen/GFW Spearman **0,165** [−0,056; 0,371]; CAR agregado Spearman
  **0,056**. Isso **não** é acurácia e **não** autoriza a frase “a v4 acerta
  Y%”.
- **Geometria:** buffer variável, HAND e máscaras reduzem o buffer bruto a
  **14,6%** de área restaurável; APP legal média **98,0%** nos 45 trechos
  com largura medida. Ablação v4×v5-geometria: Spearman **0,488**, top-20
  **11/20**.
- **Sinal:** **390/390** janelas observadas, cobertura válida média
  **99,85%**, preenchimento Landsat **1,65%**; Sentinel-1 em **78/78**
  trechos; confiança `low` cai de **31 para 4**. Ablação
  v5-geometria×v5-sinal: Spearman **0,912**, top-20 **14/20**.
- **Conectividade:** floresta média **27,1%** em 1 km e **32,4%** em 5 km;
  distância média ao fragmento **129 m**; grafo global com **10 624**
  manchas, **371 479 ha**, **18 751** arestas e **310** componentes.
  Ablação v5-sinal×v5-conectividade: Spearman **0,956**, top-20 **19/20**.
- **Custo e portfólio:** acesso OSM em **78/78**, distância mediana
  **144,4 m**; portfólio top-20 com **147,5 ha**, custo **171,65** de
  **171,83** unidades e valor **271,6** contra **248,5** do top-20
  individual (**+9,3%**). Ablação v5-conectividade×v5-portfolio: Spearman
  **0,9986**, top-20 **18/20**.
- **Incerteza:** Monte Carlo de **1000** sorteios, seed **42**, quatro eixos.
  Top-20 combinado: overlap **90,5%**, Kendall tau **0,9084**, leitura
  `robust`; **6** posições do top-20 são instáveis (14ª a 20ª).
- **Validação:** V1–V18 com **114 checagens, 0 FAIL, 9 WARN**;
  `PASS_WITH_WARNS`. V13 valida a convergência da v4; V18 confere os **10**
  hashes do freeze e mantém v4 `latest`; V14/V15/V16/V17 passam sem FAIL.
- **Campo:** protocolo pré-registrado pronto; **nenhum dado de campo foi
  coletado**. É o que separa a v5 de uma alegação de acurácia.

## 1. Escopo, status e linguagem de alegação

### 1.1 O que está sendo entregue

Este documento consolida as fases do programa v5 do spec #15:

| Fase | Ticket | Entrega | Estado |
|---|---|---|---|
| 0 | #16 | inventário, harness, protocolo de campo, congelamento da v4 | feito |
| 1 | #17 | convergência da v4 com mapas independentes | feito |
| 1b | #18 | modo campo no portal (HOT/Topo, acesso, export, kit) | feito |
| 2 | #19/#20 | geometria ripária, HAND, buffer variável, máscaras | feito |
| 3 | #21/#22 | sinal S1/S2/Landsat, índices, série e gap-fill | feito |
| 4 | #23 | conectividade de paisagem | feito |
| 4 | #24 | custo/acesso e portfólio | feito |
| 4 | #25 | incerteza e congelamento da v5 | feito |
| 4 | #26 | relatório técnico/preprint consolidado | **este documento** |
| 4 | campo | protocolo pré-registrado e campanha | protocolo feito; campo pendente |

O relatório **não** substitui os relatórios parciais; ele os reconcilia e
aponta para as evidências.

### 1.2 O que a v5 pode e não pode afirmar

| Permitido, com as ressalvas deste relatório | Não permitido |
|---|---|
| “A v5 é reproduzível e internamente consistente.” | “A v5 é acurada.” |
| “O ranking da v5 é robusto a pesos, insumos e cenários de geometria.” | “A v5 acerta X% em campo.” |
| “A v4 concorda fracamente com MapBiomas/Hansen e pouco com alertas no buffer de 200 m.” | “A v4 concorda com alertas” sem qualificar raio, n e alvo. |
| “A v5 é uma candidata congelada para validação de campo.” | “A v5 é a versão validada / promovida.” |
| “O portfólio melhora valor e área ponderada por conectividade sob o mesmo orçamento relativo.” | “O portfólio é ótimo global” ou “o custo é um orçamento executável.” |
| “O piloto cobre 78 trechos e 37,4% da área da bacia.” | “O resultado vale para a bacia inteira.” |

**Regra de escrita:** toda afirmação de concordância precisa de referência,
n, intervalo e limitação. A frase proibida é “a v5 acerta Y%”; a frase
permitida é “a v5 concorda com X em Y, com IC e ressalvas” ou “o ranking é
estável sob o cenário Z”.

### 1.3 Status de congelamento e promoção

- Versão: `v5`; método: `v5-2026-11`; fonte: `v5-portfolio`.
- Congelada em `2026-11-30T20:26:25.993939+00:00`; commit de referência
  `e77d070aeac1a396f91622eb86bd484972e94306`.
- Pesos: `severity 0,35 / no_regen 0,25 / connectivity 0,20 / risk 0,15 /
  cost 0,05`.
- Cortes: `Urgente ≥ 0,629 · Alta ≥ 0,4285 · Média ≥ 0,2177 ·
  Baixa ≥ 0,0`.
- `freeze.json`: 10 artefatos com SHA-256; v4 `latest`; v5 `frozen: true`,
  `candidate: true`.
- Política: qualquer mudança de peso, corte, componente, geometria, sinal,
  custo, portfólio ou validação exige **v6** em pasta nova. A v5 não é
  editada.
- **Promoção:** depende do campo e de decisão explícita do responsável;
  não há promoção automática por rank estável.

## 2. Dados, licenças e recorte

### 2.1 Fontes e papéis

| Fonte | Versão / produto | Licença | Papel na v5 | Limitação principal |
|---|---|---|---|---|
| ANA/BHO | BHO 2017 v2.3, trecho de drenagem 1:250.000 | dados abertos ANA (citar) | hidrografia primária, rede e cobertura | rede unifilar, generalizada e defasada |
| Limite de bacia | ANA/SNIRH Micro Região Hidrográfica Taquari/Antas (DMI 10943228) | dados abertos ANA | área da bacia (27 151,8 km²) | aproximação administrativa/hidrográfica |
| Copernicus DEM | GLO-30 Public (2024_1) | COPERNICUS DEM GLO-30 (© DLR/Airbus) | HAND 30 m | DSM inclui dossel/edificações |
| OSM | Overpass, snapshot de 2026-11-30 | ODbL 1.0 © OpenStreetMap contributors | largura, máscaras, acesso, `place`, áreas protegidas | esparso/desatualizado no rural; não é verdade ecológica |
| MapBiomas | Coleção 11, 2023/2025 (30 m); imagem renderizada 2025 na conectividade | CC BY 4.0 | convergência da v4 (classe/transição), floresta/fragmentos da v5 | imagem renderizada não é o COG oficial de 30 m; classe anual |
| MapBiomas Alerta | alertas publicados 2023-06..2026-08 | licença a confirmar; derivados só agregados | precisão de Urgente/Alta contra alerta | alerta é positivo enviesado; não mede recall |
| Hansen/GFW | GFC-2024-v1.12, lossyear 2023/2024 | CC BY 4.0 | convergência de perda de dossel | perda anual de dossel não é degradação ripária |
| CAR/SICAR RS | imóveis rurais, agregado por bloco, k≥5 | dado público com restrição de privacidade (LGPD) | cobertura fundiária agregada | autodeclarado, incompleto; não é APP declarada |
| Sentinel-2 L2A | Planetary Computer STAC, B02/B04/B08/B11 + SCL | ESA/Copernicus (aberto) | NDVI/NDMI/EVI/SAVI, série 2019–2026 | nuvem, offset de baseline, mistura de pixel |
| Sentinel-1 RTC | Planetary Computer STAC, VV/VH | ESA/Copernicus (aberto) | RVI, razão VH/VV, dB | sem ângulo de incidência no STAC; satura em dossel denso |
| Landsat C2 L2 | Planetary Computer STAC, 30 m | USGS/NASA (domínio público) | gap-fill óptico | 30 m reamostrado para 10 m; não é segunda cena de 10 m |
| DEM de acesso | Mapzen Terrain Tiles (Terrarium) / SRTM ~30 m | CC-BY 4.0 | declive do trecho e do acesso | indicativo, não topografia de projeto |

**Não usados nesta rodada:** SOS Mata Atlântica (sem autorização formal),
GLAD/RADD (API do GFW respondeu 403 sem chave; footprint não confirmado).
A ausência é registrada como ausência, não como zero.

### 2.2 Recorte

- Bacia ANA Taquari/Antas: **27 151,8 km²**; rede BHO com **15 313,9 km**
  em **4 174** trechos.
- Piloto pontuado: bbox `[-52,70, -29,95, -51,65, -29,05]`, **10 152,1 km²**
  (**37,4%** da bacia). O Pardinho entra como recorte explícito do piloto,
  não como sub-bacia oficial.
- Foram amostrados **104** trechos; **78** pontuados (75,0%); **26** foram
  descartados por máscara restaurável pequena e **0** por falta de cena.
- A bacia inteira entra apenas na cobertura da rede ANA. Nada é extrapolado
  para a bacia no score, na conectividade, no portfólio ou na incerteza.

### 2.3 Janelas temporais

| Janela | Período | Uso |
|---|---|---|
| `baseline` | 2023-06-01..2023-08-31 | referência sazonal antes da enchente |
| `pre` | 2024-01-01..2024-03-31 | evento / comparação |
| `pos` | 2024-06-01..2024-08-31 | pós-enchente |
| `regen_2025` | 2025-06-01..2025-08-31 | um ano de comparação |
| `regen` | 2026-06-01..2026-08-31 | severidade atual |
| série longa | 2019..2026, jun–ago | tendência/quebra, uma composição por ano |

## 3. Método

### 3.1 Cadeia de versões

```
v4 (144, buffer 200 m, latest)
  └─ v5-geometria  (buffer variável + HAND + máscaras; 78 trechos)
       └─ v5-sinal (S1 + índices + série + gap-fill; mesmos 78)
            └─ v5-conectividade (componente connectivity de paisagem)
                 └─ v5-portfolio (componente cost de acesso/declive + top-20)
                      └─ v5 (Monte Carlo + freeze.json; candidata, não latest)
```

Cada etapa é aditiva e versionada em pasta própria. A v4 e as previews
anteriores não são reescritas.

### 3.2 Índice, pesos e bandas

O escore preserva a fórmula e os pesos da v4:

```
score = 0,35·severity + 0,25·no_regen + 0,20·connectivity
      + 0,15·risk + 0,05·cost
```

- As bandas são **relativas** à distribuição da própria versão (top 10%,
  25%, 40% e 25%), com cortes congelados em `freeze.json`.
- A v5-geometria muda o denominador das estatísticas para pixels
  restauráveis; a v5-sinal muda as observações; a v5-conectividade troca
  `connectivity`; a v5-portfolio troca `cost`. Os demais componentes e os
  pesos permanecem os da v4.
- O índice final é o da v5-portfolio; a v5 apenas adiciona incerteza,
  intervalos e hashes, sem recalcular o escore pontual.

### 3.3 Convergência da v4

- Unidade: trecho da v4 (n=144); buffer de 200 m.
- Referências: MapBiomas classe/transição, MapBiomas Alerta, Hansen/GFW,
  CAR agregado; OSM só como contexto.
- Métricas: IoU, precisão, recall descritivo, Spearman/tau-b, top-k,
  bootstrap por **bloco espacial de 5 km** (14 blocos; `reference_lat=-30,0`),
  seed **42**, **1000** reamostragens, IC percentílico 95%.
- Sensibilidade de bloco: 2,5 / 5 / 10 km; sensibilidade de raio de alerta:
  200 / 500 / 1.000 / 2.000 m.
- Nenhum score, banda, geometria ou dado da v4 é recalculado.

**Limite de desenho:** a convergência externa medida é da **v4**. A v5 não
foi confrontada com MapBiomas/Alerta/Hansen como um alvo independente
próprio; as ablações da v5 são internas. A expressão “validade convergente
da v5” deve ser lida como continuidade da evidência da v4 mais robustez
interna, não como uma nova validação externa da v5.

### 3.4 Geometria ripária

- **Buffer variável** (Lei 12.651/2012, art. 4º, I): faixa de 30/50/100/
  200/500 m conforme a largura do leito; buffer aplicado à linha =
  `largura/2 + faixa`. Sem largura, fallback fixo de **200 m** (baseline
  v4), declarado como método e não como faixa legal.
- **Largura OSM:** área do polígono d'água no trecho ÷ comprimento da linha
  no trecho, em corredor de ~meio comprimento; é média do trecho, não seção
  transversal.
- **HAND:** `z(p) − z(drenagem mais próxima)` na grade GLO-30, distância
  euclidiana sem roteamento; limiar **5 m**, sensibilidade 2/5/10 m.
- **Máscaras:** buffer ∩ HAND ≤ limiar ∩ fora de água/urbano/estrada/
  infraestrutura. As estatísticas passam a ser relativas aos pixels
  restauráveis, não ao buffer bruto.
- **APP legal:** fração do buffer de 200 m que cai na APP calculada pela
  largura; sem largura, `null` (não mensurável), nunca um chute.

### 3.5 Sinal

- Índices: NDVI, NDMI, EVI, SAVI; S2 L2A com SCL válido por cena.
- **Offset de baseline 04.00:** o STAC não aplica o offset de +1000 DN;
  as camadas de sinal e a série subtraem 1000 DN antes de /10000 para
  baseline ≥ 04.00. O escore usa a **ponte v4** (NDVI sem offset +
  gap-fill Landsat) para preservar fórmula e limiares; a recalibração do
  índice com reflectância corrigida é trabalho de v6/campo, não desta fase.
- Sentinel-1 RTC: RVI = `4·VH/(VV+VH)`, razão VH/VV e dB; sem normalização
  por ângulo nesta build (o STAC não publica incidência).
- Série 2019–2026, uma composição jun–ago por ano; tendência Theil–Sen +
  OLS; quebra de degrau descritiva por mediana, sem p-valor.
- Gap-fill: S2 → Landsat C2 L2 → interpolação linear só em lacuna interna
  de até 2 anos. Interpolação não conta como cena nem como observação;
  nenhuma lacuna vira zero.

### 3.6 Conectividade de paisagem

- Floresta MapBiomas (classes florestais da legenda) em buffers de **1 km**
  e **5 km** ao redor da linha do trecho.
- Fragmento: mancha florestal 8-conectada com área ≥ **1 ha**.
- Distância ao fragmento mais próximo em até 5 km; sem fragmento,
  `null` + `beyond_search_radius` e pior caso na normalização.
- Grafo: nós = fragmentos; aresta quando o vão mínimo entre manchas é
  ≤ **500 m**, estimado na fronteira de Voronoi da distância (erro ≤ 1 px).
- Componente `connectivity` (0 = conectado, 1 = isolado):

```
landscape = 0,40·min(1, floresta_1km/0,50)
          + 0,30·min(1, floresta_5km/0,60)
          + 0,20·(1 − min(1, distância_fragmento_m/500))
          + 0,10·largest_component_share
connectivity = 1 − landscape
```

As referências (50%, 60%, 500 m) são heurísticas declaradas, não limiares
legais/ecológicos validados. O `score_ci` herdado é deslocado pelo delta
determinístico do componente; a incerteza da conectividade não é
propagada.

### 3.7 Custo, acesso e portfólio

```
restore_ha = severity × area_ha (buffer restaurável)
cost_units = restore_ha × (1 + 0,75·min(d,5 km)/5 km)
                       × (1 + 0,50·min(declive,30%)/30%)
cost = 1 − min(1, cost_units / referência)
referência = p90 de cost_units entre trechos com área > 0
```

A referência desta build é **11,499** unidades relativas de esforço. Não há
tabela de custo real, moeda ou cotação de insumos: **não é orçamento
executável**. O portfólio é guloso por valor marginal por unidade de custo,
seguido de busca local determinística; **não é ótimo global**. O orçamento é
o custo do top-20 individual por escore, para comparação justa; o portfólio
pode gastar menos.

### 3.8 Incerteza e congelamento

- **Pesos:** 1000 sorteios Dirichlet com concentração 50 em torno dos pesos
  aprovados (seed 42).
- **Insumos:** deslocamento normal por trecho aplicado a `severity`,
  `no_regen`, `connectivity` e `risk`; sigma derivado do intervalo bootstrap
  de 90% já publicado (`score_ci`), piso 0,0015, teto 0,15, clip z em ±2;
  seed interna 1051.
- **Geometria:** cenários declarados (`geometry_base`, `buffer_200`,
  `hand_2m`, `hand_10m`) usando a sensibilidade publicada; não é nova
  extração de raster; seed interna 2069.
- **Combinado:** cada sorteio combina peso, insumo e cenário de geometria.
  Publica intervalo p5–p95 por trecho e `rank_stability` (fração dos
  sorteios em que o trecho permanece no top-20). Abaixo de 90%, o trecho é
  marcado como instável.
- O Monte Carlo **não reotimiza o portfólio** em cada sorteio; ele mede a
  estabilidade do top-20 por escore.

### 3.9 Gates de validação

- **V1–V12:** contrato e consistência da v4 (inclui V7 de crosscheck CBERS).
- **V13:** convergência da v4 contra `v2_validation/convergencia_v4.json`
  (schema, n, fontes, limitações e hashes congelados da v4).
- **V14:** geometria (buffer variável/fallback declarado por trecho, HAND,
  máscaras, APP, cobertura, ablação, coerência por trecho).
- **V15:** sinal (índices, S1, série, gap-fill, cobertura, ablação, rank
  estável, confiança menos saturada).
- **V16:** conectividade (método, MapBiomas, raios, fragmento, grafo,
  normalização, cobertura, ablação, coerência por trecho).
- **V17:** custo/portfólio (método, custo transparente, fontes, orçamento,
  benefício, seleção, ablação que troca só `cost`).
- **V18:** congelamento (V1–V18, hashes, pesos/cortes, v4 `latest`, v5
  `frozen`/`candidate`, incerteza reconciliada, nenhum ajuste pós-freeze).

O spec #15 previa V13–V16; a implementação separou conectividade, portfólio e
incerteza em V16–V18. V13–V18 ficam publicados no `validation.json` com mapa
explícito; V1–V12 e o V7 separado não foram renumerados.

Os gates não medem acurácia ecológica; medem consistência, contrato e
estabilidade interna.

## 4. Resultados por fase

### 4.1 Convergência da v4 (ticket #17)

**Resumo:** a v4 concorda fracamente com as referências disponíveis; o
resultado mais forte é a direção positiva de Hansen, ainda com IC cruzando
zero no limite. Isso é um resultado, não um erro a corrigir: a v4 mede
dano/regeneração ripária, enquanto as referências medem cobertura,
desmatamento ou perda de dossel.

| Referência | n | Métrica principal | IC95% | Precisão | Recall descritivo |
|---|---:|---|---:|---:|---:|
| MapBiomas classe (agro/silvi ≥ 85%) | 144 | IoU **0,255** | [0,149; 0,337] | 0,585 | 0,312 |
| MapBiomas transição 2023→2025 | 144 | IoU **0,200** | [0,097; 0,300] | 0,415 | 0,279 |
| Alertas, buffer 200 m | 144 | Precisão **0,024** (tp 1/41) | [0,000; 0,093] | 0,024 | 0,100 |
| Hansen perda binária | 144 | IoU **0,136** | [0,044; 0,235] | 0,268 | 0,216 |
| CAR cobertura alta | 144 | IoU **0,215** | [0,043; 0,333] | 0,488 | 0,278 |

| Referência contínua | n | Direção | Spearman | IC95% | tau-b | top-20 |
|---|---:|---:|---:|---:|---:|---:|
| MapBiomas floresta 2025 | 144 | −1 | 0,146 | [−0,088; 0,380] | 0,097 | 0,150 |
| MapBiomas perda/transição | 144 | +1 | 0,074 | [−0,148; 0,289] | 0,054 | 0,100 |
| Hansen perda 2023/24 | 144 | +1 | **0,165** | [−0,056; 0,371] | 0,128 | 0,150 |
| CAR cobertura por bloco | 144 | +1 | 0,056 | [−0,191; 0,325] | 0,042 | 0,100 |

- **Alertas:** 23 alertas no recorte; 10 trechos com ao menos um alerta no
  buffer de 200 m. A precisão sobe com o raio: 0,146 em 1 km e 0,463 em
  2 km. O alvo do alerta não é a faixa ripária; o resultado não deve ser
  lido como “a v4 erra 95%”.
- **Blocos:** as estimativas pontuais são estáveis em 2,5/5/10 km; os ICs
  alargam com menos blocos. A unidade de reamostragem é o bloco, não o
  trecho.
- **CAR:** a camada pública é de imóveis, não de APP declarada; a agregação
  por bloco com k≥5 evita reidentificação e limita a resolução.
- **SOS/GLAD/RADD:** ausentes; nenhuma métrica foi inventada para
  substituí-los.

**Leitura honesta:** a convergência da v4 é fraca. Ela sustenta a
reprodutibilidade e a transparência do ranking, mas **não** sustenta uma
alegação de acurácia nem de concordância forte com mapas independentes.

### 4.2 Geometria (tickets #19/#20)

| Métrica | Valor |
|---|---:|
| Bacia ANA | 27 151,8 km² |
| Rede ANA | 15 313,9 km / 4 174 trechos |
| Piloto | 10 152,1 km² (37,4% da bacia) |
| Trechos amostrados / pontuados | 104 / **78** (75,0%) |
| Descartados por máscara pequena | 26 |
| Largura medida no OSM | 45 trechos (mediana 456,5 m; 56,0–1 398,0 m) |
| APP legal média | **98,0%** do buffer de 200 m (45 trechos com largura) |
| Buffer restaurável | **14,6%** do buffer bruto |
| Máscaras | água 64,5% · urbano 0,2% · estrada 3,8% · infra 0,3% |
| OSM linha / largura | 41,7% / 22,4% do comprimento ANA |
| HAND | GLO-30 30 m, limiar 5 m; sensibilidade 2/5/10 m = 0,253 / 0,311 / 0,382 |

Ablação v4 × v5-geometria (mesmo trecho, mesma janela S2, mesma data; só a
geometria muda):

| Métrica | Valor |
|---|---:|
| Pares | 78 |
| Escore médio v4 / v5 | 0,3761 / 0,4032 |
| Delta médio / mediano | **+0,0271** / +0,0012 |
| v5 maior / menor / igual | 41 / 37 / 0 |
| Bandas melhoraram / pioraram / iguais | 21 / 20 / 37 |
| Spearman / tau-b | **0,488** / 0,370 |
| Top-20 overlap | **11/20** |
| Bandas v5 | Urgente 8 · Alta 19 · Média 31 · Baixa 20 |
| Confiança v5 | low 31 · medium 4 · high 43 |

A geometria muda o denominador (buffer bruto → restaurável) e o custo. O
delta e o rank medem **sensibilidade ao recorte**, não ganho de acurácia.
A queda de Spearman é material: a escolha de geometria altera o ranking
publicado, e é por isso que a v5-geometria é uma preview, não uma
substituição silenciosa da v4.

### 4.3 Sinal (tickets #21/#22)

| Métrica | Valor |
|---|---:|
| Trechos | **78** |
| Janelas observadas | **390/390** (100%) |
| Cobertura válida média | **99,85%** |
| Preenchimento Landsat médio | **1,65%** |
| Observações anuais (2019–2026) | **624** (78×8) |
| Anos interpolados / ausentes | 0 / 0 |
| Sentinel-1 | **78/78** trechos; 578 cenas nas janelas; 1 274 na série |
| Tendência suficiente | 78 |
| Quebras detectadas | 52 |
| NDVI corrigido − ponte v4 (regen) | **+0,2378** |
| Confiança low (v5-geometria → v5-sinal) | **31 → 4** |

Ablação v5-geometria × v5-sinal (mesmos trechos e janelas; o escore usa a
ponte v4, o que isola a observação de sinal):

| Métrica | Valor |
|---|---:|
| Pares | 78 |
| Escore médio v5-geometria / v5-sinal | 0,4412 / 0,4085 |
| Delta médio / mediano | **−0,0327** / −0,0013 |
| v5-sinal maior / menor / igual | 38 / 40 / 0 |
| Spearman / tau-b | **0,912** / 0,781 |
| Top-20 overlap | **14/20** |
| Migração de confiança | low→high 29; high→high 40; high→low 2; high→medium 1; medium→high 4; low→low 2 |

O sinal aumenta a cobertura e reduz a saturação de `low`, mas o delta de
escore é sensibilidade, não acurácia. A correção radiométrica é material
(+0,238 de NDVI na janela regen) e fica declarada nas camadas de sinal; a
recalibração do índice com reflectância corrigida é trabalho de v6,
não desta candidata.

### 4.4 Conectividade (ticket #23)

| Métrica | Valor |
|---|---:|
| Trechos | 78 |
| Floresta média em 1 km / 5 km | **27,1%** / **32,4%** |
| Distância média ao fragmento | **129,0 m** |
| Trechos com fragmento em 5 km | 78/78 |
| Manchas em 5 km (média) | 98,0 |
| Componentes em 5 km (média) | 5,87 |
| Maior componente (média da fração) | 84,6% |
| Componente `connectivity` médio | 0,4119 |
| Grafo global | 10 624 manchas · 371 479 ha · 18 751 arestas ≤ 500 m · 310 componentes |
| Maior componente global | 9 668 manchas · 365 785 ha · 98,47% da área |
| Fragmentos isolados / grau médio | 186 / 3,53 |

Ablação v5-sinal × v5-conectividade (só `connectivity` muda):

| Métrica | Valor |
|---|---:|
| Pares | 78 |
| Delta médio / mediano | **−0,0506** / −0,0336 |
| Delta mínimo / máximo | −0,1918 / +0,0448 |
| v5-conectividade maior / menor / igual | 18 / 60 / 0 |
| Spearman / tau-b | **0,956** / 0,822 |
| Top-20 overlap | **19/20** |
| Componente antigo → novo | 0,6648 → 0,4119 |
| Componente: delta médio | −0,2529 |
| Componente: Spearman antigo×novo | **0,087** |

O componente antigo (vizinho-de-rio) e o novo (paisagem) são fracamente
correlacionados (Spearman 0,087), mas o ranking final fica estável porque os
outros quatro componentes carregam 80% do peso. Isso é uma mudança
metodológica real, não um ganho de acurácia. A imagem MapBiomas é
renderizada (~34,2 × 39,1 m), não o COG de 30 m; fragmento ≥ 1 ha e aresta
≤ 500 m são heurísticas declaradas.

### 4.5 Custo e portfólio (ticket #24)

| Métrica | Valor |
|---|---:|
| Trechos | 78 |
| Acesso OSM / declive DEM | 78 / 78 |
| Distância de acesso (mediana / p90) | 144,4 m / 547,5 m |
| Custo relativo (mediana / p90 / máx.) | 1,17 / 11,26 / 31,50 unidades |
| Área restaurável total | 267,2 ha |

| Métrica | Top-20 individual | Portfólio | Delta |
|---|---:|---:|---:|
| Trechos | 20 | 20 | 0 |
| Custo (unidades) | 171,83 | 171,65 | −0,18 |
| Área restaurável (ha) | 144,4 | 147,5 | +3,2 (+2,2%) |
| Benefício (ha-eq.) | 227,9 | 247,5 | +19,6 (+8,6%) |
| Valor (com adjacência) | 248,5 | 271,6 | **+23,1 (+9,3%)** |
| Área ponderada por conectividade (ha) | 83,5 | 99,9 | **+16,4 (+19,7%)** |
| Pares adjacentes no mesmo rio | 8 | 13 | +5 |
| Top-20 overlap | — | — | 9/20 |

Ablação v5-conectividade × v5-portfolio (só `cost` muda): 78 pares, delta
médio **−0,0066**, mediano −0,0027, Spearman **0,9986**, tau-b 0,979,
top-20 **18/20**, delta do componente `cost` −0,1313. O ganho vem de
escolher trechos maiores e mais conectáveis por unidade de esforço, não de
aumentar o orçamento. O custo é **relativo**; o portfólio é **heurístico**,
não ótimo global, e não é um edital.

### 4.6 Incerteza e estabilidade (ticket #25)

Monte Carlo: 1000 sorteios, seed 42, top-20, quatro eixos.

| Eixo | Top-20 mantido | Kendall tau | Instáveis | Leitura |
|---|---:|---:|---:|---|
| Pesos | **91,2%** | 0,9211 | 6 | robust |
| Insumos | **96,7%** | 0,9649 | 1 | robust |
| Geometria | **97,4%** | 0,9861 | 1 | robust |
| Combinado | **90,5%** | 0,9084 | 6 | robust |

O intervalo p5–p95 contém o escore publicado em **78/78** trechos. As seis
posições instáveis do top-20 combinado concentram-se na cauda (14ª a 20ª):

| # | Trecho | Escore p5–p95 | Rank p5–p95 | Permanência | Status |
|---:|---|---:|---:|---:|---|
| 14 | `reach_fd6180b11b` | 0,454–0,598 | 11–25 | 89,2% | instável |
| 16 | `reach_835bab3b9c` | 0,456–0,573 | 11–26 | 82,7% | instável |
| 17 | `reach_32a4658c2e` | 0,412–0,585 | 12–28 | 76,1% | instável |
| 18 | `reach_4cecebf8ea` | 0,414–0,545 | 16–25 | 67,6% | instável |
| 19 | `reach_49f8e49636` | 0,404–0,539 | 16–25 | 62,1% | instável |
| 20 | `reach_ff27f5ada1` | 0,381–0,531 | 14–33 | 43,8% | instável |

A leitura `robust` vale para o **ranking**, não para acurácia. O Monte Carlo
não repara viés de alerta, erro de modelo, mistura de pixel ou erro de
geometria; ele mede a sensibilidade do ranking aos eixos declarados. O
portfólio não é reotimizado em cada sorteio.

### 4.7 Validação, integridade e v4 intocada

| Item | Resultado |
|---|---|
| V1–V18 | **114 checagens · 0 FAIL · 9 WARN** · `PASS_WITH_WARNS` |
| Consistência V1–V18 (fora V7) | 113 checagens · 0 FAIL · 8 WARN |
| V7 (crosscheck CBERS) na v5 | 1 checagem · 0 FAIL · 1 WARN (sem `crosscheck.json` nesta versão) |
| V13 / V14 / V15 / V16 / V17 | 0 FAIL (V13: convergência da v4; V14–V17 com WARNs herdados) |
| V18 | **0 FAIL**; 10 hashes conferem; v4 `latest`; v5 `frozen`/`candidate` |
| Freeze | 10 artefatos com SHA-256 em `freeze.json` |
| v4 | 144 trechos, **V1–V12**: 456 checagens, 143 FAIL (todos V7), 266 WARN |

WARNs desta build, todos declarados:

- V2: duas janelas com `n_cenas=2 < top_n=3` (déficit de cobertura).
- V3: recuperação `pos→regen` comparável em 70/78.
- V4: sem `sr_summary` (versão sem SR).
- V7: sem `crosscheck.json` (Fase A não rodada para esta versão).
- V5: rios mistos e ordens OSM não sequenciais.
- V6: pesos SR fora do alcance; gap de proveniência de IDs de cenas STAC.

A v4 continua com bandas `15/26/67/36`, confiança `140 low / 1 medium /
3 high`, escore médio 0,5220. O V7 da v4 (CBERS 2026) tem **143 FAIL
absolutos** e Spearman **0,226**; o veredito global da v4 é `FAIL` por causa
exclusiva do V7, enquanto a consistência V1–V6 + V8–V12 fecha **0 FAIL**.
Isso é uma limitação conhecida e declarada, não um número escondido.

### 4.8 v4 e v5 lado a lado (sem comparação ingênua)

| Item | v4 (`latest`) | v5 (candidata congelada) |
|---|---:|---:|
| Trechos | 144 | 78 (piloto) |
| Escore médio | 0,5220 | 0,3513 |
| Bandas | 15 / 26 / 67 / 36 | 8 / 16 / 34 / 20 |
| Confiança | 140 low / 1 med / 3 high | 4 low / 1 med / 73 high |
| Geometria | buffer fixo 200 m | buffer variável + HAND + máscaras |
| Sinal | S2 + janelas | S1 + índices + série + gap-fill |
| Conectividade | vizinho-de-rio | paisagem MapBiomas |
| Custo | heurística de área | acesso OSM + declive DEM |
| Incerteza | bootstrap de pixel + sensibilidade de pesos (V12) | + Monte Carlo de pesos/insumos/geometria |
| Status | promovida como baseline pré-campo | congelada como candidata |

**A comparação de escore médio entre v4 e v5 não é maçã-com-maçã:** o
conjunto de trechos é diferente (144 vs 78), a geometria e o sinal mudam, e
as bandas são relativas a cada distribuição. A tabela serve para orientar a
leitura, não para declarar “a v5 é melhor”.

## 5. O que os resultados sustentam

### 5.1 Sustentam

1. **Reprodutibilidade:** comandos, seeds, hashes e manifestos permitem
   refazer o build sintético e verificar os artefatos publicados.
2. **Consistência interna:** V1–V18 sem FAIL; V18 reconcilia hashes,
   escores, bandas, componentes, CI e portfólio com a fonte.
3. **Robustez do ranking:** top-20 combinado mantém 90,5% e tau 0,908 sob
   pesos, insumos e geometria; seis posições da cauda são instáveis e
   estão marcadas.
4. **Cobertura e ablação:** cada fase tem cobertura declarada e ablação
   pareada; o efeito de geometria, sinal, conectividade e custo é medido
   separadamente.
5. **Transparência de limites:** piloto de 78 trechos, OSM/DEM aproximados,
   MapBiomas renderizado, ausência de SOS/GLAD e V7 fraco estão publicados.
6. **Congelamento:** a v5 não é editada após o freeze; mudanças exigem v6.

### 5.2 Não sustentam

1. **Acurácia:** não há verdade de campo; nenhum número deste relatório é
   precisão/recall contra campo.
2. **Validade convergente forte da v5:** a convergência externa medida é da
   v4 e é fraca; a v5 tem apenas ablações internas.
3. **Extrapolação para a bacia:** o piloto é 37,4% da área; a bacia inteira
   só entra na cobertura da rede ANA.
4. **Diagnóstico ecológico:** conectividade, regeneração e custo são
   hipóteses de planejamento, não diagnóstico validado.
5. **Otimização global:** o portfólio é heurístico e o custo é relativo.
6. **Incerteza total:** o Monte Carlo cobre pesos, insumos e geometria
   declarados; não cobre todos os erros de dados, modelo ou campo.
7. **Publicação imediata:** o relatório ainda precisa de revisão interna e
   não é submissão a periódico.

## 6. Limitações consolidadas

### 6.1 Evidência e desenho

- **Sem campo:** a v5 não pode ser chamada de acurada; a alegação máxima é
  validade convergente + robustez + reprodutibilidade.
- **Piloto:** 78 trechos do baixo Taquari + afluentes; 26 trechos foram
  descartados por máscara pequena. Não extrapolar para a bacia.
- **Convergência externa da v4:** IoU baixo, alertas com precisão baixa no
  buffer de 200 m, Hansen fraco; a v5 não tem convergência externa própria.
- **Blocos:** 14 blocos de 5 km; a grade equiretangular com
  `reference_lat=-30,0` é aproximada. Blocos com tamanhos diferentes pesam
  igualmente no bootstrap.
- **Tempo:** MapBiomas é anual (2025) e a v4 usa janelas 2023/2026; a
  defasagem é uma limitação do confronto.

### 6.2 Dados e geometria

- ANA/BHO é unifilar, 1:250.000, generalizada e defasada; não traz largura.
- A largura OSM cobre 45/78 trechos; onde falta, fallback de 200 m e APP
  legal `null`, nunca um chute.
- HAND euclidiano, sem roteamento de fluxo; DEM GLO-30 é DSM (dossel e
  edificações). A sensibilidade 2/5/10 m é publicada.
- MapBiomas não entrou nas máscaras da geometria (COG público indisponível
  sem credencial); as máscaras usam OSM/ANA e são conservadoras.
- A imagem MapBiomas da conectividade é renderizada (~34×39 m), não o COG
  de 30 m; a classe anual é 2025.
- OSM é esparso/desatualizado no rural; a distância à via é aproximação,
  não levantamento de acesso.
- DEM de acesso ~30 m inclui dossel/edificações; declive é indicativo.

### 6.3 Sinal

- Landsat 30 m reamostrado para 10 m não é uma segunda cena de 10 m.
- A interpolação só preenche lacuna interna curta; não é observação e não
  conta como cena.
- Sentinel-1 RTC não tem normalização por ângulo nesta build; C-band
  satura em dossel denso.
- Há duas calibrações declaradas: escore na ponte v4 (NDVI sem offset +
  Landsat) e camadas de sinal na reflectância corrigida. Unificar exige
  recalibrar limiares/bandas em v6.
- Série anual não captura fenologia intra-anual; a quebra é descritiva, sem
  p-valor.

### 6.4 Conectividade, custo e portfólio

- Fragmento ≥ 1 ha, aresta ≤ 500 m e referências 50%/60%/500 m são
  heurísticas; não são limiares legais/ecológicos validados.
- O grafo usa vão de Voronoi (erro ≤ 1 px), não distância geodésica exata.
- O `score_ci` da conectividade é herdado e deslocado; a incerteza do
  componente não é propagada.
- O custo não tem tabela real, moeda ou cotação; não é orçamento.
- O portfólio é guloso + busca local; não é ótimo global.
- O Monte Carlo não reotimiza o portfólio; mede a estabilidade do top-20 por
  escore.
- A cauda do top-20 (14ª–20ª) é instável e deve ser tratada como hipótese
  de campo, não como certeza operacional.
- **Potencial de regeneração:** não há um modelo dedicado nesta candidata;
  o benefício do portfólio usa proximidade/isolamento como proxy. A
  regeneração efetiva é hipótese de campo, não diagnóstico.

### 6.5 Governança e publicação

- Licença do MapBiomas Alerta a confirmar; SOS sem autorização; GLAD/RADD
  sem chave/footprint.
- k mínimo do CAR, uso comercial do FABDEM (quando aplicável), provedor de
  tiles, escala ANA e footprint GLAD/RADD continuam decisões pendentes do
  inventário.
- Não publicar dado de propriedade/CAR, coordenada de acesso privado, nome
  de proprietário ou geometria sensível.
- A v4 tem V7 fraco (143 FAIL absolutos; Spearman 0,226) e confiança
  saturada (140 low). A v5 reduz a saturação, mas não valida o V7.

### 6.6 Pendências v6 (fora desta correção)

Estas três frentes mudam modelo, alvo ou escopo e **não** entram na v5
congelada; ficam para a v6, em pasta nova, com diff explícito e nova
validação:

- **Potencial de regeneração no escore:** hoje é proxy de
  proximidade/isolamento no portfólio, não componente do índice. Incorporá-lo
  muda a fórmula e exige recalibrar pesos/cortes.
- **Integração de S1/EVI no escore:** a v5 usa S1/NDMI/EVI/SAVI como
  observação e ablação; o escore continua na ponte v4. Usar esses sinais no
  índice é mudança de modelo, não de dado.
- **APP legal no crosscheck CAR:** a camada pública do CAR é de imóveis, não
  de APP declarada. Trocar a referência exige outra fonte/contrato,
  autorização e validação própria.

Justificativa: o congelamento é o que permite o campo validar um alvo fixo;
qualquer ajuste de pesos, componentes ou referência antes do campo invalidaria
a v5. A correção de review mantém escore, pesos e cortes intactos.

## 7. Protocolo de campo (pré-registrado)

O protocolo completo está em
[`01-protocolo-campo.md`](01-protocolo-campo.md); o kit, em
[`02-kit-campo.md`](02-kit-campo.md). O resumo abaixo é o que o relatório
técnico precisa declarar antes da campanha.

### 7.1 Hipóteses

- **H1 (ordenação):** a proporção de trechos que necessitam restauração
  cresce de Baixa → Média → Alta → Urgente.
- **H2 (precisão operacional):** a precisão de Urgente+Alta para
  “necessita restauração” é maior que a prevalência geral; reportar o limite
  inferior do IC95%.
- **H3 (rank):** o escore contínuo tem associação positiva com a severidade
  ordinal de campo (Spearman > 0), com IC por bloco.
- **H4 (calibração):** a proporção observada é monotônica nos decis de
  escore; desvios são reportados, não corrigidos.

Não há hipótese de acurácia global: o máximo é validade convergente +
incerteza.

### 7.2 Desenho e cegamento

- Universo: todos os trechos da v5 congelada; unidade amostral = trecho
  (~500 m); unidade de análise para IC = bloco espacial.
- Estratos: quatro bandas relativas; alocação **igual por estrato**;
  alvo de **20 por banda** ou censo quando a banda tiver menos de 20. Com a
  distribuição da v4, isso dá **75** trechos; mínimo aceitável 60, máximo
  100 quando houver estoque.
- Sorteio reproduzível com seed pública **`v5-campo-2026-11`**; códigos
  opacos com seed **`v5-campo-codigos-2026-11`**; lista selada. A equipe de
  campo vê apenas código, coordenadas, acesso e ficha — nunca banda, score,
  rank ou mapa de prioridade.
- O mapa código → `id`/banda fica com o analista e só é aberto após o
  **data lock**.

### 7.3 Medição e desfechos

- 3 parcelas de 10 × 10 m por trecho (início, meio, fim), no buffer ripário;
  deslocamento perpendicular de até 30 m se necessário, registrado.
- Medir: cobertura de lenhosas nativas (%), altura de dossel, regeneração,
  exóticas, solo exposto, erosão, água/largura do canal, uso do entorno,
  ameaças e evidência de restauração.
- **Primário:** `degradado` = cobertura média de lenhosas nativas < 30%.
- **Co-primário operacional:** `necessita_restauracao` = degradado **ou**
  (cobertura nativa < 50% e ao menos um indicador: erosão severa, exóticas
  ≥ 50%, regeneração ausente, solo exposto ≥ 30%).
- QA: treinamento de 2 dias + piloto em 5 trechos fora da amostra; 10% dos
  trechos revisitados por outra dupla; kappa < 0,60 no primário exige
  reforço e registro.

### 7.4 Análise e critérios

- **PPV de Urgente+Alta** para `necessita_restauracao`, ponderada por
  estrato; precisão não ponderada por banda como transparência.
- Recall, matriz de confusão 4×2, precisão por banda com Wilson, Spearman/
  tau-b, top-20, calibração por banda/decil e Brier ponderado.
- IC primário: bootstrap por bloco de 5 km, **10.000** reamostragens,
  seed **`v5-campo-bootstrap-2026-11`**, IC percentílico 95%; sensibilidade
  com blocos de 2,5/10 km.
- **Critérios pré-registrados:** se o IC de `PPV_UA` incluir 0,50 ou menos,
  a v5 não pode ser chamada de validada; se o limite inferior for ≥ 0,60 e
  o de recall ≥ 0,50, o ranking pode ser usado para triagem com ressalva.
  IC largo é “inconclusivo”, não “negativo”.
- Campo não ajusta pesos/cortes. Se a calibração for ruim, a decisão é v6
  com nova validação, não remendo na v5.

### 7.5 Cronograma e governança

- T0: v5 congelada + protocolo registrado; lista sorteada e selada; kits.
- T0 + 2 semanas: treinamento/piloto; T0 + 4–10 semanas: campo;
  T0 + 10–12: digitação/QA; T0 + 12: data lock; T0 + 12–14: análise;
  T0 + 16: relatório técnico + pacote de reprodutibilidade.
- Janela alvo: estação seca (jun–set) do primeiro ano após o congelamento.
- Data lock antes de abrir a chave; emendas datadas; análise primária segue
  o protocolo original.
- Privacidade: sem nome de proprietário, CAR, limite de imóvel ou
  coordenada de acesso privado no payload público.

## 8. Reprodutibilidade

### 8.1 Pacote versionado

O pacote fica em [`v2_validation/repro_v5/`](../../v2_validation/repro_v5/):

| Arquivo | Conteúdo |
|---|---|
| `README.md` | guia do pacote, ambiente, caches e limites |
| `manifest.json` | versões, seeds, hashes, comandos e lista de artefatos |
| `SHA256SUMS` | checksums dos artefatos e evidências versionadas |

Os artefatos pesados de entrada (BHO 1,1 GB, tiles DEM, cenas S2/S1/Landsat,
snapshots OSM) **não** são versionados; os caches ficam fora do repo. O que é
versionado é o resultado congelado e a evidência suficiente para auditar e
refazer o contrato sintético.

### 8.2 Verificação dos hashes

```bash
# do root do repo
sha256sum -c v2_validation/repro_v5/SHA256SUMS
```

O comando confere os 10 artefatos do `freeze.json`, o espelho do frontend,
a validação da v5, os artefatos da v4 e as evidências parciais. O
`freeze.json` é a fonte canônica; qualquer divergência é uma nova versão,
não uma edição da v5.

### 8.3 Cadeia sintética (sem rede/geo)

```bash
# 1) previews sintéticas, mesmo contrato e gates
python backend/jobs/build_v5_geometry.py --synthetic 12 --seed 7 \
  --out /tmp/v5repro/taquari/v5-geometria
python backend/jobs/build_v5_signal.py --synthetic 12 --seed 7 \
  --out /tmp/v5repro/taquari/v5-sinal
python backend/jobs/build_v5_connectivity.py --synthetic 12 --seed 7 \
  --out /tmp/v5repro/taquari/v5-conectividade
python backend/jobs/build_v5_portfolio.py --synthetic 12 --seed 7 \
  --out /tmp/v5repro/taquari/v5-portfolio

# 2) validação de cada preview
for v in v5-geometria v5-sinal v5-conectividade v5-portfolio; do
  python backend/jobs/validate_basin.py --basin taquari --version "$v" \
    --data-root /tmp/v5repro \
    --out "/tmp/v5repro/taquari/$v/validation.json"
done

# 3) freeze sintético e V18
python backend/jobs/build_v5_freeze.py --synthetic 24 --seed 7 \
  --out /tmp/v5repro/taquari/v5
```

O caminho sintético exercita contrato, artefatos e gates, mas **não**
reproduz os números reais do piloto (não há rede, cenas ou MapBiomas).

### 8.4 Cadeia real (rede e caches pesados)

Ordem dos builds, a partir da v4 publicada:

```bash
# convergência da v4 (cache em /tmp/orbee-jobs/convergence)
python backend/jobs/convergence_v4.py --offline \
  --reaches backend/data/basins/taquari/v4/reaches.geojson \
  --out v2_validation/convergencia_v4.json

# geometria (BHO, GLO-30, OSM; caches em ~/.cache/orbee-jobs/geometry
# e /tmp/orbee-jobs/geometry)
python backend/jobs/build_v5_geometry.py --basin taquari \
  --max-main 64 --max-trib 40 --workers 2 \
  --out backend/data/basins/taquari/v5-geometria

# sinal (S2/S1/Landsat; cache em /tmp/orbee-jobs/signal)
python backend/jobs/build_v5_signal.py --basin taquari --workers 4 \
  --out backend/data/basins/taquari/v5-sinal

# conectividade (PNG MapBiomas; cache em /tmp/orbee-jobs/connectivity)
python backend/jobs/build_v5_connectivity.py --basin taquari --publish

# acesso/declive e portfólio (OSM/DEM; cache em /tmp/orbee-jobs/field)
python backend/jobs/build_field.py --basin taquari \
  --version v5-portfolio --margin-m 3000
python backend/jobs/build_v5_portfolio.py --basin taquari --publish

# freeze da v5 (sem rede; lê a v5-portfolio)
python backend/jobs/build_v5_freeze.py --basin taquari --publish

# validação final
python backend/jobs/validate_basin.py --basin taquari --version v5 \
  --out backend/data/basins/taquari/v5/validation.json
```

Cada preview também tem `validation.json` próprio; os relatórios parciais
trazem o comando específico. O ambiente usado nos builds foi Python 3.12
com `backend/requirements.txt` e `backend/jobs/requirements.txt`; o venv
`/tmp/atesto-v5-venv` é local e não versionado. As seeds e a versão mínima
estão no `manifest.json` do pacote.

### 8.5 Testes e build

Como este ticket é **docs-only** (relatório, índice e manifesto; nenhum
arquivo de backend/frontend/dados), não há rebuild de produção. A
verificação de regressão do repositório é:

```bash
cd backend && python -m pytest tests -q
cd frontend && VITE_V2_STATIC=1 npm run build
```

Os resultados da execução feita para este relatório estão na seção 10.

## 9. Status de revisão e promoção

| Etapa | Status | Evidência / pendência |
|---|---|---|
| Consolidação do relatório | concluída | este documento + pacote `v2_validation/repro_v5/` |
| Verificação de hashes | concluída | `sha256sum -c v2_validation/repro_v5/SHA256SUMS` |
| Revisão interna | **pendente** | checklist abaixo; nome/data do revisor |
| Revisão externa | não iniciada | depende da revisão interna |
| Submissão a periódico | **fora de escopo** | este é um relatório técnico/preprint |
| Campanha de campo | não iniciada | protocolo pré-registrado em `01-protocolo-campo.md` |
| Promoção da v5 a `latest` | **não** | depende do campo + decisão explícita do responsável |

Checklist de revisão interna:

- [x] Escopo e linguagem de alegação revisados (sem “acurácia” sem campo).
- [x] Números reconciliados com `freeze.json`, `validation.json` e
      relatórios parciais.
- [x] Hashes dos artefatos e espelhos conferidos.
- [x] Limitações e licenças pendentes declaradas.
- [ ] Revisor interno independente (nome/data).
- [ ] Decisão do responsável sobre compartilhamento externo.
- [ ] Data da campanha de campo e lista sorteada/selada.

**Promoção:** a v5 é candidata congelada; a v4 é `latest`. A promoção
depende do campo e de decisão explícita do responsável, nunca de reajuste
do alvo depois de ver os dados. Se o campo mostrar calibração ruim, a
decisão é v6, não edição da v5.

## 10. Verificação executada neste ticket

- `git fetch origin` e verificação de ancestralidade:
  `origin/feat/metodologia-v5` (`6d5dfa4f`) é ancestral do HEAD.
- Cadeia sintética completa (`--synthetic 12`, seed 7) para geometria,
  sinal, conectividade e portfólio; validação de cada preview:
  - v5-geometria: `PASS_WITH_WARNS` (0 FAIL);
  - v5-sinal: `PASS_WITH_WARNS` (0 FAIL);
  - v5-conectividade: `PASS_WITH_WARNS` (0 FAIL);
  - v5-portfolio: `PASS_WITH_WARNS` (0 FAIL);
  - v5 freeze sintético: `PASS_WITH_WARNS` (0 FAIL).
- `pytest backend/tests -q`: **336 passed**, 51 warnings, 20,90 s.
- `VITE_V2_STATIC=1 npm run build`: tentativa registrada, bloqueada no
  worktree por `vite: Permission denied` (o `node_modules/.bin/vite`
  versionado não tem bit de execução) e, ao chamar o Vite direto, por
  ausência de `@rollup/rollup-linux-x64-gnu` no `node_modules` versionado.
  Nenhum arquivo de frontend foi alterado; o build não é requisito deste
  ticket docs-only.
- `bin/atesto-gate-required --base origin/feat/metodologia-v5`: exit 1
  (diff fora do domínio de risco), portanto nenhuma evidência Atesto é
  exigida para este ticket.
- `sha256sum -c v2_validation/repro_v5/SHA256SUMS`: **55/55 OK**.

## 11. Referências e atribuições

### 11.1 Documentos internos

- [`00-inventario-dados.md`](00-inventario-dados.md) — fontes, licenças e
  decisões pendentes.
- [`01-protocolo-campo.md`](01-protocolo-campo.md) — protocolo completo.
- [`02-kit-campo.md`](02-kit-campo.md) — kit por trecho.
- [`03-congelamento-v4.md`](03-congelamento-v4.md) — baseline v4.
- [`04-harness-convergencia.md`](04-harness-convergencia.md) — métricas e
  bootstrap por bloco.
- [`05-geometria-riparia.md`](05-geometria-riparia.md) — prefactor ripário.
- [`05-modo-campo.md`](05-modo-campo.md) — modo campo.
- [`05-sinal-prefactor.md`](05-sinal-prefactor.md) — prefactor de sinal.
- [`06-convergencia-v4.md`](06-convergencia-v4.md) — relatório da v4.
- [`06-geometria-v5.md`](06-geometria-v5.md) — método da geometria.
- [`06-sinal-v5.md`](06-sinal-v5.md) — método do sinal.
- [`07-conectividade-v5.md`](07-conectividade-v5.md) — conectividade.
- [`08-portfolio-v5.md`](08-portfolio-v5.md) — custo e portfólio.
- [`09-congelamento-v5.md`](09-congelamento-v5.md) — nota de congelamento.
- [`relatorio_v5_final.md`](../../v2_validation/relatorio_v5_final.md)
  — incerteza e validação final.
- [`relatorio_v4_v5_geometria.md`](../../v2_validation/relatorio_v4_v5_geometria.md),
  [`relatorio_v4_v5_sinal.md`](../../v2_validation/relatorio_v4_v5_sinal.md),
  [`relatorio_v4_v5_conectividade.md`](../../v2_validation/relatorio_v4_v5_conectividade.md),
  [`relatorio_v4_v5_portfolio.md`](../../v2_validation/relatorio_v4_v5_portfolio.md)
  — relatórios parciais.

### 11.2 Evidências versionadas

- `backend/data/basins/taquari/v5/` e espelho
  `frontend/public/data/basins/taquari/v5/` — 12 arquivos (10 hashes do
  freeze + `freeze.json` + `validation.json`).
- `backend/data/basins/taquari/v4/` — baseline congelada.
- `v2_validation/convergencia_v4.json` e
  `v2_validation/evidencias/convergencia_v4.png` — convergência.
- `v2_validation/evidencias/taquari_v5_geometria_*.json`,
  `taquari_v5_sinal_*.json`, `taquari_v5_conectividade_*.json`,
  `taquari_v5_portfolio_*.json` — evidências por fase.
- `v2_validation/evidencias/taquari_v5_final_*.json` — incerteza, freeze,
  portfólio, sumário e validação final.
- `v2_validation/repro_v5/` — pacote de reprodutibilidade.

### 11.3 Atribuições

- **MapBiomas:** “Projeto MapBiomas — Coleção 11 do Mapeamento Anual de
  Cobertura e Uso da Terra do Brasil”, CC BY 4.0.
- **MapBiomas Alerta:** alertas publicados; usados apenas como métricas
  agregadas, sem redistribuição de geometria.
- **Hansen/GFW:** Hansen et al., Global Forest Change GFC-2024-v1.12,
  CC BY 4.0.
- **ANA/BHO:** dados abertos ANA; BHO 2017 v2.3.
- **Copernicus DEM:** GLO-30 Public (2024_1), © DLR/Airbus, atribuição.
- **OpenStreetMap:** © OpenStreetMap contributors, ODbL 1.0.
- **Sentinel-1/2:** ESA/Copernicus, dados abertos.
- **Landsat:** USGS/NASA, domínio público.
- **Mapzen Terrain Tiles / SRTM:** CC-BY 4.0.
- **CAR/SICAR:** dado público com restrições de privacidade (LGPD);
  publicado apenas agregado por bloco.
- **Lei 12.651/2012:** faixas marginais de APP (art. 4º, I).
