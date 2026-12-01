# Protocolo de campo pré-registrado — validação da v5

**Ticket:** #16 (Fase 0) · **Status:** pré-registro; válido para a primeira
campanha que validar a v5 congelada (ou a v4, se a campanha ocorrer antes da
v5). **Este documento é a versão registrada antes de qualquer medição de
campo.** O commit que o adiciona é o registro; o SHA e a data efetiva da
campanha entram no relatório final.

Mudanças depois do primeiro dado coletado são **emendas datadas**, com motivo e
impacto declarados; a análise primária continua sendo a versão registrada em
T0. Não há análise interina, troca de banda depois de ver o campo nem ajuste de
pesos/cortes com os dados de campo.

## 1. Objetivo e hipóteses

Validar a **v5 congelada** (ou a v4, como baseline pré-campo) contra medição de
campo independente, cega à banda. O campo não ajusta o alvo; ele mede o quanto
o ranking e as bandas acertam.

Hipóteses pré-registradas:

- **H1 (ordenação):** a proporção de trechos que necessitam restauração cresce
  de Baixa → Média → Alta → Urgente.
- **H2 (precisão operacional):** a precisão de Urgente+Alta para
  “necessita restauração” é maior que a prevalência geral; o limite inferior
  do IC de 95% é reportado, não apenas o ponto.
- **H3 (rank):** o escore contínuo tem associação positiva com a severidade
  ordinal de campo (Spearman > 0), com IC por bloco.
- **H4 (calibração):** a proporção observada de “necessita restauração” é
  monotônica nos decis de escore; desvios são reportados, não corrigidos.

Não há hipótese de “acurácia” global: sem amostra probabilística de toda a
bacia e sem verdade completa, o máximo é validade convergente + incerteza.

## 2. Desenho amostral

### 2.1 Universo e unidade

- **Universo:** todos os trechos da versão congelada (v5; na v4, 144 trechos do
  Taquari). A lista é fixada antes do sorteio, com `id`, `band`, `score`,
  `centroid` (ou geometria) e `block_id` (blocos de 5 km do harness).
- **Unidade amostral:** o trecho (segmento de ~500 m). A unidade de análise
  para IC é o **bloco espacial** (trechos vizinhos compartilham buffer e não
  são independentes).
- **Estratos:** as quatro bandas relativas da versão congelada — `Urgente`,
  `Alta`, `Média`, `Baixa`. A alocação é **igual por estrato** (não
  proporcional), para comparar bandas e evitar que Urgente fique com n
  insuficiente. Os pesos de população `N_h` entram na estimativa agregada.

### 2.2 Tamanho da amostra

Alvo: **20 trechos por banda ou censo quando a banda tiver menos de 20**.
Com a distribuição da v4 (15/26/67/36) isso dá 15 + 20 + 20 + 20 = **75
trechos** (52% do universo). Se a soma ficar abaixo de 60, ampliar para 25 por
banda onde houver estoque, até o máximo de 100; o alvo mínimo aceitável é 60
(quando o estoque permitir).

Justificativa (pré-registrada):

- proporção conservadora `p = 0,5`, 95%: metade da largura de um IC de Wilson
  com n=75 é ±0,11; com correção de população finita (N=144) cai para ±0,08.
  Para `p = 0,75` (esperado), ±0,10 sem FPC e ±0,07 com FPC.
- Urgente+Alta reúne ~35 trechos na v4; a precisão combinada tem meia-largura
  esperada de ±0,14–0,16 (Wilson, p=0,75–0,50) e cai com a correção de
  população finita/desenho; o IC por bloco é o que vale, não a expectativa.
  É a estimativa operacional mais importante; por isso a alocação igual.
- poder de 80%, alfa 0,05 bilateral, para Spearman com n=75: detecta
  `|rho| ≥ 0,32`. Correlações menores não serão distinguidas de zero; isso
  será declarado, não “compensado” com mais análise.
