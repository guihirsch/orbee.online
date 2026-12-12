# v6 — geometria do canal, regime e classe de APP

**Versão:** 6.0 (candidata) · **Base:** `main` @ `b980f54b` · **Atualizado:** 12/12/2026
**Status:** a v6 **não está congelada**; v5 segue candidata congelada e v4 é a `latest`.
**Recorte:** bacia Taquari-Antas (RS), BCRS25 1:25.000, Sentinel-2 L2A 10 m.

---

## Objetivos e públicos

Esta pasta é a documentação científica e técnica da v6. Ela existe para quatro
públicos, com quatro perguntas diferentes — e cada um tem um caminho de leitura
próprio.

| Objetivo | Público | Pergunta que ele faz | Comece por |
|---|---|---|---|
| Reexecutar o método | desenvolvedor, analista | "como eu rodo isso e confiro?" | [`00-spec.md`](00-spec.md) → [`04-reprodutibilidade.md`](04-reprodutibilidade.md) |
| Auditar os números | revisor, parceiro técnico | "de onde saiu esse número?" | [`02-validacao.md`](02-validacao.md) → [`numeros.json`](numeros.json) → [`evidencia.json`](evidencia.json) |
| Reusar o dado | pesquisador, parceiro | "posso usar? como cito?" | [`03-dataset.md`](03-dataset.md) → [`CITATION.cff`](../../CITATION.cff) |
| Divulgar | imprensa, gestor, editor | "o que vocês provaram?" | [`paper/README.md`](paper/README.md) → [`05-linguagem.md`](05-linguagem.md) |

## Caminhos de leitura

**Quero reexecutar.** `00-spec.md` (norma: mensurando, parâmetros, gates,
requisitos `REQ-*`) → `04-reprodutibilidade.md` (ambiente, comandos, hashes, o
que não roda hoje) → `v2_validation/fase1-500/verify_fase1.py`.

**Quero auditar.** `02-validacao.md` (resultados, rodada adversarial, ameaças à
validade) → `numeros.json` (todo número agregado, gerado dos CSVs) →
`evidencia.json` (cada afirmação → comando → hash) → `revisao/` (dossiê da
auditoria de 12/12/2026).

**Quero citar ou reusar.** `03-dataset.md` (arquivos, dicionário de variáveis,
proveniência, licenças, como citar) → `CITATION.cff`.

**Quero entender a contribuição.** `paper/README.md` (esqueleto do manuscrito,
perguntas de pesquisa, o que já dá para afirmar e o que não dá) →
`05-linguagem.md` (como falar do trabalho sem overclaim).

## O que esta documentação é — e o que não é

**É:** a norma do método, o registro de decisões, o relatório de validação, a
descrição do dado e a receita de reprodução. Tudo datado e ligado a um commit.

**Não é:** priorização de trechos; determinação legal de APP; validação de
campo; estimativa para a bacia inteira. A amostra dos 500 é **intencional**
(ordem Strahler e janela do Taquari), então os números descrevem os 500, não
são estimativas populacionais da bacia.

## Estrutura

```
docs/v6/
  README.md              este mapa: objetivos, públicos, caminhos, manutenção
  00-spec.md             NORMA: mensurando, definições, parâmetros, gates (REQ-*)
  01-decisoes.md         log de decisões: escopo (2026-12-07) e D1–D12 (2026-12-10)
  02-validacao.md        relatório empírico: resultados, rodada adversarial, ameaças à validade
  03-dataset.md          data descriptor: arquivos, dicionário, proveniência, licenças, citação
  04-reprodutibilidade.md ambiente, comandos, hashes, o que ainda não reproduz
  05-linguagem.md        como divulgar sem overclaim (para texto público)
  numeros.json           registro único dos números agregados (gerado)
  evidencia.json         manifesto: afirmação → comando → hash (gerado)
  paper/                 esqueleto do manuscrito (IMRaD)
  revisao/               dossiês de revisão/auditoria interna, datados
  geometria.md           decisão de geometria de 2026-12-07 (origem)
  poc-geometria-bcrs25.md, teste-2m-pequenos.md, fase1-500.md   relatórios de origem (2026-12-07/10)
```

