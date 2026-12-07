# Spec v6 — geometria do canal, APP legal e incerteza (candidata)

**Status:** rascunho para revisão (PoC concluído; não congelado).
**Base:** branch `guihirsch/poc-geometria-bcrs25` · **PoC:**
[`poc-geometria-bcrs25.md`](poc-geometria-bcrs25.md) · **Issue guarda-chuva:**
#31 (v6 — regeneração, S1/EVI no escore e APP legal).

Esta spec cobre **apenas** a geometria do canal e a classe de APP. Ela não
altera pesos, bandas, confiança, priorização, mapa público, frontend, deploy,
DNS/TLS ou o método de priorização. O escopo da v6 continua o do #31; este
documento é o componente de geometria/APP que o PoC testou.

## 1. Mudança de base

A hidrografia primária passa a ser a **BCRS25** (Base Cartográfica do Estado
do Rio Grande do Sul, 1:25.000, SEMA/FEPAM), substituindo a 1:50.000
(UFRGS/DSG) na geometria. A BCRS25 é aberta para consulta e cobre o Estado.

| Item | BCRS25 |
|---|---|
| Fonte | SEMA/FEPAM, `ww2.fepam.rs.gov.br/bcrs25/` |
| Versão | 1.0 (2018) |
| Escala | 1:25.000 |
| Insumo | RapidEye 5 m, orto nível 3A, 2011–2014; mosaicos de 2013 |
| CRS | SIRGAS 2000, coordenadas geográficas |
| Acurácia | PEC classe C; erro médio admitido de 20 m na escala |
| Licença | Termo de Compromisso de Uso SEMA-RS: uso em projetos, vedada comercialização sem autorização, crédito obrigatório |
| Limitação | linha pode seguir a margem, não o eixo; `larguraMed` não é calha |

A BCRS25 fornece a **linha** (`Trecho_Drenagem`) e o nome do rio. Ela **não**
fornece o polígono do canal nem a largura da calha. O polígono e a largura
vêm de máscara de água em imagem (Sentinel-2 L2A 10 m; CBERS-4A como segunda
opção) e o buffer é aplicado a partir do **polígono**, não da linha.

## 2. Máscara de água e polígono do canal

Para cada trecho (2–4 km ao longo da linha BCRS25):

1. **Sentinel-2 L2A** 10 m, estação seca (jun–ago), cena sem nuvem
   (2024–2026). Máscara de nuvem/sombra pela `SCL` (válidos: 4, 5, 6, 7).
2. **MNDWI** = `(B03 − B11) / (B03 + B11)` e **NDWI** =
   `(B03 − B08) / (B03 + B08)`. Água = `MNDWI > 0` **ou** `NDWI > 0,05`
   (limiar único, documentado; ver a sensibilidade no relatório do PoC).
3. Limpeza morfológica (fechamento/abertura de 1 pixel), remoção de
   componentes < 0,1 ha e seleção dos componentes que intersectam o corredor
   do trecho (100 m para rio principal, 60 m para pequeno).
4. Preenchimento de buracos, vetorização e recorte ao corredor do trecho
   (350 m para principal, 150 m para pequeno). Um polígono (Polygon ou
   MultiPolygon) por trecho; a linha BCRS25 não é usada como eixo.

O polígono é a **calha detectada**, não a planície. Se a máscara incluir
espelho d'água/lago conectado, o recorte e a mediana da largura devem
declarar a cauda; o campo `status_geom` marca `cauda_longa`.

## 3. Largura medida

A largura representativa é a **mediana de 2 × distância medial** no polígono
da calha, amostrada no esqueleto (pixels de 10 m), excluindo 60 m nas
extremidades. Também se calcula `área / comprimento` como conferência.