- por banda, n=20 dá meia-largura conservadora de ±0,20 (p=0,5); as estimativas
  por banda são **descritivas**, não confirmatórias.

O cálculo usa N=144 como referência; se a v5 tiver mais trechos, a FPC fica
mais próxima de 1 e a precisão melhora marginalmente. O número de estratos e
o alvo por estrato não mudam depois do sorteio.

### 2.3 Sorteio aleatório

Procedimento reproduzível, executado uma vez em T0 e arquivado com a lista:

1. Ordenar os trechos de cada banda por `(block_id, id)`.
2. Para cada banda `h`, criar `rng_h = random.Random(sha256(f"{seed}:{h}"))`
   com a seed pública **`v5-campo-2026-11`** (string; não trocar).
3. Sortear `k_h = min(20, N_h)` trechos **sem reposição**. Em seguida sortear
   uma lista de reserva de `min(10, N_h - k_h)` trechos, na mesma ordem.
4. Se um trecho for inacessível, usar o próximo da reserva **da mesma banda**;
   registrar motivo, data e substituição. Nunca trocar por conveniência.
5. Arquivar a lista completa (código, `id`, banda, bloco) na chave selada. A
   via de campo/auditoria leva **só código e bloco**, nunca a banda; o mapa
   código → `id`/banda fica com o analista (ver §3).

O sorteio é auditável: a seed, o algoritmo e o SHA-256 da lista entram no
relatório. Re-sortear só é permitido antes da primeira visita e com motivo
documentado (ex.: lista continha trecho fora da bacia por erro de geometria).

## 3. Cegamento à banda

O objetivo é que quem mede **não saiba** a banda, o escore, o rank nem a
precisão esperada do trecho.

- Cada trecho sorteado recebe um **código opaco** `T-001..T-0NN`, atribuído por
  sorteio independente (seed `v5-campo-codigos-2026-11`), sem relação com
  banda, score ou ordem geográfica.
- O kit de campo mostra apenas código, coordenadas, acesso e ficha. Não mostra
  banda, cor da banda, score, rank, mapa de prioridade nem o painel do portal.
- O mapa de códigos → `id`/banda fica com o analista responsável, em arquivo
  separado (não versionado no repo público), e só é aberto depois do
  **data lock** (§7).
- O líder de campo não recebe a lista estratificada; recebe apenas os kits.
  Se a equipe for pequena, a pessoa que mede não é a que faz a análise e não
  participa da abertura da chave.
- Fotos e fichas usam o código opaco; metadados EXIF de GPS são mantidos, mas
  nomes de arquivo não contêm banda.
- O cegamento é quebrado apenas após: (a) fichas digitalizadas, (b) checagem
  de qualidade, (c) assinatura do data lock. Qualquer vazamento acidental é
  registrado e reportado; não se “recria” o cego.

## 4. Medição de campo

### 4.1 Unidade e parcelas

Em cada trecho, alinhar 3 parcelas de **10 m × 10 m** no buffer ripário de
200 m: no início, no meio e no fim do segmento de ~500 m, deslocadas 10 m para
o lado da margem quando necessário. Se o ponto cair em água, barranco
inacessível ou edificação, deslocar perpendicularmente até 30 m e registrar o
deslocamento. Medir:

- cobertura de **vegetação lenhosa nativa** (% da parcela, classes de 5%);
- altura média e máxima do dossel nativo (m, 3 árvores dominantes);
- **regeneração nativa** (contagem de lenhosas 0,5–2 m e cobertura %);
- cobertura de **exóticas invasoras** (gramíneas e lenhosas, %);
- solo exposto (%), erosão (nenhuma/leve/severa), presença de água e largura do
  canal (m);
- uso do entorno (floresta, pastagem, lavoura, urbano, silvicultura, água);
- ameaças visíveis (gado, fogo, lixo, drenagem, corte);
- evidência de restauração (plantio, regeneração assistida, cercamento).

### 4.2 Desfechos

