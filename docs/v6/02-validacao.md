# 02 — Relatório de validação (v6)

**Base:** `main` @ `b980f54b` · **Números:** [`numeros.json`](numeros.json) (gerado dos CSVs) · **Evidência:** [`evidencia.json`](evidencia.json) · **Data da consolidação:** 12/12/2026

Este relatório consolida a parte empírica da v6: o que foi medido, como foi
verificado, o que tentou derrubar cada afirmação e o que continua frágil. Ele
substitui a leitura isolada dos relatórios de origem (`poc-geometria-bcrs25.md`,
`teste-2m-pequenos.md`, `fase1-500.md`), que permanecem como proveniência.

---

## 1. O mensurando (e o proxy)

A Lei 12.651/2012 define **leito regular** como "a calha por onde correm
regularmente as águas do curso d'água durante o ano" (art. 3º, XIX) e manda
medir a faixa marginal **desde a borda dessa calha** (art. 4º, I). A v6 não mede
o leito regular: mede a **largura da superfície d'água** em uma cena de estiagem
(ou na mediana de um dia, no fallback).

| Conceito legal | O que a v6 mede | Distância entre os dois |
|---|---|---|
| calha do leito regular (fluxo regular ao longo do ano) | borda óptica da água em cena seca | proxy; varia com nível, bancos expostos, soleiras, remanso |

Consequência: todo número de largura/classe desta documentação deve ser lido
como **estimativa de calha por proxy óptico**, não como determinação legal.
Melhoria candidata (não implementada): mediana plurianual de estiagens
(2019–2026) como definição operacional de "leito regular".

**Enquadramento na IN 06/2026.** A v6 **não realiza** o estudo de
caracterização de regime: consome a classificação já publicada pela SEMA
(consulta prévia do Anexo I) e faz **análise preliminar subsidiária** com
imagens (Art. 7º, §1º). O resultado tem caráter subsidiário e não vincula
decisão administrativa (Art. 21); não é parecer técnico e não tem ART
(Art. 20). A análise multitemporal exigida para periodicidade (Art. 10,
§ único) **não é feita** aqui: a largura usa uma cena seca por tile — é
limitação declarada (REQ-14), não classificação de regime.

**O que "sem classe" não significa.** "Sem classe" quer dizer que o método
não estimou a faixa legal — **não** que o trecho não tenha APP. Cursos
intermitentes têm APP pelo art. 4º, I; os 33 trechos "sem água" na cena seca
podem ser exatamente isso. O Anexo I da IN reforça: ausência pontual de água
em imagem/vistoria isolada não caracteriza efêmero. Nenhum trecho desta base
foi classificado como efêmero.

## 2. Perguntas de pesquisa

- **RQ1 (cobertura):** em que fração dos trechos a classe legal é estimável com
  imagem de 10 m sob os gates conservadores?
- **RQ2 (acurácia):** qual o erro da largura medida contra referência de 2 m,
  por faixa de largura?
- **RQ3 (efeito do regime):** o filtro de regime muda de forma material a área
  de APP estimada?

## 3. Dados e método (resumo)

| Item | Definição | Norma |
|---|---|---|
| Hidrografia | BCRS25 1:25.000 (`Trecho_Drenagem_Ordem` ∩ bacia Taquari-Antas) | REQ-01 |
| Regime | Base Hídrica SEMA (IN 06/2026), filtro antes da classe | REQ-02 |
| Máscara | S2 L2A 10 m; SCL {4,5,6,7}; MNDWI > 0 ou NDWI > 0,05; morfologia 1 px; componentes ≥ 0,1 ha no corredor | REQ-03 |
| Largura | 2 × distância medial no esqueleto; exclui 60 m nas pontas; mediana/p10/p90/n | REQ-04 |
| Classe | tabela legal art. 4º, I; só ≥ 50 m de mediana; gates de suporte | REQ-05 |
| Incerteza | confiança de regime e de largura; flags `espelho_possivel`, `area_divergente_mediana`, `cauda_longa`, `nuvem_corredor` | REQ-06 |

Detalhe normativo em [`00-spec.md`](00-spec.md); implementação em
`v2_validation/fase1-500/` e `v2_validation/poc-geometria-bcrs25/`.

## 4. Resultados

### 4.1 PoC — 10 trechos

| Grupo | Resultado |
|---|---|
| 5 rios principais | medianas 72,1–188,7 m; n de 449 a 562 perfis; **classe 100 m** em todos |
| 5 cursos pequenos | largura diagnóstica 28,3 m em 4; máscara cobrindo 1–33% do trecho; 1 sem água; **todos sem classe**, buffer 25 m |

