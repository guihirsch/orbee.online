# Convergência da v4 — validade convergente, não acurácia

**Ticket:** #17 · **Spec pai:** #15 · **Data da análise:** 2026-11-29 · **Branch:** `guihirsch/t17-convergencia-v4` · **Commit:** `4b7b8b41`

**Artefato:** `v2_validation/convergencia_v4.json` · **Figura:** `v2_validation/evidencias/convergencia_v4.png` · **Harness:** `backend/app/services/convergence.py` (#16)

Este documento confronta o ranking **congelado** da v4 com mapas independentes. Ele **não altera** score, banda, geometria ou dado v1–v4. Sem verdade de campo, o resultado é **validade convergente**, não acurácia: a frase permitida é “concorda com X em Y”, nunca “acerta Y%”.

## Resumo executivo

- **MapBiomas (classe):** IoU 0.255 ([0.149, 0.337]); precisão de Urgente/Alta 0.585; n=144.
- **MapBiomas (transição 2023→2025):** IoU 0.200 ([0.097, 0.300]); n=144.
- **Alertas (buffer 200 m):** precisão 0.024 (tp 1/41); n=144.
- **Alertas (1 km, sensibilidade):** precisão 0.146; o alvo muda com o raio.
- **Hansen/GFW:** Spearman 0.165 ([-0.056, 0.371]); IoU binário 0.136.
- **CAR agregado:** cobertura por bloco 6.8%–77.6%, k≥5; a camada pública é de imóveis, não de APP declarada.
- **SOS:** não usada sem autorização; **GLAD/RADD:** indisponíveis sem chave do GFW. **OSM:** só contexto. **Score da v4:** inalterado.

## Desenho

| Item | Valor |
|---|---|
| Unidade primária | trecho da v4 (144) |
| Buffer | 200 m (o mesmo do build v4) |
| Blocos espaciais | 14 blocos de 5 km com `reference_lat=-30.0` fixo; a doc do #16 registra 15 com a mediana da entrada |
| Sensibilidade de bloco | 2,5 km / 5 km / 10 km |
| Seed / draws | 42 / 1000 |
| IC | 95% percentílico |
| Latitude de referência | -30.0 |
| Bandas positivas | Urgente, Alta |
| Top-k | 20 |
| MapBiomas | Coleção 11, 2023 e 2025 (30 m) |
| Alertas | MapBiomas Alerta 2023-06-01..2026-08-31 |
| Hansen/GFW | GFC-2024-v1.12, lossyear 2023/2024 |
| CAR | WFS SICAR RS agregado por bloco, k≥5 |
| OSM | landuse como contexto (Overpass) |
| SOS | não usada (sem autorização) |
| GLAD/RADD | não usados (sem chave/footprint) |

## Fontes usadas, recusadas e limitações

| Fonte | Produto | Status | n | Licença | Limitação principal |
|---|---|---|---|---|---|
| mapbiomas | MapBiomas Collection 11 (30 m, 1985-2025), Coverage 30m | used | 144 | CC BY 4.0 | Mapa anual de 30 m; ano 2025 é o mais recente e não coincide com as janelas 2023/2026 da v4. Classes generalizadas; pastagem, silvicultura e vegetação secund… |
| mapbiomas_alerta | MapBiomas Alerta (alertas publicados) | used | 144 | Creative Commons (versão a confirmar; derivados só agregados) | Alerta é positivo enviesado a eventos visíveis; não mede recall nem verdade completa. Polígonos pequenos: no buffer de 200 m poucos alertas intersectam; a pr… |
| hansen_gfw | Hansen/GFW Global Forest Change GFC-2024-v1.12 | used | 144 | CC BY 4.0 | Perda anual de dossel definida pelo produto; não é degradação nem ganho. 30 m e limiar de tree cover próprio; comparação com MapBiomas não é maçã-com-maçã. 2… |
| sos_mata_atlantica | Atlas/SAD SOS Mata Atlântica | refused | 0 | sem licença aberta explícita; autorização necessária | Não usada: a política do spec #15/inventário exige autorização formal antes de usar ou publicar derivados. Nenhuma camada, geometria ou métrica SOS foi baixa… |
| glad_radd | GLAD Alerts / RADD via Global Forest Watch | unavailable | 0 | CC BY 4.0 (quando acessível) | Não usados: a API do GFW respondeu 403 por falta de chave. GLAD/RADD podem não cobrir a Mata Atlântica gaúcha; registrar a ausência em vez de reportar zero. |
| car_sicar | CAR/SICAR RS (imóveis rurais, agregado por bloco) | used_aggregated | 144 | dado público com restrições de privacidade (LGPD) | Autodeclarado, incompleto e desatualizado; não é validação fundiária. A camada pública usada é de imóveis, não de APP declarada; a sobreposição é proxy de pr… |
| osm_landuse | OpenStreetMap landuse (contexto) | context_only | 144 | ODbL 1.0; © OpenStreetMap contributors | OSM não é verdade ecológica nem APP legal; completude rural é esparsa e variável. landuse é usado só como contexto de acesso/uso, nunca como referência de ac… |

Na tabela, `n` é o número de **trechos avaliados** com a fonte; contagens de alertas e de imóveis aparecem nas seções 2 e 5. O detalhamento por fonte fica em `sources` no JSON. Dados brutos de CAR/OSM/alerta não são versionados; o artefato publica apenas agregados e métricas.

## Resultados

### 1. MapBiomas (classe e transição)

A tabela por banda mostra a composição média do buffer entre pixels de **terra** (água e nodata fora do denominador). A transição é a fração de pixels de terra que eram floresta em 2023 e viraram não-floresta em 2025, com núcleo 3×3 para reduzir ruído de borda.

| Banda | n | Floresta (terra) | Agro/silvi (terra) | Transição 23→25 | Hansen 23/24 | Alertas/trecho |
|---|---|---|---|---|---|---|
| Urgente | 15 | 6.8% | 84.2% | 1.8% | 1.9% | 0.00 |
| Alta | 26 | 7.5% | 80.5% | 3.3% | 1.1% | 0.04 |
| Média | 67 | 10.1% | 80.1% | 3.9% | 1.7% | 0.10 |
| Baixa | 36 | 12.4% | 84.0% | 2.9% | 0.9% | 0.06 |

Métricas de conjunto (Urgente+Alta como predito):

| Referência | n | tp | fp | tn | fn | IoU | IC95% IoU | Precisão | Recall |
|---|---|---|---|---|---|---|---|---|---|
| mapbiomas_agro_intenso | 144 | 24 | 17 | 50 | 53 | 0.255 | [0.149, 0.337] | 0.585 | 0.312 |
| mapbiomas_transicao | 144 | 17 | 24 | 59 | 44 | 0.200 | [0.097, 0.300] | 0.415 | 0.279 |

| Referência contínua | n | direction | Spearman | IC95% | tau-b | top-k | k |
|---|---|---|---|---|---|---|---|
| mapbiomas_floresta | 144 | -1 | 0.146 | [-0.088, 0.380] | 0.097 | 0.150 | 20 |
| mapbiomas_perda | 144 | 1 | 0.074 | [-0.148, 0.289] | 0.054 | 0.100 | 20 |

O binário de classe usa **agro/silvicultura ≥ 85% da terra** (terço superior; limiar definido no código antes do cálculo final) para evitar o caso degenerado “todo trecho é não-floresta”. A fração contínua de floresta é publicada com `direction=-1`.

O IoU de MapBiomas é baixo e a classe é quase degenerada na bacia (a maior parte da terra é agro/silvicultura). A referência de **transição** é mais informativa, mas ainda tem IoU modesto. Isso é um resultado, não um erro a corrigir: a v4 mede dano/regeneração ripária, não conversão de cobertura.

### 2. Alertas (MapBiomas Alerta)

Foram encontrados **23** alertas no recorte e janela; **10** trechos têm ao menos um alerta dentro do buffer de 200 m. A tabela mede precisão de Urgente/Alta contra alerta — alerta é positivo enviesado, não verdade completa. O recall da tabela é apenas descritivo; a métrica-alvo é a precisão.

| Referência | n | tp | fp | tn | fn | IoU | IC95% IoU | Precisão | Recall |
|---|---|---|---|---|---|---|---|---|---|
| alertas_mapbiomas | 144 | 1 | 40 | 94 | 9 | 0.020 | [0.000, 0.073] | 0.024 | 0.100 |

| Banda prevista | n previsto | n positivo (alerta) | tp | fp | Precisão |
|---|---|---|---|---|---|
| Urgente | 15 | 0 | 0 | 15 | 0.000 |
| Alta | 26 | 1 | 1 | 25 | 0.038 |
| Urgente+Alta | 41 | 10 | 1 | 40 | 0.024 |

| Raio do buffer | n positivo | n previsto | tp | fp | Precisão |
|---|---|---|---|---|---|
| 200 m | 10 | 41 | 1 | 40 | 0.024 |
| 500 m | 16 | 41 | 1 | 40 | 0.024 |
| 1000 m | 31 | 41 | 6 | 35 | 0.146 |
| 2000 m | 78 | 41 | 19 | 22 | 0.463 |

A precisão é muito baixa no buffer de 200 m e cresce com o raio: alertas de desmatamento não são específicos de APP ripária e muitos polígonos ficam fora da faixa. O resultado não deve ser lido como “a v4 erra 95%”: é uma discordância entre alvos (dano ripário vs desmatamento detectado), com n pequeno.

### 3. Hansen/GFW

A perda Hansen é a fração do buffer com `lossyear` 2023/2024. O rank usa a fração contínua; o binário usa perda ≥ 1% do buffer.

| Referência contínua | n | direction | Spearman | IC95% | tau-b | top-k | k |
|---|---|---|---|---|---|---|---|
| hansen_perda | 144 | 1 | 0.165 | [-0.056, 0.371] | 0.128 | 0.150 | 20 |

| Referência | n | tp | fp | tn | fn | IoU | IC95% IoU | Precisão | Recall |
|---|---|---|---|---|---|---|---|---|---|
| hansen_perda_bin | 144 | 11 | 30 | 63 | 40 | 0.136 | [0.044, 0.235] | 0.268 | 0.216 |

Hansen mostra a convergência mais clara entre as referências (Spearman positivo, IC cruzando zero no limite), mas ainda fraca. A perda de dossel não é degradação fina nem dano de enchente.

### 4. SOS Mata Atlântica, GLAD e RADD

**SOS Mata Atlântica:** não usada. O inventário (#16) registra que não há licença aberta explícita e que a política do spec #15 é pedir autorização antes de usar ou publicar derivados. Nenhuma camada, geometria ou métrica SOS foi baixada; Hansen/GFW e MapBiomas cobrem a referência de perda.

**GLAD/RADD:** não usados. A API do Global Forest Watch respondeu 403 por falta de chave; o footprint regional também não foi confirmado. Registrado como ausência, não como zero.

### 5. CAR/SICAR (agregado)

A camada pública `sicar:sicar_imoveis_rs` tem **4455** imóveis no recorte. A sobreposição é calculada por bloco de 5 km; blocos com menos de 5 imóveis são suprimidos. O artefato **não** publica código, titular, limite ou atributo de imóvel.

| Bloco | Status | n imóveis | Cobertura | Área CAR (ha) | Regra |
|---|---|---|---|---|---|
| b-1000:-652 | ok | 260 | 0.621 | 1559.8 | k≥5 |
| b-1000:-653 | ok | 336 | 0.740 | 1859.6 | k≥5 |
| b-1000:-654 | ok | 362 | 0.708 | 1776.7 | k≥5 |
| b-1000:-655 | ok | 326 | 0.776 | 1947.8 | k≥5 |
| b-1001:-654 | ok | 217 | 0.434 | 1088.7 | k≥5 |
| b-1001:-655 | ok | 206 | 0.392 | 984.2 | k≥5 |
| b-1001:-656 | ok | 121 | 0.246 | 617.4 | k≥5 |
| b-1001:-657 | ok | 163 | 0.475 | 1191.6 | k≥5 |
| b-1001:-659 | ok | 155 | 0.438 | 1096.6 | k≥5 |
| b-1002:-656 | ok | 38 | 0.102 | 256.4 | k≥5 |
| b-1002:-657 | ok | 123 | 0.273 | 685.0 | k≥5 |
| b-1002:-658 | ok | 178 | 0.469 | 1175.6 | k≥5 |
| b-1002:-659 | ok | 108 | 0.383 | 960.1 | k≥5 |
| b-999:-652 | ok | 26 | 0.068 | 171.2 | k≥5 |

| Referência contínua | n | direction | Spearman | IC95% | tau-b | top-k | k |
|---|---|---|---|---|---|---|---|
| car_cobertura_bloco | 144 | 1 | 0.056 | [-0.191, 0.325] | 0.042 | 0.100 | 20 |

| Referência | n | tp | fp | tn | fn | IoU | IC95% IoU | Precisão | Recall |
|---|---|---|---|---|---|---|---|---|---|
| car_cobertura_alta | 144 | 20 | 21 | 51 | 52 | 0.215 | [0.043, 0.333] | 0.488 | 0.278 |

A camada usada é de **imóveis rurais**, não de APP declarada; a cobertura é um proxy de presença fundiária, não diagnóstico de APP. O CAR é autodeclarado e incompleto. A referência CAR é exploratória e não entra como verdade.

### 6. OSM `landuse` (contexto)

OSM entra apenas como contexto de uso/acesso; não é verdade ecológica nem APP legal. A tabela mostra contagem de polígonos `landuse` por bloco e trechos com interseção no buffer de 200 m.

| Bloco | n trechos | n landuse | trechos com landuse | Tipos |
|---|---|---|---|---|
| b-1002:-659 | 7 | 1 | 0 | cemetery (1) |
| b-1001:-659 | 10 | 4 | 0 | cemetery (3), quarry (1) |
| b-1002:-658 | 11 | 0 | 0 | — |
| b-1002:-657 | 11 | 15 | 0 | farmland (10), cemetery (2), recreation_ground (1), religious (1), forest (1) |
| b-1001:-657 | 2 | 22 | 2 | greenhouse_horticulture (5), forest (5), cemetery (4), recreation_ground (3), residential (2), industrial (1), greenfield (1), grass (1) |
| b-1002:-656 | 3 | 77 | 2 | grass (35), industrial (13), farmyard (7), aquaculture (7), cemetery (4), farmland (3), plant_nursery (3), residential (2) |
| b-1001:-656 | 15 | 62 | 10 | grass (29), industrial (6), residential (5), cemetery (5), forest (5), flowerbed (5), commercial (3), recreation_ground (2) |
| b-1001:-655 | 17 | 101 | 3 | farmland (25), grass (20), recreation_ground (12), meadow (10), forest (10), residential (8), industrial (4), commercial (3) |
| b-1000:-655 | 10 | 3 | 0 | cemetery (2), grass (1) |
| b-1001:-654 | 8 | 38 | 7 | farmland (27), cemetery (3), construction (2), basin (2), industrial (1), meadow (1), grass (1), brownfield (1) |
| b-1000:-654 | 19 | 19 | 0 | farmland (12), cemetery (3), industrial (1), recreation_ground (1), religious (1), basin (1) |
| b-1000:-653 | 16 | 3 | 0 | basin (2), cemetery (1) |
| b-1000:-652 | 14 | 9 | 3 | cemetery (3), industrial (3), residential (2), farmland (1) |
| b-999:-652 | 1 | 1 | 1 | cemetery (1) |

OSM: 474 elementos, 450 polígonos válidos; 28 trechos com landuse no buffer. A completude rural é esparsa.

## Métricas por bloco

| Bloco | n | Floresta | Agro/silvi | Transição | Hansen | CAR | IoU alerta |
|---|---|---|---|---|---|---|---|
| b-1002:-659 | 7 | 0.019 | 0.908 | 0.000 | 0.000 | 0.383 | 1.000 |
| b-1001:-659 | 10 | 0.131 | 0.831 | 0.018 | 0.001 | 0.438 | 0.000 |
| b-1002:-658 | 11 | 0.013 | 0.966 | 0.007 | 0.000 | 0.469 | 0.000 |
| b-1002:-657 | 11 | 0.161 | 0.688 | 0.014 | 0.028 | 0.273 | 0.250 |
| b-1001:-657 | 2 | 0.000 | 0.493 | 0.060 | 0.024 | 0.475 | 0.000 |
| b-1002:-656 | 3 | 0.153 | 0.646 | 0.067 | 0.017 | 0.102 | 0.000 |
| b-1001:-656 | 15 | 0.105 | 0.571 | 0.104 | 0.040 | 0.246 | 0.000 |
| b-1001:-655 | 17 | 0.149 | 0.841 | 0.049 | 0.016 | 0.392 | 0.000 |
| b-1000:-655 | 10 | 0.145 | 0.843 | 0.018 | 0.012 | 0.776 | 0.000 |
| b-1001:-654 | 8 | 0.050 | 0.729 | 0.035 | 0.033 | 0.434 | 0.000 |
| b-1000:-654 | 19 | 0.125 | 0.865 | 0.024 | 0.009 | 0.708 | 0.000 |
| b-1000:-653 | 16 | 0.057 | 0.943 | 0.021 | 0.005 | 0.740 | 0.000 |
| b-1000:-652 | 14 | 0.067 | 0.890 | 0.028 | 0.006 | 0.621 | 0.000 |
| b-999:-652 | 1 | 0.176 | 0.563 | 0.018 | 0.000 | 0.068 | 0.000 |

Blocos sem positivo previsto **e** sem referência positiva têm IoU 1,0 por convenção do harness (união vazia); isso não é evidência de concordância. A estimativa primária é o bootstrap por bloco, não a média dos blocos.

## Sensibilidade ao tamanho do bloco

| Métrica | Bloco | Estimativa | IC95% | n blocos | n trechos |
|---|---|---|---|---|---|
| mapbiomas_agro_intenso | 2500 m | 0.255 | [0.160, 0.362] | 29 | 144 |
| mapbiomas_agro_intenso | 5000 m | 0.255 | [0.149, 0.337] | 14 | 144 |
| mapbiomas_agro_intenso | 10000 m | 0.255 | [0.143, 0.324] | 7 | 144 |
| mapbiomas_transicao | 2500 m | 0.200 | [0.096, 0.308] | 29 | 144 |
| mapbiomas_transicao | 5000 m | 0.200 | [0.097, 0.300] | 14 | 144 |
| mapbiomas_transicao | 10000 m | 0.200 | [0.093, 0.328] | 7 | 144 |
| alertas_mapbiomas | 2500 m | 0.024 | [0.000, 0.079] | 29 | 144 |
| alertas_mapbiomas | 5000 m | 0.024 | [0.000, 0.094] | 14 | 144 |
| alertas_mapbiomas | 10000 m | 0.024 | [0.000, 0.088] | 7 | 144 |
| hansen_perda_bin | 2500 m | 0.136 | [0.039, 0.242] | 29 | 144 |
| hansen_perda_bin | 5000 m | 0.136 | [0.044, 0.235] | 14 | 144 |
| hansen_perda_bin | 10000 m | 0.136 | [0.048, 0.274] | 7 | 144 |
| mapbiomas_floresta | 2500 m | 0.146 | [-0.104, 0.392] | 29 | 144 |
| mapbiomas_floresta | 5000 m | 0.146 | [-0.088, 0.380] | 14 | 144 |
| mapbiomas_floresta | 10000 m | 0.146 | [-0.021, 0.304] | 7 | 144 |
| mapbiomas_perda | 2500 m | 0.074 | [-0.170, 0.305] | 29 | 144 |
| mapbiomas_perda | 5000 m | 0.074 | [-0.148, 0.289] | 14 | 144 |
| mapbiomas_perda | 10000 m | 0.074 | [-0.157, 0.285] | 7 | 144 |
| hansen_perda | 2500 m | 0.165 | [-0.081, 0.382] | 29 | 144 |
| hansen_perda | 5000 m | 0.165 | [-0.056, 0.371] | 14 | 144 |
| hansen_perda | 10000 m | 0.165 | [-0.090, 0.392] | 7 | 144 |
| car_cobertura_bloco | 2500 m | 0.056 | [-0.205, 0.324] | 29 | 144 |
| car_cobertura_bloco | 5000 m | 0.056 | [-0.191, 0.325] | 14 | 144 |
| car_cobertura_bloco | 10000 m | 0.056 | [-0.285, 0.324] | 7 | 144 |
| car_cobertura_alta | 2500 m | 0.215 | [0.098, 0.329] | 29 | 144 |
| car_cobertura_alta | 5000 m | 0.215 | [0.043, 0.333] | 14 | 144 |
| car_cobertura_alta | 10000 m | 0.215 | [0.033, 0.327] | 7 | 144 |

## Limitações

- Sem verdade de campo, o resultado é validade convergente, não acurácia; a frase permitida é 'concorda com X em Y'.
- A v4 foi congelada; nenhum score, banda, geometria ou dado v1-v4 foi recalculado ou editado.
- MapBiomas é anual (2025) e a v4 usa janelas 2023/2026; a defasagem temporal é uma limitação do confronto.
- Alertas são positivos enviesados; a precisão de Urgente/Alta é sensível ao raio do buffer (200/500/1000/2000 m).
- Hansen/GFW mede perda de dossel com definição própria; não é degradação nem ganho e não substitui MapBiomas.
- SOS Mata Atlântica não foi usada por falta de autorização; GLAD/RADD não foram acessíveis sem chave do GFW.
- CAR é autodeclarado e a camada pública usada é de imóveis, não de APP; a agregação por bloco com k>=5 evita reidentificação, mas limita a resolução.
- OSM é contexto; completude e posição variam e não são verdade ecológica.
- Blocos de 5 km são a unidade de reamostragem; a sensibilidade a 2,5/10 km é publicada, e blocos com tamanhos diferentes pesam igualmente no bootstrap.
- A grade equiretangular é aproximada e usa reference_lat=-30.0; não é limite administrativo nem projeção cartográfica de precisão.

## Reprodução

```bash
# com rede (cache em /tmp/orbee-jobs/convergence)
python backend/jobs/convergence_v4.py \
  --reaches backend/data/basins/taquari/v4/reaches.geojson \
  --out v2_validation/convergencia_v4.json \
  --report docs/v5/06-convergencia-v4.md \
  --figure v2_validation/evidencias/convergencia_v4.png

# sem rede, usando o cache já baixado
python backend/jobs/convergence_v4.py --offline \
  --reaches backend/data/basins/taquari/v4/reaches.geojson \
  --out v2_validation/convergencia_v4.json

cd backend && python -m pytest tests -q
```

## Atribuições

- **MapBiomas:** “Projeto MapBiomas – Coleção 11 do Mapeamento Anual de Cobertura e Uso da Terra do Brasil”, CC BY 4.0, acessado em 2026-11-29.
- **MapBiomas Alerta:** alertas publicados; usados apenas como métricas agregadas, sem redistribuição de geometria.
- **Hansen/GFW:** Hansen et al., Global Forest Change GFC-2024-v1.12, CC BY 4.0.
- **CAR/SICAR:** dado público com restrições de privacidade (LGPD); usado localmente e publicado apenas agregado por bloco.
- **OpenStreetMap:** © OpenStreetMap contributors, ODbL 1.0; usado só como contexto.

## O que é validade convergente (nota para a UI/metodologia)

**Validade convergente** significa que o ranking da v4 concorda, em maior ou menor grau, com mapas independentes (MapBiomas, alertas, Hansen/GFW, CAR agregado) e que essa concordância é estável sob blocos espaciais e bootstrap. Ela **não** mede acurácia: os mapas de referência têm seus próprios erros, vieses e datas, e nenhum deles é verdade de campo. Acurácia (precisão/recall contra verdade) só depois do protocolo de campo pré-registrado (`01-protocolo-campo.md`).

A frase pública correta é: “a v4 concorda com MapBiomas/Hansen em X” ou “não converge com alertas no buffer de 200 m”, sempre com n, IC e limitações. A frase proibida é “a v4 acerta Y%”.
