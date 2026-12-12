# Auditoria independente — Fase 1 conservadora (item 92 / PR 41)

**Dossiê interno de auditoria.** Mantido como registro da rodada adversarial da
v6; o resumo está em [`../02-validacao.md`](../02-validacao.md) §6. Não é
documento de publicação.

**Data:** 12/12/2026 · **Quem:** Orbee Coordenação · **PR:** guihirsch/orbee.online#41
**Head auditado:** `72e692bc` (depois da auditoria o PR foi mergeado como `b980f54b`)
**Gate:** verde (run 48521527074; reprovado e reemitido em 48972374492, pós-correção)

## 1. O que este documento é (e não é)

É uma conferência independente dos números e do método entregues no PR 41, feita
hoje, mais o conserto de uma lacuna de reprodutibilidade da prova. **Não** é
validação de campo, não refez as Etapas 1–3 do zero e não substitui a revisão do
dono. Nada foi mesclado, publicado ou deployado.

## 2. Verificação executada (com saída real)

### 2.1 Prova do lote, em ambiente novo

A receita documentada no PR apontava para `/tmp/opencode/poc-venv`, que **não
existe mais**. Recriei o ambiente do zero só com pandas e rodei:

```
ok lista congelada: 500 (Tier0=80, Tier1=420), soma=515.814 km, sha256=dd5411847ed9...
ok resultados: n=500 com_classe=284 classes=[100.0, 200.0, 500.0]
   sem_classe_por_regra={menor_50_D10:165, sem_agua:33, regime_desconhecido:8,
                         suporte_insuficiente:7, sem_perfis:3}
ok 144 intactos: regime 140/4/0; APP devida 2534,95 ha, potencial 80,00 ha
   (base 2614,95 ha); PoC 5x100 m + 5 sem classe
OK
```

`verify_fase1.py` só precisa de pandas: não toca a rede nem a stack geoespacial.

### 2.2 Base dos 144 (PoC mergeado)

`verify_poc.py` em venv com geopandas: **OK** — 144 trechos 140/4/0, APP
2.534,95/80,00 ha, 5 principais 100 m + 5 pequenos sem classe, buffers 100/25 m,
teste do dono 2,0/20 · 2,0/35 · 107/123. Os números mergeados não se moveram.

### 2.3 Reconferência dos números do relatório

| Alegação no relatório | Achado na auditoria | |
|---|---|---|
| 500 trechos, Tier0 80 / Tier1 420, soma 515,814 km | confirmado (80/420, 515,814 km) | ok |
| 284 com classe: 227×100, 56×200, 1×500 | confirmado | ok |
| 216 sem classe: 165/33/3/8/7 | confirmado | ok |
| Tier × ordem (7 linhas) e classes por linha | confirmado linha a linha | ok |
| Sensibilidade só-100: 58 ≥200 m, 1 ≥600 m | confirmado (58 / 1) | ok |
| Datas: 08-01 316 · 08-09 103 · 07-15 64 · 06-25 17 | confirmado | ok |
| SCL inválida no corredor: média 0,065, mediana 0, >0,5 em 7 | confirmado | ok |
| Cobertura ≥0,999 em 320; <0,5 em 82 | confirmado | ok |
| Flags: espelho 19 · área divergente 21 · cauda longa 1 · nuvem 5 | confirmado | ok |
| 57 classes ≥200 = 57 marcações `fora_do_escopo_100m` | confirmado (56×200 + 1×500) | ok |
| Exclusões ordem 1–2: 9.047 (7.007 ordem 1, 2.040 ordem 2) | confirmado | ok |
| Amostra de 10 trechos (tabela do §4) | os 10 ids batem com `fase1_500.csv` (mediana, cobertura, n, classe, regra) | ok |
| Nenhuma classe <50 m, cobertura <0,5 ou n<30 | confirmado no dado e no código | ok |
| Buffer = classe; sem classe = 25 m exploratório | confirmado | ok |

### 2.4 Leitura crítica do código

