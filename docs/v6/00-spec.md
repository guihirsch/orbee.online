# Spec v6 — geometria do canal, APP e incerteza (candidata)

> **Documento normativo.** Aqui ficam definições, parâmetros e gates. Resultados,
> evidência e ameaças à validade estão em [`02-validacao.md`](02-validacao.md);
> todo número agregado vem de [`numeros.json`](numeros.json). Requisitos com ID
> (`REQ-*`) na seção 0.

**Status:** decisão técnica da Fase 1 aplicada ao PoC; v6 não congelada.
**Base:** branch `guihirsch/poc-geometria-bcrs25` · **Decisão de geometria:**
[`geometria.md`](geometria.md) (branch `docs/v6-geometria`, commit `ba8b1cb0`)
· **PoC:** [`poc-geometria-bcrs25.md`](poc-geometria-bcrs25.md) · **Issue
guarda-chuva:** #31.

Esta spec cobre **apenas** a geometria do canal, o filtro de regime
(IN SEMA 06/2026) e a classe de APP. Não altera pesos, bandas, confiança,
priorização, mapa público, frontend, deploy, DNS/TLS ou o método de
priorização.

## 0. Requisitos (REQ-*)

| ID | Requisito | Seção |
|---|---|---|
| REQ-01 | A hidrografia primária é a BCRS25 1:25.000; a linha serve à seleção e ao corredor, não como eixo do buffer. | §1 |
| REQ-02 | O regime da Base Hídrica SEMA é filtro **anterior** à classe: perm/temp segue; desconhecido é potencial/pendente; efêmero comprovado não tem APP. | §2, §2.1 |
| REQ-03 | A máscara de água usa S2 L2A 10 m, SCL {4,5,6,7}, MNDWI > 0 ou NDWI > 0,05, morfologia de 1 px e componentes ≥ 0,1 ha no corredor. | §3 |
| REQ-04 | A largura é 2 × distância medial no esqueleto, excluindo 60 m nas pontas; reporta mediana, média, p10, p90, mín, máx e n. | §4 |
| REQ-05 | A classe legal segue o art. 4º, I; **nunca** abaixo de 50 m de mediana; gates de suporte: cobertura ≥ 0,5 e n ≥ 30. | §5 |
| REQ-06 | O buffer deriva do polígono do canal: igual à classe quando há classe; 25 m exploratório (não legal) quando não há. | §6 |
| REQ-07 | Toda linha carrega fonte, data e confiança de regime e de largura; flags de espelho, área divergente, cauda longa e nuvem. | §7 |
| REQ-08 | A unidade de seleção é o sub-trecho de 1 km; a lista é congelada antes de qualquer máscara, com hash SHA-256 e SHA-1 por trecho. | §10 |
| REQ-09 | A cena é a melhor cena seca por tile MGRS; borda de órbita usa fallback de mediana declarado. | §10 |
| REQ-10 | O acesso à Base Hídrica SEMA usa cache durável; o serviço tem cadeia TLS incompleta e o risco é declarado, não oculto. | §2.1, `04-reprodutibilidade.md` |
| REQ-11 | A prova é executável e offline sobre os artefatos versionados; qualquer commit invalida a evidência Atesto (tree-bound). | `04-reprodutibilidade.md` |
| REQ-12 | Números agregados vêm de `numeros.json`, gerado dos CSVs; documento que contradiz o JSON é erro de documento. | `README.md` |
| REQ-13 | O lote deve ser cruzado com a camada "Trecho de drenagem sem canais artificiais" da SEMA; canal artificial (Art. 9º, §2º da IN 06/2026) não recebe classe. **Checagem pendente** (sem o cache da base em 12/12). | §2.1 |
| REQ-14 | A largura usa **uma cena seca por tile**. A análise multitemporal do Art. 10, § único da IN é **limitação declarada** desta versão; a mediana plurianual de estiagens fica para a v6.1. | §2.1, `02-validacao.md` |
| REQ-15 | Todo trecho com classe carrega `margem_classe_m` e `classe_estavel_1px`; a documentação declara a instabilidade de 21,1% a 1 px. | §5, `02-validacao.md` §4.5 |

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
| Acurácia | PEC-PCD Classe C1; erro médio admitido de 20 m a 1:25.000 |
| Licença | CC BY-NC 4.0 BR declarada no catálogo IEDE/RS para as camadas de hidrografia da SEMA; Termo de Compromisso de Uso SEMA-RS no ZIP: uso em projetos, vedada comercialização sem autorização, crédito obrigatório; base bruta não redistribuída |
| Limitação | a linha pode seguir a margem, não o eixo; `larguraMed` não é calha |

