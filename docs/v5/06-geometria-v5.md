# Geometria v5 — HAND, buffer variável, ANA/OSM e cobertura

**Ticket:** #20 (Fase 2) · **Spec:** #15 · **Prefactor:** #19
(`riparian_geometry.py`) · **Código:**
`backend/jobs/build_v5_geometry.py` · **Serviço:**
`backend/app/services/v5_geometry.py` · **Testes:**
`backend/tests/test_v5_geometry.py` e
`backend/tests/test_build_v5_contract.py` · **Gate:** V14.

A v5-geometria integra o prefactor ripário ao build publicado. Ela é uma
**preview**: a v4 continua `latest` no seletor e não é recalculada. O que muda
é a unidade de medição (buffer variável, HAND, máscaras de não-restaurável),
não o índice: pesos, bandas percentílicas, confiança e sensibilidade seguem a
v4.

## O que o build publica

`backend/data/basins/<bacia>/v5-geometria/`:

| Arquivo | Conteúdo |
|---|---|
| `reaches.geojson` | trechos com score/banda/confiança v4 + `geometry_v5` (buffer, HAND, máscaras, APP legal) |
| `summary.json` | contagens de banda/confiança e resumo da cobertura |
| `methods.json` | texto v4 + método da geometria, HAND, máscaras, cobertura e ablação |
| `manifest.json` | proveniência, `preview: true`, bloco `geometry`, janelas e hashes de método |
| `coverage.json` | bacia, rede ANA, piloto, buffer/APP, máscaras, OSM, HAND e limitações |
| `ablation.json` | ablação v4×v5-geometria por trecho (delta, banda, rank, top-k) |

O `frontend/public/data/basins/<bacia>/v5-geometria/` recebe os mesmos JSONs
(sem tiles SR) e o `basins.json` passa a:

```json
[{"basin":"taquari","versions":["v1","v2","v3","v4","v5-geometria"],
  "latest":"v4","preview":"v5-geometria"}]
```

A API v2 usa `manifest.preview` para não promover a preview a `latest`
(`_latest_version`); o seletor abre na v4 e mostra `v5-geometria (preview)`.
O `ReachPanel`/modal de metodologia mostram o bloco de geometria quando
`manifest.geometry` existe.

## Dados e recorte

| Dataset | Versão | Licença | Papel |
|---|---|---|---|
| ANA/BHO | BHO 2017 v2.3, trecho de drenagem 1:250.000 (`geoft_bho_trecho_drenagem.gpkg`) | dados abertos ANA (citar) | hidrografia primária, rede e cobertura |
| Limite de bacia | ANA/SNIRH Micro Região Hidrográfica **Taquari/Antas** (DMI 10943228) | dados abertos ANA | área da bacia (27.169 km²) |
| OSM | Overpass, extrato do piloto com data | ODbL 1.0 © OpenStreetMap contributors | fallback, largura, máscaras e completude |
| DEM | Copernicus DEM GLO-30 Public (2024_1) | COPERNICUS DEM GLO-30 (© DLR/Airbus) | HAND 30 m |
| MapBiomas | não usado nesta build | CC BY 4.0 | opcional (`--mapbiomas`) |

**Recorte.** A bacia inteira entra no relatório de cobertura da rede ANA
(comprimento por ordem/rio). O HAND/score por trecho é um **piloto** no baixo
Taquari + afluentes (bbox `(-52.70, -29.95, -51.65, -29.05)`), porque o
processamento Sentinel-2 por trecho é o gargalo. O `coverage.json` declara a
área do piloto, a fração da bacia, os trechos descartados e as limitações.
Nada é extrapolado para a bacia.

> O Pardinho não está no polígono DMI Taquari/Antas; ele entra como recorte
> explícito do piloto. A fração “piloto/bacia” é uma aproximação do esforço
> analisado, não uma sub-bacia oficial.

## Método

### Buffer variável (art. 4º, I)

A faixa marginal é medida da margem do leito regular (Lei 12.651/2012):

| Largura do leito (m) | Faixa (m) |
|---|---|
| `< 10` | 30 |
| `10 a < 50` | 50 |
| `50 a < 200` | 100 |
| `200 a < 600` | 200 |
| `>= 600` | 500 |

Buffer aplicado à linha central = `largura/2 + faixa`. Sem largura
medida/declarada, o buffer cai no **fallback fixo de 200 m** da v4; o fallback
é método, não faixa legal, e fica declarado no manifest.

### Largura medida no OSM

