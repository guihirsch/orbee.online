# Relatório v4 × v5-geometria — HAND, buffer variável e cobertura

**Ticket:** #20 (Fase 2) · **Spec:** #15 · **Base:** `feat/metodologia-v5` · **Gerado de:** `backend/data/basins/taquari/v5-geometria/`.

A v5-geometria é uma versão **preview**: a v4 continua `latest` no
seletor e não foi recalculada. O que muda é a unidade de medição —
buffer variável pela largura do leito, HAND e máscaras de
não-restaurável — não o índice (pesos e bandas v4 preservados).

## Resumo

- Bacia ANA Taquari/Antas: **27 152 km²**; rede
  BHO 1:250.000 com **15 314 km** em
  4174 trechos.
- Piloto pontuado: bbox `[-52.7, -29.95, -51.65, -29.05]` com
  **10 152 km²** (37.4%
  da bacia); a bacia inteira entra na cobertura da rede, não no score.
- **78/104** trechos amostrados
  pontuados (75.0%);
  0 sem cena e
  26 com máscara
  restaurável pequena foram descartados e declarados.
- 1 janela(s) sem pixel válido declarada(s)
  com `valid_status=no_valid_pixels`; NDVI fica `null`, nunca NaN
  nem zero silencioso.
- Buffer variável: 45 trechos com largura
  medida no OSM (mediana 456.5 m; faixa
  56.0–1 398.0 m);
  os demais usam o fallback fixo de 200 m da v4.
- **98.0%** do buffer de 200 m cai na APP
  legal medida (art. 4º, I), em 45 trechos
  com largura; mediana 100.0%.
- Máscara restaurável: **14.6%** do
  buffer; exclusões por água 64.5%,
  urbano 0.2%,
  estrada 3.8% e
  infraestrutura 0.3%.
- OSM: 41.7% do comprimento ANA tem
  linha/polígono OSM a ≤50.0 m;
  22.4% tem largura medida.
- HAND: Copernicus DEM GLO-30 Public (2024_1) a 30.0 m,
  limiar 5.0 m; sensibilidade
  2/5/10 m = {'2m': 0.25327846704645246, '5m': 0.3105322201385114, '10m': 0.3818486089353667}.
- Ablação: 78 pares; delta médio de escore
  0.0271; Spearman
  0.488, tau-b 0.370,
  top-20 overlap 11.
- Gate V14: **PASS** (11 checagens). Consistência V1–V13 sem FAIL:
  **0** FAIL /
  39 WARN.
- Bandas v5: {'Urgente': 8, 'Alta': 19, 'Média': 31, 'Baixa': 20}; confiança:
  {'low': 31, 'medium': 4, 'high': 43}; escore médio
  0.4412.

## Dados e recorte

| Item | Versão/fonte | Licença | Papel |
|---|---|---|---|
| Hidrografia | ANA/BHO 2017 v2.3, trecho de drenagem 1:250.000 | dados abertos ANA (citar) | base; OSM como fallback/comparação |
| Largura | OSM `waterway=riverbank`, `natural=water`, `water` | ODbL 1.0 © OpenStreetMap contributors | área do polígono ÷ comprimento no trecho |
| DEM | Copernicus DEM GLO-30 Public (2024_1) | COPERNICUS DEM GLO-30 (© DLR/Airbus) | HAND 30 m |
| Máscaras | OSM (água/urbano/estrada/infraestrutura) + linha ANA | ODbL 1.0 | remoção de pixel não-restaurável |
| MapBiomas | não usado nesta build | CC BY 4.0 | declarado como fonte opcional (`--mapbiomas`) |

Bacia: ANA/SNIRH — Micro Região Hidrográfica Taquari/Antas (DMI 10943228). A rede ANA cobre
15 314 km; por ordem: ordem 5: 5 800.4 km, ordem 6: 3 989.3 km, ordem 4: 3 476.5 km, ordem 7: 1 114.3 km, ordem 3: 714.3 km, ordem 8: 198.3 km, ordem 9: 15.1 km.
Principais rios: Rio das Antas (380.9 km), Rio Carreiro (206.8 km), Rio Taquari (176.6 km), Rio Forqueta (162.4 km), Rio Turvo (156.7 km), Rio Tainhas (123.6 km), Rio Ituim (122.5 km), Rio Capingui (122.1 km).