A BCRS25 fornece a **linha** (`Trecho_Drenagem`) e o nome do rio. A **Base
Hídrica** publicada pela SEMA (Trecho de Drenagem sem canais artificiais)
usa a BCRS25 como referência e fornece o campo `Regime`, consultado antes da
classe (seção 2.1). O polígono do canal, a largura e o buffer vêm da máscara
de água em imagem (Sentinel-2 L2A 10 m; CBERS-4A como segunda opção), não da
linha e não do `larguraMed`.

## 2. Decisão de escopo (dono, 2026-12-07)

**A v6 não realiza o estudo de caracterização da IN 06/2026.** Ela **consome**
a classificação de regime já publicada pela SEMA — a consulta prévia que o
Anexo I da IN manda fazer — e faz uma **análise preliminar subsidiária**
(Art. 7º, §1º), que pode usar imagens de satélite. O estudo da IN (campo,
piezômetro, parecer com ART) é de outro produto e de outro profissional.

**Filtro de regime antes da classe.** Cada trecho consulta o campo `Regime`
da Base Hídrica da SEMA. Só `Permanente ou Temporário` segue para a classe
por largura; `Desconhecido` é APP potencial/pendente; `Efêmero comprovado`
(estudo da IN 06/2026) não tem APP. As regras R1–R5 estão na seção 2.1.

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

### 2.1 Filtro de regime (IN SEMA 06/2026)

A consulta prévia à Base Hídrica é exigida pelo **Anexo I** da IN 06/2026:
antes de definir procedimentos, consulta-se o "Trecho de drenagem sem canais
artificiais" no site da SEMA e verifica-se o campo `Regime`. A **BCRS25** é
fonte oficial listada no **Art. 19, I**. A IN não é executada por nós: o
estudo de caracterização (campo, piezômetro, parecer com ART — Art. 20) é de
outro produto. O que fazemos é **análise preliminar subsidiária** com imagens
(Art. 7º, §1º), e o resultado tem caráter **subsidiário**, não vinculante
(Art. 21).

O filtro é **anterior** à classe de APP: ele decide se o trecho é curso
d'água para fins de APP; a classe por largura só se aplica depois.

**Canal artificial (Art. 9º, §2º).** A IN não se aplica a canais de origem
artificial, salvo se resultarem de intervenção em curso natural. A camada da
SEMA já exclui canais artificiais; a BCRS25 usada na seleção não. O lote dos
500 precisa ser cruzado com a camada "sem canais artificiais" antes de ser
tratado como APP (REQ-13, pendente).

- **R1.** Para cada trecho, consultar o campo `Regime` da Base Hídrica da SEMA.
- **R2.** `Permanente ou Temporário`: segue para a classe de APP por largura
  medida.
- **R3.** `Desconhecido`: não entra como APP devida; entra como APP potencial,
  `regime_status="desconhecido"` e pendência de estudo ou campo.
- **R4.** `Efêmero comprovado` (estudo conforme a IN 06/2026): sem APP. A
  classificação vale só para o trecho analisado, nunca para o rio inteiro
  (Art. 5º).
- **R5.** Toda classificação carrega fonte, data e confiança. Sem isso, volta
  para `desconhecido`.

A Base Hídrica publicada em 2026 tem dois valores no campo `Regime`:
`Permanente ou Temporário` e `Desconhecido`. Ela **não separa** perene de
intermitente; o valor combinado é registrado como
`regime_status="permanente_ou_temporario"` e não é desdobrado sem estudo.
A Nota Técnica DRHS nº 001/2023 registra a regra da base — ordem 1–2 =
`Desconhecido`, ordem >= 3 = `Permanente ou Temporário` —, que é **regra
operacional da base, não da IN**: o Anexo I da IN apenas diz que, quando o
trecho é `Desconhecido`, a autoridade pode exigir o estudo de caracterização.

**Multitemporal (Art. 10, § único).** A IN exige, na análise de periodicidade,
imagens de diferentes períodos e estações. A v6 usa **uma cena seca por
tile**; isso não é descumprimento (não classificamos regime), mas é
**limitação de largura** e está declarada em `02-validacao.md` (REQ-14).
A mediana plurianual de estiagens é o caminho para a v6.1.