Os quatro últimos são **relatórios de origem**: ficam para proveniência e
detalhe histórico. A leitura consolidada é a de `02-validacao.md`; quando
houver divergência, valem `numeros.json` + artefatos.

## Fonte de verdade

1. **Números agregados:** [`numeros.json`](numeros.json), gerado por
   `v2_validation/fase1-500/build_numeros.py` a partir dos CSVs versionados.
   Nenhum número agregado deve ser digitado à mão em dois lugares.
2. **Evidência:** [`evidencia.json`](evidencia.json), gerado por
   `build_evidencia.py`; cada entrada liga afirmação, comando e hash do artefato.
3. **Dados:** `v2_validation/` (o que é versionado e o que não é está em
   `03-dataset.md`).

Regra de manutenção: documento que contradiz `numeros.json` está errado —
regenere o JSON, corrija o documento e registre a mudança.

## Resultado negativo é resultado

Três achados negativos são parte central da v6, não nota de rodapé:

- **0 de 10** cursos pequenos passaram no teste pré-registrado de PAN 2 m
  (2026-12-08) — a máscara de 10 m e o PAN não resolvem canais < 50 m de forma
  contínua.
- **216 de 500** trechos ficaram **sem classe legal**, por motivo declarado
  (165 por mediana < 50 m).
- O **Castelhano** falhou na validação 2 m (erro mediano de 107 m), enquanto
  Taquari e Antas passaram com 2,0 m.

Publicar isso é o que sustenta a credibilidade do resto.

## Licenças

| Artefato | Licença | Fonte |
|---|---|---|
| Código | **MIT** | `LICENSE` na raiz |
| Derivados da BCRS25 (tabelas, mapa, GPKG) | CC BY-NC 4.0 BR, com crédito | metadado IEDE `C07544A4-098A-483B-8684-2CF752E5D068` + Termo SEMA-RS |
| Tabela de regime (Base Hídrica SEMA) | **pendente** — uso interno com crédito; publicação aguarda autorização | serviço sem `licenseInfo` (12/12/2026) |
| Sentinel-2 | Copernicus, acesso livre | Legal Notice ESA/EU |
| CBERS-4A | CC BY 4.0 | STAC INPE BDC |

Licença mista: o `LICENSE` cobre **apenas o código**; os dados seguem a tabela
acima. O depósito DOI usa `other-nc` e começa restrito (`03-dataset.md` §7).

## Pendências que travam publicação (não travam leitura)

| Pendência | Efeito | Onde está registrada |
|---|---|---|
| Base Hídrica SEMA sem `licenseInfo` | impede publicar a tabela de regime como dado aberto; depósito fica restrito até autorização | `03-dataset.md`, D11 |
| DOI em dois estágios | restrito agora (citável), aberto após a SEMA; `.zenodo.json` pronto | `03-dataset.md` §7 |
| Regeneração depende de cache/rede | a prova roda offline; o lote não | `04-reprodutibilidade.md` |
| Canais artificiais não checados (Art. 9º, §2º) | impede tratar o lote como APP até o cruzamento | `00-spec.md` REQ-13, C8 |
| Multitemporal não implementada (Art. 10, § único) | limitação declarada; mediana plurianual fica para a v6.1 | `00-spec.md` REQ-14, C7 |

## Manutenção

- Mudou o código? Atualize `00-spec.md` (requisito `REQ-*`), rode o verify e
  regenere `evidencia.json`.
- Mudou um número? Regenere `numeros.json`; não edite tabela à mão.
- Nova decisão? Registre em `01-decisoes.md` com data, motivo e consequência.
- Nova revisão? Crie `revisao/AAAA-MM-DD-<assunto>.md` e cite os IDs `V6-*` do
  dossiê correspondente.