- Ordem dos gates em `decide_class` é a declarada: sem água → sem perfis →
  regime → Tier0 ordem 1–2 → mediana <50 → suporte → tabela legal.
- Tabela legal implementada é a do art. 4º, I (30/50/100/200/500); abaixo de
  50 m nunca recebe classe (D10) — coerente com o texto e com o dado.
- Regime: amostragem a cada 10 m, sem os extremos; distância média ao traço da
  Base Hídrica **1,8 m** (mediana 1,9; máximo 9,8 m) — o regime não vem de
  vizinho distante.
- Dedup do Tier 1 por buffer de 20 m sobre o Tier 0 é determinístico (ordem
  decrescente, fid, subidx) e o hash do WKT é recalculável: os ids da lista
  congelada batem com os do lote.
- Hash SHA-256 da lista congelada confere (`dd541184…`), gerado antes do lote.

## 3. Lacunas encontradas

1. **Prova não reproduzível como documentada** (resolvido neste trabalho): o
   comando apontava para um venv em `/tmp` já apagado. Corrigido com receita
   versionada (`requirements-verify.txt`, só pandas) e reemissão da evidência
   Atesto.
2. **Caches de trabalho sumiram**: `/tmp/opencode/fase1-impl` e os 96 ladrilhos
   da Base Hídrica SEMA não existem mais. A regeneração depende de rede
   (`--fetch-bh` + Planetary Computer); receita de cache durável agora no README.
3. **TLS do geoportal SEMA-RS** entrega cadeia incompleta (`local issuer
   certificate`); o script baixa com verificação desligada. Risco aceito para
   download público, agora documentado — não serve de padrão para outros dados.
4. **Amostra de 10 não é artefato versionado**: existe como tabela no relatório;
   conferi os 10 ids contra o lote final, mas o CSV da amostra em si não está no
   PR. Não bloqueia (o lote contém os mesmos trechos).
5. **Área de APP agregada dos 284 não é reportada**: o único total de APP do
   documento é o dos 144 (2.534,95 ha, base v4 com buffer de 200 m por lado).
   Calcular "APP devida dos 284" com a convenção do PoC exigiria decidir a
   convenção (largura da classe × comprimento, um ou dois lados) — não inventei
   número.

## 4. O que foi preparado (ainda não enviado)

Worktree descartável, dois commits em cima de `72e692bc`, **sem push**:

- `c52cc7e3` — README (prova offline com pandas + receita de regeneração com
  cache durável + nota do TLS) e `requirements-verify.txt`;
- `f26ba6c3` — Atesto reemitido na nova receita (`proof.json` com comando
  reproduzível, `review.json` do coordenador).

`atesto check --ci --base origin/main` → **ok** (head `f26ba6c3`, tree
`ebbf31e7bb7f`). Nenhum arquivo de dado mudou: 5 arquivos, +60/−18, todos de
documentação/prova.

## 5. O que não verifiquei

- **Não reexecutei as Etapas 1–3** (Seleção, amostra e lote): exigem os caches
  externos e downloads S2; o que verifiquei é a prova sobre os artefatos
  versionados e a coerência interna dos números.
- **Não refiz a medição de largura** por um segundo pipeline independente; a
  conferência é de consistência (gates, tabela legal, reconciliação com o PoC),
  não de acurácia contra verdade de campo.
- **Não há validação CBERS nova** (D9) nem validação de campo — como declarado
  no próprio relatório.
- Não abri o Orca para conferir o encerramento do item 82; a fila do Hermes não
  tem esse item.

## 6. Leitura para decisão

O PR 41 cumpre o critério do item 92 como draft: lista congelada com hash,
amostra reconciliada, lote com gate verde, 144 intactos, nenhuma classe
inventada, relatório e spec atualizados. A ressalva científica continua a mesma
e está declarada: 216 de 500 trechos ficam **sem classe legal** por limite de
resolução/conservadorismo, e a medição é de máscara de água em 10 m — não é
verdade de campo.

Decisão pendente: enviar os dois commits ao PR (mantendo draft) e, depois,
decidir merge — que precisa de pedido explícito do dono.