No recorte de 144 trechos da v4 (todos no Rio Taquari), a consulta de
2026-12-08 resultou em **140 `permanente_ou_temporario`**, **4
`desconhecido`** (trechos que cruzam segmento desconhecido) e **0 efêmero
comprovado**. A área ripária de referência (v4) ficou em **2534,95 ha** e a potencial em
**80,00 ha**, sobre a base APP existente de 2614,95 ha (buffer de 200 m da
v4; ver seção 5). A tabela por trecho está em
`v2_validation/poc-geometria-bcrs25/poc_regime_144.csv`.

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

### 5.1 APP devida vs APP potencial

A classe por largura só se aplica aos trechos que passaram pelo filtro de
regime (R2). A tabela abaixo separa o que é APP devida do que é apenas
potencial:

| Regime (Base Hídrica) | `regime_status` | `app_devida` | Área |
|---|---|---|---|
| `Permanente ou Temporário` | `permanente_ou_temporario` | `sim` | entra na classe por largura |
| `Desconhecido` | `desconhecido` | `pendente` | APP potencial; não conta como devida |
| `Efêmero comprovado` (estudo IN 06/2026) | `efemero` | `nao` | sem APP |

- `app_devida_ha` é a área da base APP existente atribuída a trechos com
  regime conhecido; `app_potencial_ha` é a área dos trechos desconhecidos.
- **Efêmero sai da conta**; **desconhecido não é APP devida**.
- No PoC de 144 trechos, a base APP é o `area_ha` da v4 (buffer ripário de
  200 m já publicado), **não** a faixa legal do art. 4º, I. O filtro só
  separa devida/potencial; não recalcula a classe. Resultado: 2534,95 ha
  devida e 80,00 ha potencial (base 2614,95 ha). A classe dos 10 trechos do
  PoC continua 100 m nos 5 grandes e sem classe nos 5 pequenos.
- A área de 144 trechos é a base existente da v4; ela não substitui a
  classe legal medida no PoC e não deve ser lida como faixa de APP de 200 m.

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
| BCRS25 PEC-PCD C1 | ~20 m (erro médio) | posição da linha; não do polígono |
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

### 7.1 Campos de regime e confiança

Toda linha do artefato de 144 trechos carrega:

| Campo | Valores | Observação |
|---|---|---|
| `regime_status` | `perene`, `intermitente`, `efemero`, `desconhecido`, `permanente_ou_temporario` | o último é o valor combinado da Base Hídrica |
| `regime_source` | `base_hidrica_sema`, `estudo_in06`, `campo` | fonte da classificação |
| `regime_date` | `AAAA-MM-DD` | data da consulta/estudo |
| `regime_confidence` | `alta`, `media`, `baixa` | força da correspondência e da fonte |
| `app_devida` | `sim`, `nao`, `pendente` | decide a área devida/potencial |
| `app_devida_ha`, `app_potencial_ha` | decimal | área sobre a base APP existente |

- A correspondência espacial usa amostragem a cada 10 m do trecho e o
  segmento nomeado `Rio Taquari` mais próximo; distância média/máxima,
  `objectid` e a fonte ficam no CSV/JSON.
- Se qualquer amostra do trecho cair em segmento `Desconhecido`, o trecho
  inteiro fica `desconhecido`/`pendente`; a APP devida não é rateada.
- A linha BCRS25 pode estar deslocada da linha do trecho (PEC-PCD C1 ~20 m;
  neste recorte a distância média chegou a ~90 m em um trecho). Por isso a
  confiança é declarada e os trechos de baixa confiança são revisáveis.
- Sem fonte/data/confiança, o trecho volta para `desconhecido` (R5).

### 7.2 Teste 2 m nos cursos pequenos (2026-12-08)

O teste pré-registrado da seção 9 foi executado na cena PAN
`CBERS_4A_WPM_20260719_207_150_L4` (2026-07-19): **0 de 10** trechos
passaram (critério: cobertura ≥ 80%, erro mediano de margem < 10 m e
p90 < 15 m, com ≥ 8/10 para o teste passar). Relatório completo em
[`teste-2m-pequenos.md`](teste-2m-pequenos.md); artefatos em
`v2_validation/teste-2m-pequenos/`.

- **Nuvem na cena:** R08 Castelhano (fração CMASK 1,000) e R10 Estrela
  (0,975) ficaram sem estação válida; R07 Coqueiro perdeu 80/201
  estações e os três transectos de margem à sombra difusa.