O piloto `[-52.7, -29.95, -51.65, -29.05]` inclui o baixo Taquari, a Forqueta e o
Pardinho. O Pardinho não está no polígono DMI Taquari/Antas; ele entra
como recorte explícito do piloto, e a fração da bacia é reportada como
aproximação do recorte analisado, não como sub-bacia oficial.

## Método

1. **Hidrografia**: ANA/BHO 1:250.000 como base. OSM entra como
   fallback (trechos v4 sem linha ANA), para medir largura e para a
   completude. A escala e o erro posicional esperado da ANA são
   declarados no `manifest.json`.
2. **Buffer variável** (Lei 12.651/2012, art. 4º, I): faixa de
   30/50/100/200/500 m conforme a largura do leito; buffer aplicado à
   linha = largura/2 + faixa. Sem largura medida/declarada, fallback
   fixo de 200 m (baseline da v4). O fallback é método, não faixa legal.
3. **HAND**: `z - z(drenagem mais próxima)` no DEM GLO-30, distância
   euclidiana sem roteamento de fluxo. Limiar publicado (5 m) e
   sensibilidade 2/5/10 m. O HAND é recortado com margem de 2 km.
4. **Máscaras**: buffer ∩ HAND ≤ limiar ∩ fora de água/urbano/estrada/
   infraestrutura. A severidade e as frações passam a ser relativas
   aos pixels **restauráveis**, não ao buffer bruto.
5. **Score**: mesmos pesos e bandas percentílicas da v4; o `cost` usa
   a área restaurável (buffer × fração restaurável).

## Cobertura

| Métrica | Valor |
|---|---|
| Área da bacia (ANA DMI) | 27 152 km² |
| Rede ANA na bacia | 15 314 km / 4174 trechos |
| Piloto | 10 152 km² (37.4% da bacia) |
| Trechos amostrados | 104 |
| Trechos pontuados | 78 (75.0%) |
| Largura medida | 45 trechos |
| HAND aplicado | 78 trechos |
| APP legal média | 98.0% do buffer de 200 m |
| APP legal mediana | 100.0% |
| Buffer restaurável | 14.6% |
| OSM linha ≤50.0 m | 41.7% do comprimento ANA |
| OSM largura | 22.4% do comprimento ANA |

### Ablação v4 × v5-geometria

Mesmo trecho, mesma janela S2, mesma data: a única diferença é a
geometria (buffer 200 m da v4 vs buffer variável ∩ HAND ∩ máscaras da
v5). A banda da ablação usa os mesmos cortes percentílicos nos dois
lados para isolar a geometria.

| Métrica | Valor |
|---|---|
| Pares | 78 |
| Escore médio v4 | 0.3761 |
| Escore médio v5 | 0.4032 |
| Delta médio | 0.0271 |
| Delta mediano | 0.0012 |
| v5 maior / menor / igual | 41 / 37 / 0 |
| Bandas melhoraram / pioraram / iguais | 21 / 20 / 37 |
| Spearman | 0.488 |
| Kendall tau-b | 0.370 |
| Top-20 overlap | 11 |

Migração de banda:

| Transição | n |
|---|---|
| Alta->Alta | 3 |
| Alta->Baixa | 3 |
| Alta->Média | 7 |
| Alta->Urgente | 6 |
| Baixa->Alta | 3 |
| Baixa->Baixa | 13 |
| Baixa->Média | 2 |
| Baixa->Urgente | 1 |
| Média->Alta | 4 |
| Média->Baixa | 8 |
| Média->Média | 15 |
| Média->Urgente | 5 |
| Urgente->Alta | 2 |
| Urgente->Urgente | 6 |

Leitura: a geometria muda o denominador (buffer bruto → restaurável) e
o `cost`; o delta não é ganho de acurácia. Sem campo, a ablação mede
sensibilidade ao recorte, não acerto.

## Gate V14

O V14 valida o contrato da geometria: buffer/fallback declarados,
HAND com limiar/resolução/fonte, máscaras, `coverage.json`,
`ablation.json`, APP legal e consistência por trecho
(`n_pixels_buffer`, restaurável, válidos, exclusões e HAND).

