# Spec v6 — geometria do canal, APP e incerteza (candidata)

**Status:** decisão técnica da Fase 1 aplicada ao PoC; v6 não congelada.
**Base:** branch `guihirsch/poc-geometria-bcrs25` · **Decisão de geometria:**
[`geometria.md`](geometria.md) (branch `docs/v6-geometria`, commit `ba8b1cb0`)
· **PoC:** [`poc-geometria-bcrs25.md`](poc-geometria-bcrs25.md) · **Issue
guarda-chuva:** #31.

Esta spec cobre **apenas** a geometria do canal e a classe de APP. Não altera
pesos, bandas, confiança, priorização, mapa público, frontend, deploy, DNS/TLS
ou o método de priorização.

## 1. Base de hidrografia

A hidrografia primária é a **BCRS25** (Base Cartográfica do Estado do Rio
Grande do Sul, 1:25.000, SEMA/FEPAM), no lugar da 1:50.000 (UFRGS/DSG).

| Item | BCRS25 |
|---|---|
| Fonte | SEMA/FEPAM, `ww2.fepam.rs.gov.br/bcrs25/` |
| Versão | 1.0 (2018) |
| Escala | 1:25.000 |
| Insumo | RapidEye 5 m, orto nível 3A, 2011–2014; mosaicos de 2013 |
| CRS | SIRGAS 2000, coordenadas geográficas |
| Acurácia | PEC classe C; erro médio admitido de 20 m na escala |
| Licença | Termo de Compromisso de Uso SEMA-RS: uso em projetos, vedada comercialização sem autorização, crédito obrigatório |
| Limitação | a linha pode seguir a margem, não o eixo; `larguraMed` não é calha |

A BCRS25 fornece a **linha** (`Trecho_Drenagem`) e o nome do rio. O polígono
do canal, a largura e o buffer vêm da máscara de água em imagem (Sentinel-2
L2A 10 m; CBERS-4A como segunda opção), não da linha e não do `larguraMed`.

## 2. Decisão de escopo (dono, 2026-12-07)

1. **Só a classe de 100 m nos rios principais.** Os 5 trechos grandes medidos
   têm 72–189 m de largura mediana (o documento de decisão cita 72–235 m
   incluindo máximos locais), dentro da faixa 50–200 m do art. 4º, I.
2. **Cursos pequenos (< 50 m) ficam sem classe APP.** A máscara de 10 m não
   mede a largura de forma contínua: 4 pequenos produziram máscara
   fragmentada (0,23–1,23 ha) e 1 não teve água detectada. **Não** se aplica
   classe de 30 m nem de 50 m.
3. **Buffer pequeno é exploratório.** Onde há polígono, aplica-se um buffer
   de **25 m** apenas para visualização/exploração; ele **não é faixa legal**
   e não entra em cálculo de APP. O valor 25 m foi escolhido por não
   coincidir com nenhuma classe da tabela legal (30/50/100/200/500 m).
4. **Gargalos** só são reportados acima de ~50 m; abaixo disso o erro de
   geometria domina.
5. **Incerteza declarada por trecho**, com a origem (máscara 10 m, 8 m ou
   2 m).

O documento [`geometria.md`](geometria.md) registra a decisão e o teste 2 m
independente; esta spec e o PoC o aplicam.

## 3. Máscara e polígono do canal

Para cada trecho (2–4 km ao longo da linha BCRS25):

1. **Sentinel-2 L2A** 10 m, estação seca (jun–ago), cena sem nuvem
   (2024–2026). Nuvem/sombra pela `SCL` (válidos: 4, 5, 6, 7).
2. **MNDWI** = `(B03 − B11) / (B03 + B11)` e **NDWI** =
   `(B03 − B08) / (B03 + B08)`. Água = `MNDWI > 0` **ou** `NDWI > 0,05`
   (limiar único, documentado).
3. Limpeza morfológica (fechamento/abertura de 1 pixel), remoção de
   componentes < 0,1 ha e seleção dos componentes que intersectam o corredor
   do trecho (100 m principal, 60 m pequeno).
4. Preenchimento de buracos, vetorização e recorte ao corredor (350 m
   principal, 150 m pequeno). Um polígono por trecho; quando não há água, o
   trecho fica com `status_geom="sem_agua"` e sem polígono.

O polígono é a **calha detectada**, não a planície. Se a máscara incluir
espelho d'água/lago conectado, o recorte e a mediana da largura declaram a
cauda (`cauda_longa`).

## 4. Largura medida

A largura representativa é a **mediana de 2 × distância medial** no polígono
da calha, amostrada no esqueleto (pixels de 10 m), excluindo 60 m nas
extremidades. `área / comprimento` é a conferência.