- **Dossel fechado:** nos 5 adicionais (ordem 1–2, primeiros fids
  estáveis sem nuvem densa), nenhum fio d'água é distinguível no PAN —
  margens sem leitura, sem valores inventados.
- **Máscara Otsu no corredor de 150 m** classifica cobertura escura
  (floresta/sombra), não água, no mosaico urbano/florestal de R09
  (erro mediano de margem 85,8 m). Nem R06 Boa Vista (céu limpo,
  pastagem) fechou: cobertura 100%, largura mediana 36,9 m, mas p90 do
  erro de margem 18,8 m ≥ 15 m.
- **Decisão (ramo de falha):** mantém-se o escopo conservador —
  pequenos sem classe APP, buffer de 25 m exploratório, gargalos só
  acima de ~50 m. Os números mergeados não mudam (seção 2; regime
  140/4/0 e áreas APP da seção 2.1). Pela mediana da máscara, só R12
  (58,0 m) cai na faixa secundária 40–60 m — como as medianas florestais
  medem mancha de cobertura, a faixa 40–60 m continua pendente.

## 8. O que muda em relação à v5

| v5 | v6 (esta spec) |
|---|---|
| buffer `largura/2 + faixa` a partir da linha central | buffer a partir do polígono do canal, por margem |
| fallback fixo de 200 m sem largura | sem fallback fixo; classe 100 m nos grandes, sem classe nos pequenos |
| largura do OSM/`width` | largura medida em máscara S2/CBERS |
| `larguraMed` da BCRS25 poderia entrar como largura | `larguraMed` aposentado para classe |
| "30 m fixo" em trechos sem largura | 30 m nunca usado; 50 m não usado como classe legal nos pequenos |
| sem filtro de regime; classe só pela largura | filtro de regime por trecho antes da classe: `Regime` da Base Hídrica; `Permanente ou Temporário` segue, `Desconhecido` vira APP potencial/pendente, `Efêmero comprovado` sem APP |

## 9. Fora de escopo / pendências

- Integração no build publicado, mapa, frontend e deploy: **fora**; nada foi
  alterado ou publicado.
- Priorização, pesos, bandas, confiança e sensibilidade: **inalterados**.
- Pequenos (< 50 m): sem classe APP. O teste 2 m em 10 cursos pequenos
  (2026-12-08, seção 7.2) **falhou (0 de 10)** — nuvem na cena, dossel
  fechado nos adicionais e máscara Otsu do corredor classificando
  cobertura escura. Resta validação de campo (opcional, não executada)
  para resolver a faixa 40–60 m, onde 50↔100 m muda a área em 2×.
- **Base Hídrica (SEMA):** consultada em 2026-12-08 no FeatureServer
  público (`.../DRHS/Trecho_drenagem_IN_SEMA_06_2026/FeatureServer/0`;
  camada atualizada em 2026-08, campo `regime`). O serviço não declara
  `licenseInfo`; usar com crédito, sem uso comercial, sem redistribuir a
  camada bruta, e registrar o licenciamento como pendente de confirmação da
  SEMA. O servidor omite o intermediário TLS; a consulta foi verificada com
  o intermediário Thawte. Confirmar termo de uso e estabilidade do serviço
  antes de automatizar.
- **Licença da BCRS25:** CC BY-NC 4.0 BR declarada no catálogo IEDE/RS para
  as camadas de hidrografia da SEMA, além do Termo de Compromisso de Uso
  SEMA-RS no ZIP; uso não comercial com crédito. Verificar com o time antes
  de redistribuir a base bruta ou derivados em produto público; detalhes em
  [`CREDITOS.md`](../../CREDITOS.md). O artefato versionado do regime é uma
  tabela de atributos (144 linhas), não a camada geométrica.
- **LiDAR federal:** cobertura exata no Taquari não confirmada; se
  disponível, refinar a máscara dos pequenos e a largura/APP.
- **Cobertura dos 144:** 25 segmentos nomeados `Rio Taquari` na janela
  consultada (11,02 km) não são cobertos pelos 144 trechos da v4, incluindo
  6 segmentos `Desconhecido` (2,84 km). A tabela de 144 não representa o rio
  inteiro; expandir o universo ou resolver a cobertura antes de usar como
  denominador da bacia.
- **Trechos mistos:** 4 trechos cruzam segmento `Desconhecido` e ficam
  pendentes; resolver por estudo/campo conforme a IN 06/2026.