| Status | Checagem |
|---|---|
| PASS | buffer por trecho reconciliado no manifest: 45 variable_width + 33 fixed_fallback (variable_width_with_fixed_fallback) |
| PASS | fallback fixo de 200 m declarado como método, não como faixa legal |
| PASS | HAND declarado: Copernicus DEM GLO-30 Public (2024_1) 30 m, limiar 5 m |
| PASS | máscaras de água/urbano/estrada/infraestrutura declaradas |
| PASS | coverage reconciliado: bacia 27151.837 km², 78/104 trechos pontuados |
| PASS | coverage publica o método real do buffer por trecho (2 método(s), 78 trechos) |
| PASS | coverage cobre todos os trechos publicados (78/78; 104 amostrados) |
| PASS | completude OSM medida em 777 trechos ANA (linha 0.42, largura 0.22) |
| PASS | APP legal medida: 45 trechos com largura, média 0.9805 |
| PASS | ablação v4×v5: 78 pares, Spearman 0.487648, tau 0.370334, top-20 overlap 11 |
| PASS | geometry_v5 coerente em 78/78 trechos (buffer, máscaras, HAND e APP) |

## v4 intocada

A v4 segue com 144 trechos, bandas
`{'Urgente': 15, 'Alta': 26, 'Média': 67, 'Baixa': 36}`, confiança `{'low': 140, 'medium': 1, 'high': 3}`
e consistência V1–V12 com 0 FAIL /
264 WARN. O `basins.json` mantém
`latest: v4` e `preview: v5-geometria`; o seletor abre na v4 e mostra
o sufixo `(preview)` na v5.

## Limitações

- piloto de pontuação no baixo Taquari + afluentes; a bacia inteira entra na cobertura da rede ANA, não no HAND/score por trecho
- ANA/BHO é unifilar e não traz largura; a largura medida no OSM cobre só trechos com polígono d'água
- HAND euclidiano (sem roteamento de fluxo), DEM GLO-30 (DSM) inclui dossel/edificações; limiar publicado e sensibilidade 2/5/10 m
- máscaras OSM/ANA; MapBiomas não entrou nesta build (COG público indisponível sem credencial), declarado no manifest
- sem verdade de campo: cobertura e ablação não são acurácia
- janelas sem pixel válido (ex.: pos de reach_ec0fa7ec87) publicam NDVI null + valid_status=no_valid_pixels; o escore trata a ausência como sem sinal e a confiança cai para low

- **Sem verdade de campo**: cobertura e ablação não são acurácia; a
  alegação máxima é validade convergente, reprodutibilidade e
  robustez.
- **Piloto**: a bacia inteira entra na cobertura da rede ANA, mas o
  HAND/score por trecho é do baixo Taquari + afluentes. Não extrapolar
  o resultado do piloto para a bacia.
- **Largura OSM**: `waterway=riverbank`/`natural=water` cobre parte dos
  trechos; onde falta, o buffer cai no fallback de 200 m e a APP legal
  fica `null` (não mensurável), nunca um chute.
- **HAND euclidiano**: pode superestimar altura em vales com níveis
  diferentes; DEM GLO-30 é DSM (dossel/edificações). Um HAND roteado
  fica para uma fase futura.
- **MapBiomas**: o COG público não estava acessível sem credencial
  nesta build; as máscaras usam OSM/ANA e o `manifest.json` declara a
  ausência. O parâmetro `--mapbiomas` ativa a máscara quando houver
  COG local.

## Reprodutibilidade

```bash
# insumos pesados (fora do repo; ver /tmp/orbee-jobs/geometry/prep.py)
python backend/jobs/build_v5_geometry.py \
  --basin taquari --max-main 64 --max-trib 40 --workers 2 \
  --out backend/data/basins/taquari/v5-geometria
python backend/jobs/validate_basin.py --basin taquari \
  --version v5-geometria \
  --out v2_validation/evidencias/taquari_v5_geometria_validacao.json
python v2_validation/relatorio_v4_v5_geometria.py
```

Testes:

```bash
cd backend
python -m pytest tests/test_v5_geometry.py tests/test_build_v5_contract.py -q
python -m pytest tests -q
```

## Arquivos

- `backend/app/services/v5_geometry.py` — máscara restaurável, APP
  legal, largura OSM, casamento v4↔v5, ablação e cobertura.
- `backend/jobs/build_v5_geometry.py` — build (sintético e real).
- `backend/jobs/validate_basin.py` — gate V14.
- `backend/tests/test_v5_geometry.py` e
  `backend/tests/test_build_v5_contract.py`.
- `frontend/public/data/basins/taquari/v5-geometria/` — artefatos
  publicados no preview; `basins.json` mantém `latest: v4`.