**Primário (binário):** `degradado` = cobertura média de vegetação lenhosa
nativa nas 3 parcelas **< 30%**.

**Co-primário operacional (binário):** `necessita_restauracao` = `degradado`
**ou** (cobertura nativa < 50% **e** pelo menos um indicador de degradação:
erosão severa, cobertura de exóticas ≥ 50%, regeneração nativa ausente, ou
solo exposto ≥ 30%). A regra é aplicada por duas pessoas independentes;
divergência vai para arbitragem de um terceiro antes do data lock.

**Secundários:** cobertura nativa contínua (%), severidade ordinal 1–4
(1 = floresta bem conservada; 2 = degradação leve; 3 = degradação moderada;
4 = degradação severa/solo nu), altura de dossel, regeneração, exóticas,
erosão, largura do canal, acesso.

### 4.3 Procedimento e QA

- Treinamento de 2 dias + piloto em **5 trechos fora da amostra** (não entram
  na análise; servem para calibrar a ficha e a régua de classificação).
- Duas duplas de campo; cada trecho visitado por uma dupla. 10% dos trechos
  são revisitados por outra dupla para concordância (kappa); se kappa < 0,60
  no desfecho primário, reforçar treinamento e registrar.
- Ficha em papel + foto; digitalização em até 24 h; backup diário.
- Fotos: início, 1/3, 2/3, fim, parcela 1–3 e panorama, sempre com o código
  visível no quadro; sem rostos, placas ou nomes de proprietários.
- GPS: WGS84, precisão estimada; anotar datum e hora. Não publicar coordenada
  de acesso privado.

## 5. Métricas e análise pré-registrada

### 5.1 Métricas primárias

Seja `h` o estrato, `N_h` o tamanho da população, `n_h` a amostra e `y_h` o
número de positivos para o desfecho.

- **Precisão de Urgente+Alta** (`PPV_UA`) para `necessita_restauracao`:
  `Σ_{h∈{U,A}} N_h · y_h/n_h ÷ (N_U + N_A)`. Reportar também a precisão
  não ponderada por banda, para transparência.
- **Recall de Urgente+Alta**: `TP / (TP + FN)`, com `TP` como acima e
  `FN = Σ_{h∈{M,B}} N_h · (1 - y_h/n_h)`.
- **Matriz de confusão 4×2** (banda × desfecho) e **precisão por banda**, com
  IC de Wilson.
- **Rank:** Spearman entre `score` e severidade ordinal de campo, e tau-b de
  Kendall; top-20 entre os trechos amostrados vs top-20 do ranking (sobreposição),
  se a amostra tiver ≥20 trechos com severidade.
- **Calibração:** proporção observada por banda e por decil de escore;
  Brier score ponderado; curva observado × previsto. Sem teste formal de
  calibração como critério de aprovação (n insuficiente para isso).

### 5.2 Intervalos e dependência espacial

- IC primário: **bootstrap por bloco espacial** (5 km), 10.000 reamostragens,
  seed `v5-campo-bootstrap-2026-11`, reamostrando blocos inteiros e
  recalculando as estimativas ponderadas. Reportar IC percentílico 95%.
- IC de Wilson por banda como descritivo; não substitui o IC por bloco.
- Trechos no mesmo bloco não são independentes; nenhuma análise trata
  `n=75` como 75 observações independentes.
- Sensibilidade: repetir com blocos de 2,5 km e 10 km; se a conclusão mudar,
  reportar as duas e não escolher a mais favorável.
- Dados faltantes: não imputar o desfecho primário. Se um trecho não puder ser
  medido, usar reserva; se ainda assim faltar, reportar a taxa e fazer análise
  de sensibilidade com e sem os faltantes. Nenhuma substituição por “zero”.

### 5.3 Critérios de interpretação (pré-registrados)

Não há “aprovação” binária da v5 por um único número. O relatório deve
declarar:

- **Validade convergente:** H1/H2/H3 com IC; se o IC de `PPV_UA` incluir 0,50
  ou menos, a v5 **não** pode ser chamada de validada; continua prospecção.
- **Utilidade operacional:** se o limite inferior do IC de `PPV_UA` for
  ≥ 0,60 e o de recall ≥ 0,50, o ranking pode ser usado para triagem com a
  ressalva de que não é diagnóstico.
- **Calibração:** reportar desvios; não reajustar pesos/cortes na v5. Se o
  campo mostrar calibração ruim, a decisão é v6 com nova validação, não
  remendo na v5.
- **Poder:** resultados com IC muito largo são “inconclusivos”, não
  “negativos”. O relatório declara a precisão alcançada.

## 6. Cronograma

Datas relativas a **T0 = congelamento da v5 + registro deste protocolo**:

| Marco | Prazo | Entrega |
|---|---|---|
| T0 | semana 0 | v5 congelada; protocolo versionado; lista sorteada e selada; kits impressos |
| Treinamento/piloto | T0 + 2 semanas | 5 trechos fora da amostra; calibração da régua; ajuste de logística (sem mudar desfecho) |
| Campo | T0 + 4 a 10 semanas | 75 trechos (ou alvo definido); ~2–3 trechos/dia por dupla, 4 dias/semana |
| Digitação/QA | T0 + 10 a 12 semanas | fichas digitalizadas, 10% revisitados, divergências arbitradas |
| Data lock | T0 + 12 semanas | base assinada; mapa de códigos aberto; análise começa |
| Análise | T0 + 12 a 14 semanas | métricas, IC por bloco, calibração, rank |
| Relatório | T0 + 16 semanas | relatório técnico + pacote de reprodutibilidade; sem preprint antes da revisão interna |

Janela alvo: **estação seca (jun–set)** do primeiro ano após o congelamento,
para acesso e segurança. Se o congelamento cair depois de setembro, a campanha
vai para a estação seca seguinte; não se comprime o cronograma às custas de
segurança ou cegamento.

## 7. Data lock, emendas e devolutiva

- **Data lock:** após digitação, QA e arbitragem; antes de abrir a chave de
  bandas. O lock registra: versão da base, SHA-256, nº de trechos medidos,
  faltantes, emendas e desvios.
- **Emendas:** qualquer mudança de desfecho, métrica, alvo ou análise é uma
  emenda datada, com justificativa e assinatura; a análise primária segue o
  protocolo original. Emenda depois do lock só em relatório de sensibilidade.
- **Devolutiva:** resultados agregados voltam para a equipe de campo e
  parceiros; nenhum dado de propriedade, titular ou acesso privado é
  publicado. Fotos só com consentimento e sem identificação.
- **Reprodutibilidade:** scripts de sorteio, limpeza, métricas e figuras entram
  no repo; a seed e o SHA da lista são publicados no relatório.

## 8. Ética, segurança e privacidade

- Acesso a imóvel rural somente com autorização do responsável; registrar
  contato em campo privado, nunca no payload público.
- Não publicar nome de proprietário, número de CAR, limite de propriedade,
  coordenada de acesso privado ou placa de veículo.
- Fotos sem pessoas identificáveis; consentimento verbal registrado quando
  houver.
- Segurança: checar chuva/nível do rio, evitar travessia em cheia, comunicar
  rota e horário, ter contato de emergência e kit de primeiros socorros.
- Dados de espécies ameaçadas ou sítios sensíveis: generalizar coordenada
  pública para o bloco, se necessário.

## 9. O que este protocolo não faz

- Não executa a campanha (o ticket #16 entrega protocolo e kit; a viagem é
  fase seguinte).
- Não muda score, bandas, pesos ou cortes; não “corrige” a v5 com o campo.
- Não substitui revisão externa/report técnico; prepara os dois.
- Não usa o campo para escolher a banda mais favorável; a hipótese é
  direcional e a análise é a registrada.