- **Efêmero:** nenhum caso comprovado; qualquer alegação exige estudo
  específico da IN 06/2026 e vale só para o trecho analisado (Art. 5º).
- A spec v6 completa (regeneração, S1/EVI, APP legal no crosscheck CAR)
  continua no #31; este documento cobre só geometria, regime e APP.

## 10. Fase 1 conservadora — 500 trechos (2026-12-10)

Relatório completo: [`fase1-500.md`](fase1-500.md); artefatos em
`v2_validation/fase1-500/`. Plano item 82, reconferência 89, teste D7 90,
aprovação D1–D12 (item 92). PR draft, sem merge/deploy/publicação; os
números dos 144 (§2.1) permanecem intactos.

- **Regra congelada (Etapa 1, antes de qualquer máscara):** universo
  BCRS25 `Trecho_Drenagem_Ordem` ∩ `Bacia_Hidrografica` Taquari-Antas
  (EPSG:31982, comprimento cheio); pais ≥ 1 km = 12.097 (ordem 1–2: 9.047;
  ordem ≥ 3: 3.050; pool cortado 4.321). Corte de 1 km (resto ≥ 500 m
  separa, < 500 m funde; nunca entre segmentos); id `F1-<fid>-<subidx>` +
  SHA-1 do WKT. Tier 0 = linha fundida Rio Taquari na janela dos 144
  (19 componentes, 75,72 km → 80 reaches, incl. 4 curtos < 500 m);
  Tier 1 = ordem ≥ 3, Strahler decrescente/fid/subidx, dedup 20 m vs.
  Tier 0 (32 pais excluídos) → 420. Total **500**, soma **515,814 km**,
  SHA-256 da lista `dd541184…9e57de`. Regime por trecho: herdado do pai
  + verificado (amostragem 10 m, pontos interiores; qualquer
  Desconhecido ⇒ desconhecido), divergência marcada (D6).
- **D7:** SEMA G040 é geometricamente idêntica à BCRS25 (Δ simétrica
  0,000 km²; 0/500 ids mudam) — manter a BCRS25 é usar a mesma
  delimitação oficial estadual. ANA é só contexto (51 ids da foz do
  Jacuí se adotada; não adotada).
- **Classe (gates da Etapa 2):** sem água/sem perfis → regime ≠
  Permanente/Temporário → Tier 0 ordem 1–2 → mediana < 50 m → suporte
  (cobertura < 0,5 ou n < 30) → tabela legal do art. 4º, I para
  medianas ≥ 50 m ([50,200)→100, [200,600)→200, ≥600→500), buffer =
  classe, `fora_do_escopo_100m` quando ≠ 100. O ramo ≥ 200 m é
  **recalculado/declarado** conforme a seção 5 (não se força 100 m);
  divergência consciente vs. o código do PoC (buffer fixo 100 m no ramo
  fora do escopo, nunca exercitado nos 5 principais). A alternativa
  só-100 conta apenas como sensibilidade (medianas ≥ 200 m: 58;
  ≥ 600 m: 1), nunca como classe atribuída. Resultado do lote:
  284 com classe (227×100, 56×200, 1×500); 216 sem classe
  (165 < 50 m, 36 sem água/perfis, 8 desconhecido, 7 suporte).
- **Exclusões (D12):** os 9.047 pais ordem 1–2 ≥ 1 km ficam fora dos 500,
  cadastrados em `cadastro_exclusoes_ordem12.csv` com
  `motivo_exclusao=ordem_1_2_fora_fase1_conservadora_D12`.
- **Incerteza por trecho:** cobertura do polígono, `n_perfis`, SCL
  inválida no corredor, cena/data/nuvem por tile e flags
  `espelho_possivel` (área/comprimento ≥ 600 m; 19 trechos) e
  `area_divergente_mediana` (área/comprimento > 2,5× a mediana; 21), que
  vedam confiança alta de largura. Cobertura de imagem: melhor cena
  seca por tile (D8) em 6 tiles MGRS ocupados pelos 500 (22JDN 167,
  22JCN 103, 22JDP 98, 22JCP 64, 22JEP 51, 22JDM 17), com fallback
  mediana 2026-08-01 do PoC em 199 trechos de borda de órbita.
- **Pendências:** licenças SEMA/ANA para publicação (D11); sem classe
  < 50 m e sem gargalo até ~50 m (D10); CBERS só amostral (D9, nenhuma
  nova neste lote); sem integração ao build publicado/frontend/deploy.
