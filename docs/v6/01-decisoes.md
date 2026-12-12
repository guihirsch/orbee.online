# 01 — Registro de decisões

Este é o registro do **porquê**. Ele separa decisão de resultado: a decisão
registra o que foi escolhido e o motivo; o resultado fica em `02-validacao.md`
e em `numeros.json`. Status possíveis: **vigente**, **superada em parte**,
**parcialmente resolvida**, **proposta** (ainda não decidida) e **em revisão**.

## 1. Decisões de escopo (2026-12-07, dono)

| ID | Decisão e motivo | Status | Observado / substituição |
|---|---|---|---|
| E1 | Base de hidrografia **BCRS25 1:25.000** (escala melhor que 1:50.000; base oficial do Estado) | vigente | linha pode seguir a margem; PEC-PCD C1 ~20 m |
| E2 | Buffer sai do **polígono do canal**, não da linha (a linha não é o eixo; ex.: Antas a ~30 m do centro) | vigente | exige máscara de água; buffer por margem |
| E3 | Classe de APP pela **largura medida**, não pelo `larguraMed` (no Taquari o atributo marca 623 m, planície/espelho) | vigente | `larguraMed` aposentado para classe |
| E4 | Escopo conservador: **só 100 m** nos grandes; **pequenos sem classe**; buffer 25 m exploratório; gargalos só > ~50 m | **superada em parte por G1** | "pequenos sem classe", buffer 25 e gargalo >50 seguem; a parte "só 100 m" foi substituída pela tabela completa (G1). O "216/500 sem classe" é resultado, não consequência da decisão |
| E5 | **Incerteza declarada por trecho**, com origem (10 m, 8 m, 2 m) | vigente | campos de confiança e flags |

## 2. Decisões da Fase 1 (2026-12-10, coordenação)

| ID | Decisão e motivo | Status | Observado / substituição |
|---|---|---|---|
| D1 | Sub-trecho de **1 km** (unidade de decisão comparável) | vigente | 4.321 sub-trechos no pool; 500 selecionados; resto ≥500 m vira reach final |
| D2 | Incluir **fragmentos < 500 m** do Tier 0 | vigente | 4 fragmentos curtos entram |
| D3 | **Pendentes do Tier 0 contam** dentro dos 500 | vigente | 8 ordem 1–2 ocupam vaga e ficam sem classe |
| D4 | Tier 0 só na **janela dos 144** | vigente | não expande o Taquari inteiro; gap de 25 segmentos incluído |
| D5 | Tier 1 por **ordem Strahler decrescente** + id estável | vigente | 103 ord9, 33 ord8, 240 ord7, 44 ord6; **viés de seleção declarado** (canais menores ficam fora) |
| D6 | **Regime herdado do pai + verificado** por trecho | vigente | 0 divergências no lote; qualquer amostra desconhecida ⇒ desconhecido |
| D7 | Polígono **BCRS25 = SEMA G040**; ANA só contexto | vigente, **não reverificado** | 0/500 ids mudam no teste de 10/12; relatório original em `/tmp` não foi preservado |
| D8 | **Melhor cena seca por tile** S2 | vigente | 6 tiles; **199 trechos em fallback** de borda — dois estimadores no mesmo lote |
| D9 | CBERS-4A só **validação amostral** | vigente | nenhuma validação CBERS nova no lote |
| D10 | **Sem classe < 50 m** e sem gargalo até ~50 m | vigente | 165 sem classe por largura; **123 entre 40 e 50 m** (falso negativo sistemático) |
| D11 | **Licenças SEMA/ANA pendentes** para publicação | **parcialmente resolvida** | BCRS25 verificada (CC BY-NC 4.0 BR) e código MIT; **SEMA pendente** |
| D12 | Ordem 1–2 **fora dos 500**, só cadastro | vigente | 9.047 pais (7.007/2.040) com motivo; **cobertura da rede enviesada** |

### 2.1 Gates da Etapa 2 (item 92, 2026-12-10)

Os gates eram chamados de Q1/Q2 no relatório da Fase 1; aqui passam a **G1/G2**
para não colidirem com as perguntas de escopo Q1–Q18.

| ID | Decisão e motivo | Status | Observado |
|---|---|---|---|
| G1 | **Tabela legal completa** para medianas ≥ 50 m: [50,200)→100, [200,600)→200, ≥600→500; buffer = classe; `fora_do_escopo_100m` quando ≠100 (a D10 só veda <50 m) | vigente | 227×100, 56×200, 1×500; sensibilidade só-100: 58 medianas ≥200, 1 ≥600 |
| G2 | **Suporte**: classe exige cobertura ≥0,5 e n ≥30; abaixo disso, sem classe, buffer 25, confiança baixa | vigente | 7 barrados; nenhum classificado com n<30 |

## 3. Decisões de infraestrutura científica (2026-12-12)