- Reportar mediana, média, p10, p90, mínimo, máximo e `n` de perfis.
- **Não usar `larguraMed`** da BCRS25 para classe: no Taquari ele registra
  623 m (planície/espelho d'água), não a calha (mediana medida 189 m).
- A linha BCRS25 pode correr sobre a margem; a largura e o buffer não podem
  ser derivados dela por `largura/2 + faixa`.

## 4. Classe de APP (Lei 12.651/2012, art. 4º, I)

A classe é aplicada pela **largura medida** (mediana), com limites
semiabertos; no limite exato vale a classe de faixa maior:

| Largura do leito (m) | Faixa mínima (m) |
|---|---|
| `< 10` | 30 |
| `10 a < 50` | 50 |
| `50 a < 200` | 100 |
| `200 a < 600` | 200 |
| `>= 600` | 500 |

Regras:

- Se a largura varia, a **mediana** define a classe; o range p10–p90 e a
  incerteza ficam declarados. Se o range p10–p90 cruzar um limite, o
  relatório registra a classe alternativa e o risco, mas o buffer usa a
  classe da mediana; no limite exato (mediana = 10, 50, 200 ou 600 m), vale
  a classe maior.
- **30 m fixo está aposentado.** Nenhum trecho do PoC usou 30 m.
- Em rio pequeno com polígono instável/cobertura baixa, **não prometer 30 m**:
  usar a classe de 50 m e declarar a incerteza; se a largura medida for
  < 10 m mas o polígono não for confiável, a classe fica indefinida e o
  trecho sai do cálculo operacional até validação de campo.

## 5. Buffer pelas duas margens

O buffer é calculado a partir do **polígono do canal**:

```
buffer = channel_polygon.buffer(classe_app_m)
buffer_left/right = buffer.difference(channel_polygon), dividido pela
                    linha de centro do polígono
```

- Não usar buffer fixo de 30 m.
- Não usar buffer de centroline (`largura/2 + faixa`) quando a linha não é o
  eixo.
- Entregar `buffer` (as duas margens, incluindo o canal) e, quando a divisão
  for possível, `buffer_left` e `buffer_right` (a faixa fora do canal).
- Se a divisão esquerda/direita falhar, manter `buffer` com `side="both"` e
  declarar `split_status`.

## 6. Incerteza declarada

| Fonte | Incerteza | Efeito |
|---|---|---|
| BCRS25 PEC C | ~20 m (erro médio) | posição da linha; não do polígono |
| S2 10 m | 1 pixel = 10 m | borda do polígono e largura |
| Composição/SCL | nuvem residual, sombra | falsos negativos em rio estreito |
| Data S2 × data CBERS | 13 dias no PoC | nível do rio e posição da margem |
| PAN 2 m (validação) | 2 m + Otsu | erro de margem medido |
| BCRS25 `larguraMed` | não é calha | **não usar** |

O aceite do PoC é **erro de margem < 15 m**, reportado como mediana, média,
p90 e máximo. O resultado medido (R01/R04/R06) e a decisão de fallback estão
no [relatório do PoC](poc-geometria-bcrs25.md). A spec não declara o aceite
como cumprido: o PoC mostra que ele vale para a mediana dos canais maiores,
é marginal no Forqueta e falha no arroio pequeno.

## 7. O que muda em relação à v5

| v5 | v6 (esta spec) |
|---|---|
| buffer `largura/2 + faixa` a partir da linha central | buffer a partir do polígono do canal, por margem |
| fallback fixo de 200 m sem largura | sem fallback fixo de 30/200 m; classe pela largura medida e incerteza |
| largura do OSM/`width` | largura medida em máscara S2/CBERS |
| `larguraMed` da BCRS25 poderia entrar como largura | `larguraMed` aposentado para classe |
| "30 m fixo" em trechos sem largura | 30 m só se a largura medida e o polígono forem confiáveis; no PoC, nunca |

## 8. Fora de escopo / pendências

- Integração no build publicado, mapa, frontend e deploy: **fora** desta
  etapa; nada foi alterado ou publicado.
- Priorização, pesos, bandas, confiança e sensibilidade: **inalterados**.
- Pequenos (< 50 m): o S2 10 m não resolve de forma contínua; a decisão
  conservadora do PoC é declarar a limitação, usar 50 m onde há polígono e
  não prometer 30 m. Validação de campo e/ou PAN sistemático continua
  pendente.
- Licença da BCRS25: Termo de Compromisso de Uso; verificar com o time antes
  de redistribuir a base ou derivados em produto público.
- A spec v6 completa (regeneração, S1/EVI, APP legal no crosscheck CAR)
  continua no #31; este documento cobre só geometria/APP.