- Reportar mediana, média, p10, p90, mínimo, máximo e `n` de perfis.
- **Não usar `larguraMed`** da BCRS25 para classe: no Taquari ele registra
  623 m (planície/espelho d'água), não a calha (mediana medida 189 m).
- A linha BCRS25 pode correr sobre a margem; a largura e o buffer não podem
  ser derivados dela por `largura/2 + faixa`.

## 5. Classe de APP (Lei 12.651/2012, art. 4º, I)

Tabela legal, mostrada para contexto:

| Largura do leito (m) | Faixa mínima (m) |
|---|---|
| `< 10` | 30 |
| `10 a < 50` | 50 |
| `50 a < 200` | **100** |
| `200 a < 600` | 200 |
| `>= 600` | 500 |

**No escopo desta decisão, só a linha de 100 m é usada** (5 principais,
72–189 m). As classes de 30 m e 50 m não são aplicadas aos pequenos. Se um
trecho principal medir fora de 50–200 m, ele sai do escopo de 100 m e a
classe legal é recalculada/declarada; não se força 100 m.

## 6. Buffer pelas duas margens

O buffer é calculado a partir do **polígono do canal**:

```text
principal: buffer = channel_polygon.buffer(100 m)          # classe legal
pequeno:   buffer = channel_polygon.buffer(25 m)           # exploratório, não legal
buffer_left/right = buffer.difference(channel_polygon), dividido pela
                    linha de centro do polígono
```

- Não usar buffer fixo de 30 m.
- Não usar buffer de centroline (`largura/2 + faixa`) quando a linha não é o
  eixo.
- No principal, `buffer` é a classe legal de 100 m. No pequeno, `buffer` é
  **exploratório** e carrega `classe_app_m=NULL` e
  `buffer_tipo="exploratorio_25m_nao_legal"`.
- Entregar `buffer` (as duas margens, incluindo o canal) e, quando a divisão
  for possível, `buffer_left` e `buffer_right`; se falhar, manter `buffer`
  com `side="both"` e declarar `split_status`.

## 7. Incerteza declarada

| Fonte | Incerteza | Efeito |
|---|---|---|
| BCRS25 PEC C | ~20 m (erro médio) | posição da linha; não do polígono |
| S2 10 m | 1 pixel = 10 m | borda do polígono e largura |
| Composição/SCL | nuvem residual, sombra | falsos negativos em rio estreito |
| Data S2 × data CBERS | 13 dias no PoC | nível do rio e posição da margem |
| PAN 2 m (validação) | 2 m + Otsu | erro de margem medido |
| Pequenos | máscara fragmentada/sem água | **sem classe APP**; buffer 25 m exploratório |

**Teste 2 m independente do dono** (documento de decisão):

| Trecho | Largura aprox. | Mediana | p90 | Resultado |
|---|---:|---:|---:|---|
| Taquari | ~200 m | 2,0 m | 20 m | aprovado |
| Antas | ~140 m | 2,0 m | 35 m | aprovado |
| Castelhano | ~36 m | 107 m | 123 m | **falhou** |

O teste confirma: a máscara de 10 m reproduz a margem nos rios largos e perde
o canal nos pequenos. O PoC do worker tem uma validação própria (Taquari
6,0 m de mediana/15,1 m de máximo; Forqueta 9,1/17,0 m), consistente com o
teste do dono: mediana dentro de 15 m nos grandes, máximo marginal, pequenos
fora.

## 8. O que muda em relação à v5

| v5 | v6 (esta spec) |
|---|---|
| buffer `largura/2 + faixa` a partir da linha central | buffer a partir do polígono do canal, por margem |
| fallback fixo de 200 m sem largura | sem fallback fixo; classe 100 m nos grandes, sem classe nos pequenos |
| largura do OSM/`width` | largura medida em máscara S2/CBERS |
| `larguraMed` da BCRS25 poderia entrar como largura | `larguraMed` aposentado para classe |
| "30 m fixo" em trechos sem largura | 30 m nunca usado; 50 m não usado como classe legal nos pequenos |

## 9. Fora de escopo / pendências

- Integração no build publicado, mapa, frontend e deploy: **fora**; nada foi
  alterado ou publicado.
- Priorização, pesos, bandas, confiança e sensibilidade: **inalterados**.
- Pequenos (< 50 m): sem classe APP; testar 2 m em uma amostra de 10 cursos
  pequenos e/ou validação de campo. Resolver a faixa 40–60 m, onde 50↔100 m
  muda a área em 2×.
- Licença da BCRS25: Termo de Compromisso de Uso; verificar com o time antes
  de redistribuir a base ou derivados em produto público.
- A spec v6 completa (regeneração, S1/EVI, APP legal no crosscheck CAR)
  continua no #31; este documento cobre só geometria/APP.