| ID | Decisão e motivo | Status | Observado |
|---|---|---|---|
| C1 | Estrutura em três camadas: norma, evidência, publicação | vigente | esta pasta |
| C2 | `numeros.json` como fonte única dos agregados | vigente | números repetidos já divergiram; tabelas referenciam o JSON |
| C3 | `evidencia.json` liga afirmação a comando e hash | vigente | 10 entradas E1–E10; E6 corrigido no v6.1 |
| C4 | **Rodada adversarial** registrada em `02-validacao.md` | vigente | achados de 12/12 incorporados |
| C5 | Resultado negativo em primeiro plano | vigente | 0/10 e 216/500 são achados, não falhas |
| C6 | **Consumidor da base, não executor da IN**: consulta o `Regime` do Anexo I e faz análise preliminar subsidiária (Art. 7º, §1º) | vigente | não é parecer (Art. 20) e não vincula decisão (Art. 21) |
| C7 | **Multitemporal é limitação declarada**, não requisito desta versão | vigente | mediana plurianual fica para a v6.1 (REQ-14) |
| C8 | **Checar canais artificiais** antes de tratar o lote como APP (Art. 9º, §2º) | vigente | cruzamento pendente (REQ-13) |
| C9 | Publicar **margem de classe e flag de estabilidade a 1 px**; declarar a instabilidade de 21,1% | **aplicada na v6.1 (documentação)** | 60/284 instáveis; 37 perdem classe com −10 m; 11 viram 200 com +10; 12 viram 100 com −10 |
| C10 | Separar **estimador de cena e de fallback** no relatório | **aplicada na v6.1 (documentação)** | 301 × 199; estratificado por largura, 95/88, 88/98, 100/94 |
| C11 | Declarar o **viés de cobertura** (500 são canais maiores; 9.047 pais de ordem 1–2 fora) | **aplicada na v6.1 (documentação)** | 100% ord9, 60,6% ord8, 37,1% ord7, 0% ord6 |
| C12 | Lista de **revisão manual**: 5 em 200,0 m, 18 classificados com área divergente, 1 de 500 m | **aplicada na v6.1 (documentação)** | ver §7 de `fase1-500.md` |
| C13 | Plano de **sensibilidade**: recorte 30/60/90 m, corredor 60/100/150 m, limiar 0/0,05/0,1 | proposta | não executado; não bloqueia a v6 |
| C14 | **Validação estratificada por fronteira de classe** | proposta | o teste 2 m atual é 3+2, não estratificado |

## 4. Parâmetros do método — valor e justificativa

Nenhum destes parâmetros muda a lei; todos mudam o resultado. Onde não há
fonte, o registro diz **sem justificativa registrada** — é uma dívida de
método, não uma escolha invisível.

| ID | Parâmetro | Valor | Origem / justificativa |
|---|---|---|---|
| P1 | Classes SCL válidas | {4, 5, 6, 7} | classes não-nuvem; sombra (3) excluída; escolha do PoC |
| P2 | Limiar MNDWI | > 0,0 | Xu (2006); padrão da literatura |
| P3 | Limiar NDWI | > 0,05 | **sem justificativa registrada**; escolha do PoC |
| P4 | Área mínima de componente | 0,10 ha | operacional do PoC; **sem justificativa registrada** |
| P5 | Morfologia | 1 px | operacional; **sem justificativa registrada** |
| P6 | Corredor | 100 m (principal) / 60 m (pequeno) | operacional; **sem justificativa registrada** |
| P7 | Recorte do polígono | 350 m / 150 m | operacional; **sem justificativa registrada** |
| P8 | Exclusão nas pontas | 60 m | operacional; em trecho de 236 m tira 51% do comprimento |
| P9 | Suporte mínimo de perfis | n ≥ 30 | G2; regra de bolso, não derivada |
| P10 | Cobertura mínima | ≥ 0,5 | G2; operacional |
| P11 | Janela seca | 2026-06-01/2026-08-31 | sazonal; **um ano só**; multitemporal é C7 |
| P12 | Fallback | 2026-08-01/02 + borda de órbita 5% | operacional; **dois estimadores** no lote |
| P13 | Dedup Tier 1 | 20 m | D5; operacional |
| P14 | Corte de 1 km | resto ≥ 500 m vira reach | D1 |
| P15 | Tabela de classe | 100/200/500 m | Lei 12.651/2012, art. 4º, I |
| P16 | Buffer exploratório | 25 m | E4; **não é faixa legal** |
| P17 | Desempate Tier 1 | fid, subidx | D5 |
| P18 | Flags | p90 > 3× mediana; área/compr. > 2,5×; ≥ 600 m | operacional; confiança alta vedada |

## 5. Mapa de supersessão

- **E4 → G1**: a parte "só 100 m" foi substituída pela tabela legal completa;
  "pequenos sem classe", buffer 25 e gargalo >50 continuam vigentes.
- **D11**: parcialmente resolvida (BCRS25 e MIT), SEMA pendente.
- **G1/G2**: antes chamados Q1/Q2 no relatório da Fase 1; não confundir com as
  perguntas de escopo Q1–Q18 de `09`/da documentação de revisão.

## 6. Como registrar uma decisão nova

1. Escolha o próximo ID na família (`E`, `D`, `G` ou `C`).
2. Preencha decisão, motivo, status e efeito esperado; o observado é atualizável.
3. Registre quem decidiu e o que reabre a decisão (nova evidência, IN, licença, validação).
4. Atualize `00-spec.md` se a decisão mudar requisito e regenere `numeros.json`/`evidencia.json` se mudar número.