### 4.2 Validação em 2 m

| Referência | Trecho | Erro mediano | p90 | Veredito |
|---|---|---:|---:|---|
| Teste do dono | Taquari (~200 m) | 2,0 m | 20 m | aprovado |
| Teste do dono | Antas (~140 m) | 2,0 m | 35 m | aprovado |
| Teste do dono | Castelhano (~36 m) | 107 m | 123 m | **reprovado** |
| Worker (Otsu PAN) | Taquari (188,7 m) | 6,0 m (máx. 15,1) | 13,2 m | mediana ok; máximo marginal |
| Worker (Otsu PAN) | Forqueta (72,1 m) | 9,1 m (máx. 17,0) | 16,5 m | mediana ok; p90/máx. acima |

**Teste pré-registrado nos pequenos (2026-12-08): 0 de 10 aprovados**
(critério: cobertura ≥ 80%, erro mediano < 10 m, p90 < 15 m; ≥ 8/10 para
passar). Causas: nuvem total em R08/R10, margens ilegíveis sob sombra/dossel e
máscara Otsu classificando floresta/sombra como água (erro mediano 85,8 m em R09).

### 4.3 Recorte de 144 trechos (v4)

| Indicador | Valor |
|---|---:|
| permanente ou temporário | 140 |
| desconhecido | 4 |
| efêmero comprovado | 0 |
| APP devida (base v4, buffer 200 m) | 2.534,95 ha |
| APP potencial | 80,00 ha |
| base total | 2.614,95 ha |

A base dos 144 é o buffer ripário de 200 m já publicado na v4 — **não** é a
faixa legal do art. 4º, I. O filtro de regime só separa devida de potencial.

### 4.4 Fase 1 — 500 trechos

| Indicador | Valor |
|---|---:|
| trechos | 500 (Tier 0: 80; Tier 1: 420) |
| soma de comprimentos | 515,814 km |
| com classe legal | 284 (100 m: 227; 200 m: 56; 500 m: 1) |
| sem classe | 216 |

Sem classe, por motivo: 165 mediana < 50 m (D10); 33 sem água; 3 sem perfis;
8 regime desconhecido (Tier 0 ordem 1–2); 7 suporte insuficiente.

Distribuição por tier e ordem (n / 100 m / 200 m / 500 m / sem classe):
T0 ord9 71/50/21/0/0 · T0 ord3 1/0/1/0/0 · T0 ord1–2 8/0/0/0/8 ·
T1 ord9 103/68/34/1/0 · T1 ord8 33/20/0/0/13 · T1 ord7 240/89/0/0/151 ·
T1 ord6 44/0/0/0/44.

Sensibilidade só-100 (nunca classe atribuída): 58 medianas ≥ 200 m; 1 ≥ 600 m.
Flags: `espelho_possivel` 19 · `area_divergente_mediana` 21 · `cauda_longa` 1 ·
`nuvem_corredor` 5 · `fora_do_escopo_100m` 57.

Cobertura de imagem: 320 trechos com cobertura ≥ 0,999; 82 com < 0,5 (7 barrados
pelo gate de suporte com mediana ≥ 50 m; o restante é < 50 m ou sem água). SCL
inválida no corredor: média 0,065; mediana 0,0; > 0,5 em 7 trechos.

Cenas: 6 tiles de atribuição (22JDN 167, 22JCN 103, 22JDP 98, 22JCP 64, 22JEP 51,
22JDM 17); processamento efetivo 301 trechos pela cena do tile + 199 pelo
fallback de mediana de 2026-08-01 (borda de órbita).

## 5. Manifesto de evidência

Cada entrada liga a afirmação ao comando que a verifica e ao hash do artefato
(arquivo completo em [`evidencia.json`](evidencia.json)).

| ID | Afirmação | Comando |
|---|---|---|
| E1 | lista congelada e hash SHA-256 conferem | `python v2_validation/fase1-500/verify_fase1.py` |
| E2 | 500 trechos, ids e hashes WKT idênticos à lista | idem |
| E3 | nenhuma classe com mediana < 50 m, cobertura < 0,5 ou n < 30 | idem |
| E4 | 144 intactos (140/4/0; 2.534,95/80,00 ha; 5×100 m) | `python v2_validation/poc-geometria-bcrs25/verify_poc.py` |
| E5 | teste 2 m: Castelhano reprovado; Taquari/Antas aprovados | idem |
| E6 | agregados recalculados dos CSVs | `python v2_validation/fase1-500/build_numeros.py` |