Para cada trecho, a largura é `área_do_polígono_no_trecho /
comprimento_da_linha_dentro_dele`, usando `waterway=riverbank`,
`natural=water` e `water` do OSM. A área é recortada a um corredor de ~meio
comprimento em volta do trecho para um lago grande não inflar a largura. A
largura é média do trecho, não uma seção transversal; o método e a cobertura
(`n_width_measured`, `frac_with_width`) são publicados.

### HAND

`HAND(p) = z(p) - z(d(p))`, com `d(p)` a drenagem mais próxima em distância
euclidiana na grade do DEM (sem roteamento de fluxo). DEM Copernicus GLO-30
(30 m), com margem de 2 km e recorte de borda. Limiar publicado (default
**5 m**) e sensibilidade **2/5/10 m** no `coverage.json`/`methods.json`. O
GLO-30 é DSM (inclui dossel/edificações), limitação declarada.

### Máscaras

`máscara restaurável = buffer ∩ HAND ≤ limiar ∩ fora de água/urbano/estrada/
infraestrutura`.

- **Água**: polígonos OSM + linha do canal com buffer `largura/2` (ou 3 m se
  a largura não foi medida).
- **Urbano**: `landuse=residential/commercial/industrial/quarry/landfill`.
- **Estrada**: `highway=*` com buffer de 3 m.
- **Infraestrutura**: ferrovia, linha de transmissão, duto, aeródromo e
  `man_made` selecionados, buffer de 3 m.
- **MapBiomas** (opcional): classes 24 (urbano), 30 (mineração), 31
  (aquicultura) e 33 (água). Nesta build o COG público não estava acessível
  sem credencial; o manifest declara `available: false` e as máscaras usam
  OSM/ANA. Ativar com `--mapbiomas caminho.tif`.

As estatísticas passam a ser relativas aos pixels **restauráveis**
(`stats_relative_to="restorable_buffer_pixels"`), não ao buffer bruto. O
`area_ha` do `cost` é a área restaurável.

### APP legal

`legal_app.frac` mede a fração do buffer de 200 m da v4 que cai dentro da APP
legal calculada pela largura (buffer variável). Sem largura, `frac=null`
(não mensurável), nunca um chute. O `coverage.json` publica média, mediana,
mínimo, máximo e a fração ponderada por área.

## Cobertura e ablação

O `coverage.json` publica, no mínimo:

- bacia: área, fonte, versão ANA;
- rede ANA: comprimento, nº de trechos, por ordem e por rio;
- piloto: bbox, área, fração da bacia, comprimento ANA;
- trechos: amostrados, pontuados, descartados (sem cena/máscara pequena),
  com largura/HAND/OSM;
- buffer/APP legal: distribuição de largura e fração legal;
- máscaras: pixels totais/restauráveis/excluídos e fração por fonte;
- OSM: comprimento ANA com linha/polígono OSM a ≤50 m, largura medida;
- HAND: fonte, resolução, limiar, sensibilidade, cobertura;
- limitações.

### Janela sem pixel válido

Uma janela S2 pode não ter nenhum pixel válido no buffer restaurável (nuvem,
borda ou máscara). Nesse caso o build publica `ndvi_mean/min/max = null` e
`valid_status="no_valid_pixels"`; `frac_critico`, `frac_moderado` e
`frac_validos` ficam `0`. Nunca publica `NaN` (JSON inválido) nem zero
silencioso. O escore usa a ausência como sem sinal (o pior caso entra no
`no_regen`) e a confiança cai para `low`; o V2 aceita o `null` **somente**
com o `valid_status` declarado e o V14 continua exigindo as contagens
publicadas. No piloto atual isso ocorre em uma janela (`reach_ec0fa7ec87`/`pos`)
e fica em `coverage.json` (`no_valid_windows`).

A ablação (`ablation.json`) usa **o mesmo trecho, a mesma janela S2 e a mesma
data**: compara o buffer fixo de 200 m (v4) com o buffer variável ∩ HAND ∩
máscaras (v5). Publica delta de escore (média/mediana/mín/máx), migração de
banda, Spearman/tau-b e top-k. A banda da ablação usa os mesmos cortes
percentílicos nos dois lados para isolar a geometria; a banda publicada da v5
segue o método v4 (`assign_bands`).

## Gate V14

O V14 só se aplica a manifests com bloco `geometry` (v5+); a v4 publicada
continua com a lista V1–V12 e o `validation.json` congelado. Ele exige:

- `buffer_method` por trecho em `{variable_width, fixed_fallback}`; quando os
  dois coexistem, o agregado é `variable_width_with_fixed_fallback` com
  `buffer_methods` contado no manifest e no `coverage.json`. O fallback de
  200 m é declarado como método, nunca como faixa legal;
- cada trecho reconcilia método e largura (`variable_width` exige largura
  medida; `fixed_fallback` exige ausência de largura); mistura inconsistente
  ou valor inválido é FAIL;
- HAND com método, fonte, resolução e limiar > 0;
- fontes de máscara de água/urbano/estrada/infraestrutura;
- `coverage.json` reconciliado (área, rede, trechos, APP, OSM);
- `ablation.json` com pares e rank/top-k em faixa;
- por trecho: `buffer_area_m2 > 0`, `n_pixels_buffer > 0`,
  `0 ≤ restaurável ≤ buffer`, `0 ≤ válidos ≤ restaurável`, exclusões ≤ buffer,
  `frac_restorable` coerente, HAND aplicado e APP legal em [0,1].

Os testes de contrato corrompem máscara vazia, cobertura e ablação para
garantir que o gate pega regressão.

## Como rodar

Insumos pesados (fora do repo; cache em `~/.cache/orbee-jobs/geometry` e
`/tmp/orbee-jobs/geometry`):

```bash
# 1) BHO250: baixar geoft_bho_trecho_drenagem.gpkg (~1.1 GB) e recortar
#    ao piloto/bacia; baixar as tiles Copernicus GLO-30 e consultar o OSM.
/tmp/orbee-jobs/bin/python /tmp/orbee-jobs/geometry/prep.py

# 2) build real (piloto; ~104 trechos amostrados)
/tmp/orbee-jobs/bin/python backend/jobs/build_v5_geometry.py \
  --basin taquari --max-main 64 --max-trib 40 --workers 2 \
  --out backend/data/basins/taquari/v5-geometria

# 3) validação V1–V14 (V13 convergência; V14 geometria) e publicação estática
/tmp/orbee-jobs/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v5-geometria \
  --out backend/data/basins/taquari/v5-geometria/validation.json
cp backend/data/basins/taquari/v5-geometria/validation.json \
  frontend/public/data/basins/taquari/v5-geometria/validation.json
```

Modo sintético (sem rede/geo; usa o mesmo contrato e o V14):

```bash
python backend/jobs/build_v5_geometry.py --synthetic 12 --seed 7 --out /tmp/v5
python backend/jobs/validate_basin.py --basin taquari --version v5-geometria \
  --data-root /tmp --out /tmp/v5/validation.json
```

Testes:

```bash
cd backend
python -m pytest tests/test_v5_geometry.py tests/test_build_v5_contract.py -q
python -m pytest tests -q
```

## Limitações

- **Sem campo**: cobertura/ablação não são acurácia; a alegação máxima é
  validade convergente, reprodutibilidade e robustez.
- **Piloto**: a bacia inteira entra na cobertura da rede ANA; o score/HAND por
  trecho é do baixo Taquari + afluentes. Não extrapolar.
- **Largura OSM**: cobre parte dos trechos; onde falta, fallback 200 m e APP
  legal `null`.
- **HAND euclidiano**: sem roteamento; pode superestimar altura em vales com
  níveis diferentes. DEM DSM inclui dossel/edificações.
- **MapBiomas**: ausente nesta build; usar `--mapbiomas` quando houver COG
  local. As máscaras OSM/ANA são conservadoras, não completas.
- **Janela sem observação**: NDVI `null` declarado, não zero. O trecho
  continua publicado com confiança `low`; não é acurácia nem imputação.
- **ANA 1:250.000**: rede generalizada e defasada; o erro posicional é
  declarado no manifest. OSM não é verdade ecológica.

## Testes e evidências

- `backend/tests/test_v5_geometry.py`: máscara restaurável, APP legal,
  largura OSM (incluindo lago grande), MapBiomas, HAND, casamento v4↔v5,
  ablação, cobertura e erros.
- `backend/tests/test_build_v5_contract.py`: build sintético, artefatos,
  `geometry_v5`, V14 passando e falhando em máscara vazia/cobertura/ablação,
  `basins.json` com `latest: v4`/`preview: v5-geometria`, v4 no contrato
  antigo e API ignorando preview no `latest`.
- Relatório: [`v2_validation/relatorio_v4_v5_geometria.md`](../../v2_validation/relatorio_v4_v5_geometria.md)
  e evidências em `v2_validation/evidencias/taquari_v5_geometria_*.json`.
