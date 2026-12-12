# 01 — Registro de decisões

Duas famílias de decisão governam a v6: as de **escopo** (2026-12-07, dono) e as
da **Fase 1** (2026-12-10, D1–D12). Nenhuma delas é resultado: são escolhas de
desenho que precisam ser justificadas no método e testadas na validação.

## 1. Decisões de escopo (2026-12-07, dono)

| ID | Decisão | Motivo | Consequência |
|---|---|---|---|
| E1 | Base de hidrografia passa a ser a **BCRS25 1:25.000** | escala melhor que a 1:50.000 e base oficial do Estado | linha pode seguir a margem; PEC-PCD C1 ~20 m |
| E2 | O buffer sai do **polígono do canal**, não da linha | a linha não é o eixo (ex.: Antas a ~30 m do centro) | exige máscara de água; buffer por margem |
| E3 | Classe de APP pela **largura medida**, não pelo `larguraMed` | no Taquari o atributo marca 623 m (planície/espelho), não a calha | `larguraMed` aposentado para classe |
| E4 | Escopo conservador: **só 100 m** nos grandes; **pequenos sem classe**; buffer 25 m exploratório; gargalos só > ~50 m | 10 m não mede < 50 m de forma contínua; 25 m não coincide com faixa legal | 216/500 sem classe; buffer exploratório declarado |
| E5 | **Incerteza declarada por trecho**, com origem (10 m, 8 m, 2 m) | erro precisa ser auditável, não escondido | campos de confiança e flags |

## 2. Decisões da Fase 1 (2026-12-10)

| ID | Decisão | Motivo | Consequência |
|---|---|---|---|
| D1 | Sub-trecho de **1 km** | unidade de decisão comparável ao longo da rede | 4.321 sub-trechos no pool; 500 selecionados |
| D2 | Incluir **fragmentos < 500 m** do Tier 0 | não descartar trecho curto do rio principal | 4 fragmentos curtos entram |
| D3 | **Pendentes do Tier 0 contam** dentro dos 500 | manter a janela do Taquari completa | 8 ordem 1–2 ocupam vaga e ficam sem classe |
| D4 | Tier 0 só na **janela dos 144** | comparabilidade com a v4 | não expande o Taquari inteiro; gap de 25 segmentos incluído |
| D5 | Tier 1 por **ordem Strahler decrescente** + id estável | prioriza rios maiores de forma determinística | 103 ord9, 33 ord8, 240 ord7, 44 ord6 |
| D6 | **Regime herdado do pai + verificado** por trecho | código do trecho pode diferir do pai | qualquer amostra desconhecida ⇒ trecho desconhecido |
| D7 | Polígono **BCRS25 = SEMA G040**; ANA só contexto | manter a base oficial estadual | 0/500 ids mudam; ANA não adotada |
| D8 | **Melhor cena seca por tile** S2 | reduzir nuvem e nível | 6 tiles; 199 trechos em fallback de borda |
| D9 | CBERS-4A só **validação amostral** | não bloquear o lote | nenhuma validação CBERS nova no lote |
| D10 | **Sem classe < 50 m** e sem gargalo até ~50 m | erro de geometria domina | 165 sem classe por largura |
| D11 | **Licenças SEMA/ANA pendentes** para publicação | falta `licenseInfo` na Base Hídrica | trava publicação, não o processamento interno |
| D12 | Ordem 1–2 **fora dos 500**, só cadastro | escopo conservador | 9.047 pais (7.007/2.040) com motivo |

## 3. Decisões de infraestrutura científica (2026-12-12)

| ID | Decisão | Motivo | Consequência |
|---|---|---|---|
| C1 | Estrutura em três camadas: norma, evidência, publicação | separar regra de resultado e de auditoria | esta pasta |
| C2 | `numeros.json` como fonte única dos agregados | números repetidos em 5 documentos já divergiram | tabelas passam a referenciar o JSON |
| C3 | `evidencia.json` liga afirmação a comando e hash | prova precisa ser reexecutável, não narrativa | manifesto com IDs `E*` |
| C4 | **Rodada adversarial** registrada em `02-validacao.md` | o que tenta derrubar a afirmação vale tanto quanto a prova | achados de 12/12 incorporados |
| C5 | Resultado negativo em primeiro plano | 0/10 e 216/500 são achados, não falhas | aparece no README e no paper |
| C6 | **Consumidor da base, não executor da IN**: a v6 consulta o `Regime` publicado (Anexo I) e faz análise preliminar subsidiária (Art. 7º, §1º) | a IN regula estudo de caracterização, não medição de largura | o produto não é parecer (Art. 20) e não vincula decisão (Art. 21) |
| C7 | **Multitemporal é limitação declarada**, não requisito desta versão | a IN exige multitemporal para periodicidade (Art. 10, § único); a largura usa uma cena seca | mediana plurianual de estiagens fica para a v6.1 (REQ-14) |
| C8 | **Checar canais artificiais** antes de tratar o lote como APP | Art. 9º, §2º exclui canal artificial; a BCRS25 não exclui | cruzamento com a camada "sem canais artificiais" pendente (REQ-13) |

## Como registrar uma decisão nova

1. Escolha o próximo ID na família certa (`E`, `D` ou `C`).
2. Preencha decisão, motivo e consequência — o motivo é o que permite revisar depois.
3. Atualize a norma (`00-spec.md`) se a decisão mudar requisito.
4. Rode o verify e regenere `numeros.json`/`evidencia.json` se houver impacto em número.
