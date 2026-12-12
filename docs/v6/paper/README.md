# Manuscrito v6 — esqueleto (não submetido)

**Status:** esqueleto de trabalho. Nenhuma seção está pronta para submissão.
**Título de trabalho:** *Estimativa de classe de APP por largura de canal com
Sentinel-2 de 10 m e filtro de regime: um estudo conservador na bacia
Taquari-Antas, RS*

**Autoria provisória:** Guilherme Hirsch (OrBee) — coautoria a definir
(hidrologia, direito ambiental, sensoriamento remoto).
**Dados e código:** `github.com/guihirsch/orbee.online`, commit `67fa03dc`; DOI
pendente (`03-dataset.md`).

---

## 1. Perguntas de pesquisa

- **RQ1.** Em que fração dos trechos a classe legal de APP é estimável com
  imagem óptica de 10 m sob gates conservadores? → 284/500 (56,8%), com
  gradiente por ordem: 100% na 9, 60,6% na 8, 37,1% na 7, 0% na 6.
- **RQ2.** Qual o erro da largura medida contra referência de 2 m, por faixa de
  largura? → 2,0–9,1 m de mediana em canais largos (3 do dono + 2 do worker);
  107 m no canal de ~36 m; 0/10 no teste pré-registrado dos pequenos.
- **RQ3.** O filtro de regime altera de forma material a área de APP estimada?
  → nos 144, separa 2.534,95 ha de área ripária de referência de 80,00 ha
  potenciais (base v4).

## 2. Contribuições que o artigo pode reivindicar

1. **Método operacional e conservador** para estimar classe de APP a partir de
   máscara de água Sentinel-2, com filtro de regime alinhado à IN SEMA 06/2026 e
   incerteza declarada por trecho.
2. **Resultado negativo pré-registrado:** imagem de 10 m (e PAN 2 m) não resolve
   canais < 50 m de forma contínua na área de estudo — 0/10 no teste, com
   critério definido antes da execução.
3. **Conjunto de dados aberto** de 500 trechos com largura, classe, confiança e
   proveniência (sujeito às licenças; ver `03-dataset.md`).

O que o artigo **não** reivindica: priorização de áreas, determinação legal de
APP, validação de campo, estimativa para a bacia inteira.

## 3. Esqueleto IMRaD

### Abstract (a escrever)

Estrutura: contexto (APP e monitoramento), lacuna (largura de canal em escala
estadual com imagem aberta), objetivo, método (BCRS25 + S2 10 m + regime +
gates), resultados (284/500 com classe; 216 sem; 0/10 nos pequenos), conclusão
(onde o método serve e onde não serve). Números vindos de `numeros.json`.

### 1. Introdução

- APP e o Código Florestal (art. 4º, I; leito regular no art. 3º, XIX).
- IN SEMA 06/2026: norma **procedimental** que manda consultar a Base Hídrica
  (Anexo I) e disciplina o estudo de caracterização de regime (campo,
  piezômetro, parecer com ART). O artigo **não executa** esse estudo: consome
  a classificação publicada e faz análise preliminar subsidiária (Art. 7º,
  §1º; caráter não vinculante no Art. 21).
- **Controvérsia:** a IN é contestada por entidades técnicas (Assema/RS) e
  por nota do Observatório Florestal, que alertam para classificação indevida
  de intermitentes como efêmeros no Pampa. O artigo cita a norma como
  referência vigente, não como endosso científico; a base legal primária é a
  Lei 12.651.
- Lacuna: medir largura de canal em escala de bacia com imagem aberta e
  declarar incerteza; a maioria dos mapas de APP usa buffer fixo ou base vetorial.
- Objetivo e RQs.

### 2. Trabalhos relacionados

- Largura de rio por satélite: GRWL (Allen & Pavelsky, 2018, Science) —
  Landsat 30 m, completo acima de ~90 m; RivWidthCloud (Yang et al., 2020,
  IEEE) — validação contra campo com RMSE ~99 m, MAE ~43 m, viés −20 m.
- Índices de água: NDWI (McFeeters, 1996), MNDWI (Xu, 2006), AWEI (Feyisa et
  al., 2014).
- APP no Brasil: mapeamento por CAR e sensoriamento remoto (a levantar e citar;
  não inventar).
- **Posicionamento:** não somos um algoritmo global de largura; somos um método
  conservador, juridicamente alinhado, com resultado negativo explícito.

### 3. Métodos

- Área de estudo e bases (BCRS25, Base Hídrica, S2).
- Seleção: universo, corte de 1 km, tiers, deduplicação.
- Regime: R1–R5, amostragem, confiança.
- Máscara e largura: parâmetros, esqueleto, exclusão de pontas.
- Classe: tabela legal, gates G1/G2, buffer.
- Incerteza e flags.
- **Desenho de validação atual** (3+2 trechos + 0/10) e **desenho que falta**
  (amostra probabilística estratificada por largura, referência 2 m/LiDAR).

### 4. Resultados

- PoC (10 trechos) e validação 2 m.
- 144 (regime e APP).
- 500 (classes, sem classe, sensibilidade, flags, cenas); instabilidade de
  21,1% a 1 px; área nominal de 7.083,0 ha em 2 margens; cobertura por ordem.
- Resultado negativo dos pequenos.

### 5. Discussão

- O que o proxy óptico mede e o que não mede (leito regular).
- Onde 10 m basta (50–200 m) e onde não basta (< 50 m; fronteiras 200/600 m).
- A classe muda com 1 px em 21% dos trechos; o piso de 50 m tem 188 trechos
  a ±10 m.
- Efeito de limiares fixos e de data única; proposta de mediana plurianual.
- Validade externa: amostra intencional; o que generaliza e o que não.

### 6. Conclusão

- Resposta às RQs, limites e próximo passo (validação e mediana plurianual).

### Declarações obrigatórias

- Disponibilidade de dados e código (com as restrições de licença).
- Contribuições dos autores; financiamento; conflito de interesse.
- Ética: sem dados pessoais; sem validação de campo nesta fase.

## 4. O que falta para submeter

| Pendência | Impacto | Depende de |
|---|---|---|
| Amostra de validação probabilística + referência independente | sustenta RQ2 | decisão de recursos e acesso a 2 m/LiDAR |
| Licença da Base Hídrica SEMA | permite publicar o derivado de regime | SEMA / decisão (Q14) |
| Licença de código | permite reuso | resolvida: MIT desde 12/12/2026 |
| DOI (Zenodo) | citação | depósito após licenças |
| Revisão de literatura de APP no Brasil | evita lacuna na introdução | pesquisa bibliográfica |
| Coautoria jurídica (leitura da IN e do art. 4º) | evita erro normativo | parceria |

## 5. Estratégia editorial (proposta)

1. **Preprint + dataset** (baixo atrito): EarthArXiv ou similar + Zenodo com
   DOI, assim que as licenças permitirem.
2. **Nota técnica / métodos** em revista de sensoriamento remoto aplicado ou
   ciência ambiental, com o resultado negativo em destaque.
3. **Artigo de acurácia** só depois da amostra de validação desenhada.

Critérios de escolha da revista: acesso aberto, aceitar nota técnica/dataset,
política de dados compatível com CC BY-NC e restrição da Base Hídrica, corpo
editorial com hidrologia/geoinformação. *(Não indico título específico sem
checar escopo e política de dados de cada periódico.)*
