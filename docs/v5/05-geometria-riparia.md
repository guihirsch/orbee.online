# Geometria ripária — faixa marginal, buffer variável e HAND

**Ticket:** #19 (Fase 2) · **Código:**
`backend/app/services/riparian_geometry.py` · **Testes:**
`backend/tests/test_riparian_geometry.py`.

Prefactor puro da Fase 2: funções sem rede e sem I/O para medir a faixa
ripária de verdade — buffer variável pela largura do rio, recorte de linha e
HAND/máscara — sobre raster/DEM sintéticos. Nada aqui lê STAC, OSM, arquivo
publicado ou score; o #20 consome estas funções no build da v5.

## Faixa marginal (Código Florestal)

Lei 12.651/2012, art. 4º, I. A faixa é medida **da margem do leito regular** e
depende da largura do leito:

| Largura do leito (m) | Faixa mínima (m) |
|---|---|
| `< 10` | 30 |
| `10 a < 50` | 50 |
| `50 a < 200` | 100 |
| `200 a < 600` | 200 |
| `>= 600` | 500 |

Limites semiabertos: exatamente 10 m já é a classe de 50 m ("de 10 a 50
metros"). Nas extremidades em que o texto legal se sobrepõe (50, 200 e 600 m),
prevalece a classe de **faixa maior** — convenção conservadora e explícita
deste método: 50 m → 100 m, 200 m → 200 m e 600 m → 500 m.

A geometria de entrada é a **linha central** do rio (convenção
`waterway=river` do OSM). Como a faixa começa na margem:

```
buffer_da_linha = largura_do_leito / 2 + faixa(largura_do_leito)
```

Exemplos: 20 m → 10 + 50 = **60 m**; 100 m → 50 + 100 = **150 m**; 600 m →
300 + 500 = **800 m**.

### Fallback fixo

Sem largura (`None`, NaN, zero ou negativa — inclusive `width` ausente ou
ilegível no OSM) não há classe legal. O buffer cai em **200 m fixos a partir
da linha** (`DEFAULT_BUFFER_M`), que é o buffer publicado da v4. O fallback é
um parâmetro de método, **não** uma faixa legal de 200 m; o build publica o
método real por trecho (`buffer_method="fixed_fallback"` ou
`"variable_width"`) e o agregado em `manifest/methods/coverage`
(`buffer_methods` com as duas contagens quando coexistem).

### Largura vinda do OSM

`river_width_from_tags(tags)` lê só `width` e aceita número ou texto
inequívoco (`"12"`, `"12 m"`, `"12.5m"`). Faixa (`"10-20"`) usa o ponto médio.
Vírgula decimal, `"~12"`, `"wide"`, vazio, zero ou negativo viram `None` (e o
buffer usa o fallback), nunca um chute. `waterway=riverbank` e
`natural=water` descrevem área, não largura; ficam para o estágio que tem a
geometria.

## HAND (Height Above Nearest Drainage)

```
HAND(p) = z(p) - z(d(p))
```

`z` é a elevação do DEM e `d(p)` é a célula de drenagem mais próxima em
distância euclidiana na grade (`scipy.ndimage.distance_transform_edt`). É a
definição de HAND **sem roteamento de fluxo**: não segue o caminho de menor
declive até o rio. Consequências publicadas:

- pode superestimar a altura em vales com níveis de drenagem diferentes (o
  vizinho euclidiano pode estar do outro lado de uma vertente);
- não substitui um HAND hidrológico roteado, se um dia o build adotar um;
- perto da borda da janela a drenagem mais próxima pode estar fora do raster,
  inflando o HAND local — o build deve trabalhar com margem e recortar a borda;
- `sampling=(passo_linha_m, passo_coluna_m)` corrige a distância para pixel não
  quadrado; o default assume pixel quadrado (caso do DEM de 30 m).

Política de NaN:

| Situação | Resultado |
|---|---|
| Célula com DEM não finito (NaN/Inf) | HAND NaN na célula |
| Célula de drenagem com DEM não finito | ignorada; usa a drenagem válida mais próxima |
| Nenhuma drenagem válida | HAND todo NaN; máscara toda falsa |
| HAND negativo (DEM abaixo da drenagem) | preservado (não trunca em zero) |

O HAND não é truncado em zero porque um valor negativo é sinal de artefato de
grade; escondê-lo atrás de zero perderia a informação. A máscara usa
`HAND <= limiar`, então o negativo continua elegível.

`hand_mask(dem, drainage_mask, max_hand_m)` devolve pixels com HAND finito e
`HAND <= max_hand_m`. O limiar é **obrigatório** (sem default escondido) e
deve ser declarado no método; valor `<= 0` ou não finito é erro.

## Máscaras na grade

- `rasterize_line_mask(features, shape, transform, crs=...)` — linha d'água
  (drenagem) na grade do DEM. Usa `all_touched=True` para a linha não quebrar
  na diagonal. Não exige CRS projetado.
- `riparian_buffer_mask(features, shape, transform, crs=..., all_touched=False)`
  — buffer por feição, cada uma com sua largura de rio
  (`{"geometry": ..., "width_m": ...}`). Usa `buffer_from_centerline_m` e
  exige grade em **CRS projetado (metros)**; CRS geográfico é erro, para não
  bufferizar "metros" em graus. `all_touched=False` usa o centro do pixel,
  como a v4.
- Lista vazia de feições devolve máscara vazia (shape correto, tudo falso).
  Feição fora da grade contribui zero. Linha parcialmente fora é recortada
  antes do buffer (caixa da grade expandida pelo próprio buffer), então só a
  parte que alcança a grade conta.

`quad_segs` (default 16) controla a aproximação do círculo do buffer: o erro
de corda num raio de 200 m é < 1 m, bem abaixo do pixel de 10/30 m.

## Recorte de linha

`clip_line_to_bounds(geometry, bounds)` recorta LineString/MultiLineString à
caixa `(minx, miny, maxx, maxy)` **no mesmo CRS** e devolve `None` quando não
sobra linha (totalmente fora ou toque só num ponto). É o que evita bufferizar
hidrografia fora da bacia e mantém a máscara alinhada à grade.

## API

| Função | Entrada | Saída |
|---|---|---|
| `app_strip_width_m(width)` | largura do leito (m) | faixa legal (m); erro se ausente |
| `buffer_from_centerline_m(width)` | largura do leito (m) ou `None` | `width/2 + faixa`, ou 200 m |
| `parse_width_m(value)` | tag `width` crua | largura (m) ou `None` |
| `river_width_from_tags(tags)` | mapping de tags OSM | largura (m) ou `None` |
| `clip_line_to_bounds(geometry, bounds)` | linha + caixa no mesmo CRS | linha recortada ou `None` |
| `rasterize_line_mask(...)` | feições + grade | máscara bool da linha |
| `riparian_buffer_mask(...)` | feições + larguras + grade projetada | máscara bool do buffer |
| `hand_raster(dem, drainage, sampling=None)` | arrays 2-D | HAND float64 com NaN |
| `hand_mask(dem, drainage, max_hand_m)` | arrays + limiar | máscara bool |

Todas são determinísticas para a mesma entrada; não há seed, rede, cache ou
estado global. Os imports geoespaciais são lazy (o processo web continua
importável sem rasterio/scipy); `scipy` é dependência do job offline.

## Casos de borda cobertos

| Caso do ticket | Teste |
|---|---|
| Máscara vazia | lista vazia de feições, sem drenagem no HAND, máscara toda falsa |
| Buffer fora do raster | linha 2 km ao norte da grade → máscara vazia |
| DEM com NaN | célula NaN vira HAND/`hand_mask` NaN; drenagem NaN é pulada |
| Rio sem largura | `width_m=None`/ausente → buffer fixo de 200 m |
| Linha parcialmente fora | recorte antes do buffer; só a parte dentro conta |
| CRS geográfico | erro alto (buffer em metros exige CRS projetado) |

## Limitações e próximo passo

- **Sem roteamento de fluxo**: o HAND é uma aproximação euclidiana; a
  comparação com um HAND roteado fica para quando o #20 escolher a
  implementação do build.
- **Só art. 4º, I**: nascentes, lagos/reservatórios e demais hipóteses do
  art. 4º (II–IV), APP de encosta/topo e CAR estão fora deste prefactor.
- **Largura é do leito regular**: a linha do OSM é aproximada; ANA/BHO e
  `waterway=riverbank` entram no #20, não aqui.
- **Sem estatística**: zonal stats, score, banda e payload são do #20 em
  diante; este módulo só produz geometria/máscara.

Nenhum dado ou score é alterado: o ticket adiciona só funções puras, testes e
documentação.

## Testes

```bash
cd backend
python -m pytest tests/test_riparian_geometry.py -q
python -m pytest tests -q
```

Os testes usam DEM 3×3 (HAND conferido à mão), grade UTM 22S de 40×40 pixels
de 10 m (buffer/recorte) e linhas sintéticas em EPSG:4326 — sem STAC, OSM ou
arquivo de dado.
