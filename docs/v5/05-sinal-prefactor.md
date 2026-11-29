# Sinal v5 — prefactor de índices, composições e tendência

**Ticket:** #21 · **Spec pai:** #15 · **Base:** `feat/metodologia-v5` ·
**Status:** prefactor puro; não altera dados, escore nem o contrato da v4.

Este documento fixa as fórmulas e convenções de
`backend/app/services/signal.py`. O módulo é o seam puro da Fase 3
(sinal): não busca STAC, não lê raster, não escreve artefato e não importa
serviço da API. A entrada é array-like; a saída é `float64`. Os testes em
`backend/tests/test_signal.py` usam arrays sintéticos com valores conferíveis
à mão.

## Convenções

- **Reflectância óptica em 0..1.** Sentinel-2 L2A em DN inteiro deve ser
  dividida por 10000 antes de chamar as funções; Landsat Collection 2 usa o
  fator da própria coleção. O módulo não adivinha escala nem aplica correção
  atmosférica.
- **NaN é ausência de observação, não zero.** Qualquer banda de entrada NaN
  produz NaN na saída. Denominador zero/não finito também vira NaN. Nenhuma
  função publica zero para esconder pixel inválido.
- **Mesmo shape.** As bandas de um índice precisam ter exatamente o mesmo
  shape; shapes diferentes falham alto com `ValueError` (não há broadcast
  silencioso entre grades).
- **Sem mutação.** As funções convertem para `float64` e não alteram os arrays
  recebidos.
- **Sem clip por padrão.** Índices ópticos podem sair de [-1, 1] com
  reflectância ruidosa; `clip=True` limita só a saída, nunca mascara entrada.
  O chamador decide se quer publicar o valor bruto ou limitado.
- **Determinismo.** Não há RNG, relógio, rede ou ordem de dicionário
  influenciando o resultado. A mesma entrada produz o mesmo output bit a bit
  (coberto por `test_determinismo_mesmo_input_produz_o_mesmo_output_bit_a_bit`).

## Índices ópticos

| Índice | Fórmula | Faixa típica | Uso/limitação |
|---|---|---|---|
| NDVI | `(NIR - RED) / (NIR + RED)` | -1..1 | Verde/estrutura; satura em dossel denso |
| NDMI | `(NIR - SWIR1) / (NIR + SWIR1)` | -1..1 | Umidade de dossel; Sentinel-2 B08/B11 |
| EVI | `G*(NIR-RED) / (NIR + C1*RED - C2*BLUE + L)` | ~-1..1+ | Menos saturação; `G=2.5`, `C1=6`, `C2=7.5`, `L=1` (Huete et al., 2002) |
| SAVI | `((NIR-RED) / (NIR+RED+L)) * (1+L)` | ~-1..1 | Solo exposto; `L=0.5` padrão (Huete, 1998), `0.25` para solo mais exposto |

Detalhes:

- **NDVI/NDMI** usam `normalized_difference`, que exige
  `|a+b| > 1e-12`. A função também é pública para bandas normalizadas
  adicionais.
- **EVI** só é calculada quando o denominador é **positivo**. Denominador
  zero/negativo vira NaN, porque não tem interpretação física; não se publica
  um EVI negativo arbitrário. EVI pode passar de 1 em alvos muito verdes.
- **SAVI** aceita `L >= 0`; `L` negativo falha com `ValueError`. O fator
  `1+L` é aplicado depois da razão.
- Bandas Sentinel-2 usadas na v5: `B02` (azul), `B04` (vermelho), `B08` (NIR),
  `B11` (SWIR1). A ordem do pipeline deve ser documentada junto do artefato.

## SAR (Sentinel-1 GRD)

Convenção: **sigma0 em potência linear**, não dB. Converta com
`db_to_linear`/`linear_to_db` (fator 10, pois é potência). Zero, negativo ou
NaN em `linear_to_db` vira NaN (não `-inf` nem 0).

| Índice | Fórmula | Observação |
|---|---|---|
| Razão VH/VV | `VH / VV` | Cross-pol / co-pol; VH=0 é válido, VV<=0 vira NaN |
| RVI dual-pol | `4*VH / (VV + VH)` | Trudel et al. (2012); formulação Sentinel-1 VV/VH (Nasirzadehdizaji et al., 2019) |

- **RVI não é limitado a [0, 1]:** com `VH=VV` o valor é 2. Alvos naturais
  costumam ficar abaixo de 1; não se aplica clip.
- **Normalização por ângulo:** `normalize_sar_backscatter` aplica
  `sigma0_ref = sigma0 * (cos(reference) / cos(incidence)) ** exponent`,
  com `reference=38°` e `exponent=1` por padrão (lei do cosseno, resposta
  lambertiana). O expoente empírico, se usado, precisa ser publicado com o
  resultado.
- **Ângulo/terreno inválido:** incidência fora de `[0, 90)` vira NaN;
  `sigma0` negativo vira NaN. Quando `slope_deg` é fornecido, declive acima
  de `max_slope_deg` (padrão 20°) também vira NaN, como proxy conservador de
  layover/sombra.
- **O que este módulo NÃO faz:** correção de terreno range-Doppler/gamma0,
  calibração radiométrica, filtro de speckle e correção de sombra/layover com
  DEM. Isso é pré-processamento da Fase 3; a entrada precisa chegar corrigida.
  A máscara de declive não substitui a geometria de aquisição.
- **Limitação científica:** C-band satura em mata muito densa; RVI e razão
  VH/VV dependem de calibração, ângulo e umidade. SAR é complemento ao
  óptico, não substituto cego.

## Composições

`composite_scenes(scenes, reducer="median", min_observations=1)`:

- `scenes` é uma sequência de arrays (ou `None`). Cada posição usa apenas
  valores finitos; a mediana é o padrão por ser robusta a outliers, e a média
  fica disponível para diagnóstico.
- **Cena ausente (`None`) não vira zero:** ela não entra na estatística, mas
  entra em `n_scenes`. `valid_fraction = valid_count / n_scenes`; portanto uma
  série de 3 cenas com 1 ausente tem fração máxima 2/3.
- **`min_observations`:** posições com menos observações finitas que o mínimo
  viram NaN. O padrão é 1 (composição bruta); para publicar um composto
  sazonal, o chamador deve usar pelo menos 2 quando quiser reduzir ruído.
- **Sem cena-array:** falha alto (`ValueError`), porque não há shape para
  inventar uma grade vazia.
- **Ordem:** mediana/média não dependem da ordem das cenas; empates da
  mediana par usam a média dos dois valores centrais (regra do numpy).

`seasonal_composite(scenes, dates, months)`:

- filtra por mês (1..12) da data de aquisição; `dates` aceita `date`,
  `datetime` ou ISO 8601 (os 10 primeiros caracteres);
- cena fora da estação não entra no numerador **nem** no denominador;
- `None` dentro da estação é cena ausente e reduz `valid_fraction`;
- estação sem nenhuma cena falha alto.

`seasonal_composites_by_year` agrupa a mesma estação por ano e devolve um
`dict` ordenado por ano. É o insumo direto de `sen_slope`/`detect_step_break`
(uma observação composta por ano). Ano com cenas mas todas `None` falha alto;
ano sem cena na estação não aparece no dicionário.

## Tendência e quebra

`linear_trend(values, times=None, min_observations=3)`:

- OLS simples sobre pares finitos: `slope = Σ(x-x̄)(y-ȳ) / Σ(x-x̄)²`;
  `intercept = ȳ - slope*x̄`; `r2 = 1 - SS_res/SS_tot`.
- `times` é numérico (ano, dia, índice); o slope sai na unidade de `times`.
  Sem `times`, usa `0..n-1`.
- Série curta (`n < min_observations`) ou `times` constante devolve
  `sufficient=False` e NaN, sem inventar reta.
- Série constante em `y` tem `slope=0`, `intercept=ȳ` e `r2=NaN` (variância
  total zero; a razão é indefinida).

`sen_slope(values, times=None, min_observations=3)`:

- Theil–Sen: mediana das inclinações entre todos os pares finitos;
- robusto a outliers; O(n²) no número de pares (séries anuais são curtas);
- tempos repetidos não geram par (divisão por zero) e são ignorados;
- série curta ou sem pares devolve `sufficient=False` e NaN.

`detect_step_break(values, times=None, min_segment=3, min_effect=0.0)`:

- a ordem de `values` é assumida cronológica (o corte é na sequência, não no
  valor de `times`);
- para cada corte com pelo menos `min_segment` observações finitas de cada
  lado, calcula `|mediana(depois) - mediana(antes)|`;
- escolhe o maior efeito; empate resolve pelo corte mais cedo;
- `index`/`time` apontam para a posição original do primeiro ponto do segundo
  segmento; `before`/`after` são as medianas; `delta = after - before`;
- se o efeito não superar `min_effect`, devolve `None`;
- **é descritivo, não teste de significância.** Não há p-valor, correção de
  autocorrelação ou causalidade. Pettitt/Mann-Kendall/BFAST e incerteza ficam
  para a análise da Fase 3, se necessários.

## Casos de borda cobertos

| Caso | Comportamento |
|---|---|
| NaN em banda óptica | NaN naquele pixel; composição ignora a observação |
| Denominador zero/negativo (NDVI/NDMI/EVI/SAVI) | NaN, nunca 0 |
| Cena ausente (`None`) | fora da estatística; reduz `valid_fraction` |
| Cena toda NaN | nenhuma observação finita; pixel fica NaN |
| Shape divergente | `ValueError` |
| Ângulo de incidência 0/90/NaN/negativo | 0° é válido; 90°, negativo e NaN → NaN |
| Declive acima do limite | NaN (proxy de layover/sombra) |
| Série curta/toda NaN | `sufficient=False`/`None`, sem tendência inventada |
| Tempo constante ou repetido | OLS insuficiente; Sen ignora pares com `dx=0` |

## Testes

`backend/tests/test_signal.py` cobre 38 casos: fórmulas ópticas e SAR,
propagação de NaN, cena ausente, composição mediana/média, mínimo de
observações, estações vazias, série por ano, OLS, Theil–Sen, quebra de degrau,
série curta, determinismo e não mutação de entrada.

```bash
# só este ticket
python -m pytest backend/tests/test_signal.py -q

# suíte completa (inclui os testes de geometria que exigem xarray/pyproj/shapely)
python -m pytest backend/tests -q
```

## Limitações e próximos passos

- Sem máscara de nuvem/sombra/SCL, correção atmosférica ou BRDF: o chamador
  deve entregar reflectância válida e usar NaN onde não há observação.
- NDVI satura em dossel denso; EVI/SAVI reduzem, mas cobertura fracionária
  ainda não está neste prefactor.
- SAR não é corrigido por terreno aqui; a normalização de ângulo é uma
  aproximação lambertiana e a máscara de declive é conservadora.
- Composições são estatística por pixel, não preenchimento de lacunas nem
  modelo fenológico; cena ausente continua ausente.
- Tendência não modela autocorrelação, sazonalidade residual nem
  significância; a quebra é um único degrau descritivo.
- Nada aqui altera dados/score nem é chamado pelo build atual. A integração
  no pipeline da Fase 3 (S1/S2, COG, ablação) é trabalho posterior.