## 6. Rodada adversarial (12/12/2026)

Tentativas de derrubar as afirmações antes de publicá-las:

| Alegação atacada | Como foi testada | Resultado |
|---|---|---|
| "a prova é reproduzível" | recriar ambiente do zero com só pandas e rodar | **caiu**: o comando documentado apontava para venv em `/tmp` inexistente; corrigido com `requirements-verify.txt` e venv durável |
| "os números do relatório conferem" | recontagem independente nos CSVs | resistiu: 500/80/420, 284/216, tier×ordem, flags, exclusões |
| "os 144 permanecem intactos" | `verify_poc.py` em ambiente novo | resistiu (140/4/0; áreas) |
| "a cobertura do Taquari foi resolvida" | confronto entre spec e relatório da Fase 1 | **caiu em parte**: o texto dizia pendente, mas o Tier 0 inclui o gap dos 25 segmentos; corrigido |
| "a próxima pessoa consegue regenerar" | inspeção dos caches em `/tmp` | **caiu**: caches de trabalho sumiram; registrado em `04-reprodutibilidade.md` |
| "o serviço da SEMA é acessível com TLS padrão" | `curl` ao FeatureServer | **caiu**: cadeia TLS incompleta; risco documentado (REQ-10) |

## 7. Ameaças à validade

**Construto (mensurando).** A largura da superfície d'água não é o leito
regular; a defasagem depende do nível no dia da cena. A mediana de perfis reduz
ruído, não o viés de data. A IN exige abordagem multitemporal para
periodicidade (Art. 10, § único); a v6 usa uma cena seca por tile — limitação
declarada, não conformidade alegada.

**Interna.** Limiares fixos (MNDWI/NDWI), morfologia de 1 px, corredor de
60/100 m e exclusão de 60 m nas pontas são escolhas que podem mudar o resultado;
não foram testadas em análise de sensibilidade. A linha BCRS25 tem PEC-PCD C1
(~20 m) e pode correr na margem; o corredor herda esse deslocamento. Canais
artificiais (Art. 9º, §2º da IN) ainda não foram excluídos do lote (REQ-13).

Nota de correção: os relatórios históricos (`poc-geometria-bcrs25.md`,
`teste-2m-pequenos.md`) dizem "PEC classe C"; a fonte primária (documentação
técnica da BCRS25, p. 9) diz **PEC-PCD Classe C1**, que corresponde à classe B
do Decreto 89.817/1984 — 0,8 mm na escala, 20 m a 1:25.000.

**Externa.** A amostra dos 500 é intencional (ordem Strahler + janela do
Taquari): os números descrevem os 500, não a bacia. A validação 2 m cobre 5
trechos (3 do dono + 2 do worker) e uma cena de 2026-07-19; não é uma amostra
probabilística por faixa de largura.

**Estatística.** A mediana por trecho não tem intervalo de confiança
registrado; não há teste de sensibilidade à fronteira de classe (um trecho com
mediana 200,0 m está exatamente no limite 100↔200 m, onde um erro de 10 m dobra
a área).

**Conclusão.** "Classe estimada" não é "APP devida"; o filtro de regime usa uma
classificação administrativa (SEMA) como prior, não uma medição hidrológica
própria. O produto é análise preliminar subsidiária, não parecer técnico
(Art. 20/21 da IN), e "sem classe" não significa "sem APP".

## 8. O que está provado, limitado e não verificado

- **Provado (consistência e reprodução):** os números agregados saem dos CSVs;
  os gates de classe são aplicados; os 144 não mudaram; a prova roda offline.
- **Limitado:** acurácia contra 2 m (5 trechos); cobertura de imagem (82 trechos
  com < 0,5); validade externa (amostra intencional); mensurando (proxy).
- **Não verificado:** verdade de campo/GNSS; estabilidade dos limiares; se o
  gap dos 25 segmentos cobre todo o Taquari; licenciamento da Base Hídrica.

## 9. Reprodução

Ambiente, comandos e o que não roda hoje: [`04-reprodutibilidade.md`](04-reprodutibilidade.md).
Prova rápida (offline, só pandas):

```bash
uv venv ~/.cache/orbee-fase1/venv --python 3.13
uv pip install --python ~/.cache/orbee-fase1/venv/bin/python -r v2_validation/fase1-500/requirements-verify.txt
~/.cache/orbee-fase1/venv/bin/python v2_validation/fase1-500/verify_fase1.py
```
